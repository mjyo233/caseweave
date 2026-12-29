"""Offline D2 recovery, including the cost of failed processes."""
import json
import sys
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import test_dsh as fixtures
import test_routing
from caseweave import agents, dsh, failures
from caseweave.core import Book


class Recovery(unittest.TestCase):
    make = fixtures.Live.make

    def setUp(self):
        fixtures.Live.setUp(self)
        self.cfg.update(recovery=True)
        self.book.limit = 600
        self.cards, self.calls = [], []
        self.problem = b"insufficient_quota"
        for mock in (patch("caseweave.dsh.shutil.which", side_effect=lambda e: "/fake/"+e),
                     patch("caseweave.agents.subprocess.run", side_effect=self.fake)):
            mock.start()
            self.addCleanup(mock.stop)

    def fake(self, cmd, **kw):
        self.calls.append((cmd[0], kw["input"]))
        self.assertNotIn("--resume", cmd)
        self.assertNotEqual(Path(kw["cwd"]), self.root)
        if cmd[0] == "claude":
            raw = b'{"usage":{"input_tokens":123,"private":"SECRET"},"total_cost_usd":0.03}'
            raise subprocess.CalledProcessError(1, cmd, raw, self.problem+b" SECRET")
        Path(cmd[cmd.index("-o")+1]).write_text(json.dumps(dict(
            answer="OK", verdicts=[dict(id=1, status="support", reason="seen", refs=[1])],
            followups=[])))
        raw = (b'{"type":"thread.started","thread_id":"id"}\n'
               b'{"type":"turn.completed","usage":{"output_tokens":25,"other":"SECRET"}}')
        return subprocess.CompletedProcess(cmd, 0, raw, b"SECRET")

    def choose(self, *options, before=lambda: None):
        cards = []
        it = iter(options)

        def receive():
            if len(cards) == 1:
                before()
            choice = next(it)
            return dict(choice=choice, nonce=cards[-1]["nonce"]) if isinstance(choice,str) else choice

        reply = dsh.handle(self.book, self.cfg, {}, receive, cards.append)
        self.cards.extend(cards)
        return reply

    def details(self):
        return self.book.detail(self.key)

    def budget(self):
        return self.book.overview()["budget"]

    def test_switch_reuses_packet_and_tracks_each_hold(self):
        before = self.details()
        reply = self.choose("claude", "codex")
        self.assertEqual((reply["answer"],reply["attempt"],reply["unsettled_cents"]),("OK",2,600))
        self.assertEqual(self.calls, [(e,before["prompt"].encode()) for e in ("claude","codex")])
        first, second = self.cards
        self.assertNotEqual(first["nonce"],second["nonce"])
        self.assertEqual(second["previous"]["category"],"quota")
        record = self.details()
        self.assertNotIn("SECRET",str([record,self.cards,reply]))
        a,b = record["attempts"]
        self.assertEqual([a["digest"],b["digest"]],[first["digest"]]*2)
        self.assertEqual(json.loads(a["usage"])["claude_usage"],dict(input_tokens=123))
        self.assertEqual(json.loads(b["usage"])["codex_usage_reports"],[dict(output_tokens=25)])
        self.assertTrue(all(x["approved"] and x["started"] and x["finished"] for x in (a,b)))
        self.assertEqual(sum(e["action"].startswith("批准 ·") for e in record["events"]),2)
        self.assertEqual(self.budget()["held"],600)
        self.assertEqual(self.choose_with_id()["status"],"done")
        self.assertEqual(len(self.calls),2)
        for number in (None,0,True,3):
            with self.assertRaises(ValueError):
                self.book.decide(self.key,"settle",0,settle_number=number)
        self.book.decide(self.key,"settle",73,settle_number=2)
        self.assertEqual(self.budget()["held"],300)
        self.book.decide(self.key,"settle",0,settle_number=1)
        with self.assertRaises(ValueError):
            self.book.decide(self.key,"settle",0,settle_number=1)
        self.assertEqual((self.budget()["remaining"],self.details()["actual"]),(527,73))

    def choose_with_id(self):
        return dsh.handle(self.book,self.cfg,{"ticket":self.key},self.fail,self.fail)

    def test_later_restart_month_and_frozen_source(self):
        with patch("caseweave.core.now",return_value="2024-01-30T00:00:00"):
            self.assertEqual(self.choose("claude","later")["decision"],"later")
            self.assertEqual(self.budget()["held"],300)
        self.assertEqual(len(self.calls),1)
        self.book = Book(self.book.home)
        self.book.limit = 300
        (self.root/"trial.csv").unlink()
        with patch("caseweave.core.now",return_value="2024-02-01T01:00:00"):
            self.assertEqual(self.choose("codex")["status"],"done")
            self.assertEqual(self.calls[0][1],self.calls[1][1])
            self.book.decide(self.key,"settle",11,settle_number=1)
            self.assertEqual((self.budget()["held"],self.budget()["paid"]),(300,0))
        with patch("caseweave.core.now",return_value="2024-01-31T00:00:00"):
            self.assertEqual(self.budget()["paid"],11)

    def test_two_failures_stop_even_if_credit_remains(self):
        self.book.limit = 3000
        reply = self.choose("claude","claude")
        self.assertEqual((reply["status"],reply["attempt"],len(self.calls)),("failed",2,2))
        self.assertEqual(self.choose("codex")["attempt"],3)

    def test_pause_cancel_and_old_nonce(self):
        self.choose("claude","later")
        old = dict(nonce=self.cards[0]["nonce"],choice="codex")
        self.assertEqual(self.choose(old)["decision"],"cancel")
        for choice in ("continue","end","timeout","skip","later"):
            self.assertEqual(self.choose(choice)["decision"],choice)
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.budget()["held"],300)

    def test_policy_stop(self):
        self.problem = b"403 content_policy_violation"
        self.assertEqual(self.choose("claude")["failure"],"policy")
        self.assertEqual(self.choose()["status"],"failed")
        self.assertEqual(len(self.calls),1)

    def test_insufficient_remaining_and_budget_change(self):
        self.book.limit = 300
        self.assertEqual(self.choose("claude","codex")["decision"],"cancel")
        self.assertEqual(self.cards[-1]["unavailable"]["codex"],"budget")
        self.book.limit = 600
        with self.assertRaisesRegex(ValueError,"剩余"):
            self.choose("codex",before=lambda:setattr(self.book,"limit",300))
        self.assertEqual(len(self.calls),1)

    def test_soft_limit_explicit_override_and_settlement(self):
        self.cfg.update(soft_budget=True)
        self.book.limit = 125
        for choice in ("codex", "claude", "later", "end", "continue", "skip", "over:other"):
            self.choose(choice)
        self.assertEqual(self.calls, [])
        first = self.cards[0]
        self.assertFalse(first["offers"])
        self.assertEqual(first["overrides"]["claude"]["overrun_cents"], 175)
        self.assertEqual(self.choose("over:claude", "over:codex")["status"], "done")
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.cards[-1]["remaining"], -175)
        self.assertEqual(self.cards[-1]["held_cents"], 300)
        self.assertEqual(self.cards[-1]["overrides"]["codex"]["overrun_cents"], 475)
        self.assertEqual(self.budget()["remaining"], -475)
        detail = self.details()
        self.assertEqual([a["override"]["overrun_cents"] for a in detail["attempts"]], [175,475])
        self.assertEqual(len([e for e in detail["events"] if "超预算批准" in e["action"]]), 2)
        self.book.decide(self.key, "settle", 25, settle_number=1)
        self.assertEqual((self.budget()["paid"], self.budget()["remaining"]), (25,-200))
        self.assertEqual(self.details()["attempts"][1]["override"]["overrun_cents"], 475)
        self.assertEqual(self.budget()["limit"], 125)

    def test_override_cannot_bypass_changed_budget_missing_cli_or_hard_limit(self):
        self.book.limit = 0
        self.assertEqual(self.choose("over:codex")["status"], "cancel")
        self.cfg.update(soft_budget=True)
        with patch("caseweave.dsh.shutil.which", return_value=None):
            self.assertEqual(self.choose("over:codex")["status"], "cancel")
            self.assertEqual(self.cards[-1]["overrides"], {})
        self.assertEqual(self.choose("codex")["status"], "cancel")
        with self.assertRaisesRegex(ValueError,"超预算审批已失效"):
            self.choose("over:codex", before=lambda:setattr(self.book,"limit",100))
        self.assertFalse(self.details()["attempts"])
        self.assertFalse(self.calls)
        self.book.limit = 300
        self.assertEqual(self.choose("over:codex")["status"], "cancel")
        self.assertFalse(self.calls)

    def test_overrides_are_single_use_under_contention(self):
        self.book.limit = 0
        self.cfg.update(soft_budget=True)
        barrier = Barrier(2,timeout=5)
        def race(n):
            try:
                return self.choose("over:codex", before=barrier.wait)["status"]
            except ValueError:
                return "blocked"
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(race,range(2)), ["done","blocked"])
        self.assertEqual(len(self.calls),1)
        self.assertEqual(self.budget()["remaining"],-300)
        self.assertEqual(len(self.details()["attempts"]),1)
        self.assertEqual(self.details()["attempts"][0]["override"]["remaining_before"],0)

    def test_legacy_failed_ticket_preserves_original_hold_once(self):
        self.choose("claude","later")
        with self.book.tx() as c:
            c.execute("DROP TABLE review_attempts")
        self.book = Book(self.book.home)
        self.assertEqual(self.budget()["held"],300)
        self.assertEqual(self.choose("codex")["attempt"],2)
        self.assertEqual(self.details()["attempts"][0]["category"],"legacy")
        self.assertEqual(self.budget()["held"],600)

    def test_racing_retries_on_same_previous_failure(self):
        self.book.limit = 1500
        self.choose("claude","later")
        barrier = Barrier(2, timeout=5)
        def retry(_):
            try:
                return self.choose("claude","later",before=barrier.wait)["status"]
            except ValueError:
                return "blocked"
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(retry,range(2)),["failed","blocked"])
        self.assertEqual(len(self.calls),2)
        self.assertEqual(self.budget()["held"],600)

    def test_stale_worker_cannot_execute_or_overwrite(self):
        self.choose("claude","later")
        with patch("caseweave.dsh.agents.execute"):
            self.assertEqual(self.choose("codex")["status"],"running")
        self.assertEqual(self.choose_with_id()["status"],"running")
        with self.assertRaises(ValueError):
            agents.execute(self.book,self.key)
        with self.assertRaises(ValueError):
            self.book.finish(self.key,"late")
        agents.execute(self.book,self.key,attempt=2)
        self.assertEqual(self.details()["status"],"done")
        self.assertEqual(len(self.calls),2)

    def test_recheck_packet_on_retry(self):
        self.choose("claude","later")
        def modify():
            with self.book.tx() as c:
                c.execute("UPDATE requests SET prompt='new' WHERE id=?",(self.key,))
        with self.assertRaisesRegex(ValueError,"简报"):
            self.choose("codex",before=modify)
        self.assertEqual(len(self.calls),1)

    def test_cli_error_with_zero_exit_and_malformed_answer(self):
        failure = subprocess.CompletedProcess([],0,b'{"is_error":true,"result":"rate_limit_error SECRET"}',b"")
        with patch("caseweave.agents.subprocess.run",return_value=failure):
            self.assertEqual(self.choose("claude","later")["failure"],"rate_limit")
        self.assertNotIn("SECRET", str(self.details()))
        success = subprocess.CompletedProcess([],0,b'{"subtype":"success","session_id":"s","result":"unstructured"}',b"")
        with patch("caseweave.agents.subprocess.run",return_value=success):
            reply = self.choose("claude")
        self.assertFalse(reply["structured"])
        self.assertEqual(reply["answer"],"unstructured")

    def test_categories(self):
        for msg, code in [(b"rate_limit_error","rate_limit"),(b"Invalid API key","auth"),
                          (b"ECONNRESET","network"),(b"access denied","permission"),
                          (b"context_length_exceeded","context"),(b"other","unknown")]:
            self.assertEqual(failures.classify(Exception(),msg),code)
        self.assertEqual(failures.classify(subprocess.TimeoutExpired("test",1)),"timeout")
        self.assertEqual(failures.classify(FileNotFoundError()),"missing")
        self.assertEqual(failures.classify(ValueError()),"invalid_output")


class BridgeRecovery(unittest.TestCase):
    """Real stdio across two tool invocations, temp executables only."""
    setUp = test_routing.MultiProject.setUp
    prepare = test_routing.MultiProject.prepare
    close = staticmethod(test_routing.MultiProject.close)
    open = test_routing.MultiProject.open
    call = test_routing.MultiProject.call
    finish = test_routing.MultiProject.finish

    def test_reopen_bound_session(self):
        cli = self.base / "claude"
        cli.write_text("#!" + sys.executable + """
import sys
sys.stdin.read()
sys.exit("Insufficient quota SECRET")
""")
        cli.chmod(0o700)
        ticket = self.finish(self.a, "original")
        def choose(child, card, engine):
            child.stdin.write(json.dumps(dict(nonce=card["nonce"],choice=engine))+"\n")
            child.stdin.flush()
            return json.loads(child.stdout.readline())

        one = self.open(self.a,"original","review")
        first = json.loads(one.stdout.readline())
        second = choose(one,first,"claude")
        self.assertEqual(second["previous"]["category"],"quota")
        self.assertFalse(second["offers"])
        self.assertEqual(choose(one,second,"later")["decision"],"later")
        one.wait(timeout=5)
        self.assertEqual(self.call(self.b,"original","review")["status"],"session_mismatch")
        self.book.decide(ticket,"settle",0,settle_number=1)
        two = self.open(self.a,"original","review")
        again = json.loads(two.stdout.readline())
        self.assertEqual(again["digest"],first["digest"])
        self.assertEqual(again["previous"]["actual"],0)
        reply = choose(two,again,"codex")
        self.assertEqual((reply["ticket"],reply["answer"],reply["attempt"]),(ticket,"fake review",2))
        self.assertNotIn("SECRET",str(self.book.detail(ticket)))
        two.wait(timeout=5)
