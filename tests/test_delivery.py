"""Offline, unapproved, interrupted and rejected revision delivery."""
import json
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch
import urllib.request

from caseweave import delivery
from caseweave.web import handler, ThreadingHTTPServer
import test_assessment as fx


class Delivery(unittest.TestCase):
    setUp = fx.Assessment.setUp
    prepare = fx.Assessment.prepare
    submit = fx.Assessment.submit

    def ticket(self):
        self.prepare()
        return self.submit(3, fx.FINAL)["ticket"]

    def finish(self, ticket):
        self.b.decide(ticket, "codex", 200, model="mock")
        usage = {"codex_usage_reports": [{"input_tokens": 7, "api_key": "not-for-export"}]}
        self.b.finish(ticket, json.dumps(fx.ANSWER), session="not-for-export", usage=json.dumps(usage))

    def read(self):
        return delivery.export(self.b.home, self.key, "p")

    def test_read_only_lifecycle_and_legacy_usage(self):
        t = self.ticket()
        self.assertEqual(self.read()["status"], "investigated")
        self.submit(4, fx.revision(t), False)  # before the answer
        self.finish(t)
        before = self.b.db.read_bytes()
        result = self.read()
        self.assertEqual(result["status"], "reviewed")
        self.assertIsNone(result["draft"])
        self.assertEqual(result["report"], fx.FINAL["report"])
        self.assertEqual(json.loads(result["review"]), fx.ANSWER)
        self.assertNotIn("not-for-export", json.dumps(result))
        cost, = result["usage"]
        self.assertEqual(cost["reserve_cents"], 200)
        self.assertIsNone(cost["actual_cents"])
        self.assertEqual(cost["usage"]["codex_usage_reports"], [{"input_tokens": 7}])
        self.assertEqual(self.b.db.read_bytes(), before)
        with self.b.tx() as c:
            c.execute("DROP TABLE review_attempts")
        self.assertEqual(self.read()["usage"][0]["usage"], cost["usage"])

    def test_interrupted_then_rejected_and_final(self):
        t = self.ticket()
        self.finish(t)
        with self.b.tx() as c:
            self.b.event(c, self.key, "DSH", "原始提交", json.dumps(dict(revision=4, data=fx.revision(t))))
        draft = self.read()
        self.assertEqual(draft["status"], "revision_draft")
        self.assertFalse(draft["draft_accepted"])
        bad = self.submit(4, dict(reuse_draft=draft["draft_id"], next_test=""), False)
        result = self.read()
        self.assertEqual(result["status"], "reviewed_with_gaps")
        self.assertEqual(result["draft"]["report"], "revised private report")
        self.assertEqual(result["draft"]["next_test"], "")
        self.assertEqual(result["errors"][0]["draft_id"], bad["draft"])
        self.assertEqual(result["draft_id"], bad["draft"])
        self.submit(4, fx.revision(t))
        accepted = self.read()
        self.assertEqual(accepted["status"], "revised")
        self.assertEqual(accepted["report"], result["report"])
        self.assertEqual(accepted["amendment"]["report"], result["draft"]["report"])
        self.assertIsNone(accepted["draft"])
        self.assertEqual(len(self.b.detail(t)["attempts"]), 1)

    def test_draft_isolated_from_stale_or_unrelated_submissions(self):
        t = self.ticket()
        self.finish(t)
        bad = self.submit(4, dict(fx.revision(t), gaps=""), False)
        self.submit(4, dict(fx.revision("0"*32), report="unrelated"), False)
        self.submit(4, dict(reuse_draft=9999, report="broken chain"), False)
        self.submit(4, {}, False)
        self.submit(4, dict(unrelated="unknown field"), False)
        self.submit(3, dict(fx.revision(t), report="stale"), False)
        result = self.read()
        self.assertEqual(result["draft_id"], bad["draft"])
        self.assertFalse(result["draft_accepted"])
        self.assertEqual(result["draft"]["report"], "revised private report")
        for key, project in [(self.key,"other"),(t,"p")]:
            with self.assertRaises(ValueError):
                delivery.export(self.b.home, key, project)
        with self.b.tx() as c:
            c.execute("UPDATE requests SET project='other' WHERE id=?", (t,))
        with self.assertRaises(ValueError):
            self.read()

    def test_cli_readonly_without_workspace(self):
        t = self.ticket()
        self.finish(t)
        self.root.rename(self.base / "archived")
        cmd = [sys.executable, "-m", "caseweave", "--home"]
        args = ["delivery", self.key, "--project", "p"]
        before = self.b.db.read_bytes()
        data = subprocess.check_output(cmd+[str(self.b.home)]+args, text=True)
        self.assertEqual(json.loads(data), self.read())
        self.assertEqual(before, self.b.db.read_bytes())
        absent = self.base / "no-db"
        error = subprocess.run(cmd+[str(absent)]+args, text=True, capture_output=True)
        self.assertNotEqual(error.returncode, 0)
        self.assertFalse(absent.exists())

    def test_audit_includes_delivery_without_dispatch(self):
        t = self.ticket()
        self.finish(t)
        self.submit(4, dict(fx.revision(t), gaps="", report="<img>"), False)
        server = ThreadingHTTPServer(("127.0.0.1",0),handler(self.b,"test",False))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/api",
                                     json.dumps(dict(action="detail", id=self.key)).encode(),
                                     {"Authorization":"Bearer test"})
        with patch("caseweave.web.execute") as run, urllib.request.urlopen(req) as res:
            self.assertEqual(json.load(res)["delivery"], self.read())
            run.assert_not_called()


class LocalResult(unittest.TestCase):
    setUp = fx.Assessment.setUp
    prepare = fx.Assessment.prepare
    submit = fx.Assessment.submit
    ticket = Delivery.ticket
    finish = Delivery.finish

    def lookup(self, args, bound=None):
        with self.b.tx() as c:
            return delivery.readout(c, 'p', bound, args)

    def test_readout_cannot_select_recent_foreign_or_wrong_bound_issue(self):
        self.ticket()
        self.assertEqual(self.lookup({})['status'], 'unbound_session')
        self.assertEqual(self.lookup(dict(issue=self.issue), ('p', 'another'))['status'], 'mismatch')
        with self.b.tx() as c:
            self.assertEqual(delivery.readout(c, 'foreign', None, dict(issue=self.issue))['status'], 'mismatch')
        self.assertEqual(self.lookup(dict(page=True), ('p',self.key))['status'], 'invalid_result')

    def test_no_model_read_after_each_interruption_and_restart(self):
        from caseweave.core import Book
        from benchmarks.r20 import lab
        from io import StringIO
        from types import SimpleNamespace
        t = self.ticket()
        self.finish(t)
        for label in ('无已验收修订', '未验收草稿', '原调查已保存 · 已验收修订'):
            if label == '未验收草稿':
                for _ in range(2):
                    self.submit(4, dict(fx.revision(t), next_test=''), False)
            elif label.startswith('原调查'):
                self.submit(4, dict(fx.revision(t),report='restored\x1b[2J report'))
            self.b = Book(self.b.home)
            before = self.b.db.read_bytes()
            run = SimpleNamespace(snapshot=lambda: ({}, self.issue, delivery.export(self.b.home, self.key)))
            with patch('caseweave.agents.execute') as execute, patch('sys.stdout', new_callable=StringIO) as output, \
                    patch('builtins.input', return_value='q'):
                page = self.lookup(dict(issue=self.issue))
                lab.show_result(run)
                execute.assert_not_called()
                self.assertIn(page['text'],output.getvalue())
            self.assertIn(label, page['text'])
            self.assertIn('private report',page['text'])
            self.assertIn('not universal',page['text'])
            self.assertNotIn('not-for-export',page['text'])
            self.assertNotIn('\x1b',page['text'])
            self.assertEqual(self.b.db.read_bytes(),before)
