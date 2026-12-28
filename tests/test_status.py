"""Read-only status over the DSH subprocess protocol and local doctor entry point."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

import test_routing as fixture
from caseweave.status import VERSION


class StatusTests(unittest.TestCase):
    setUp = fixture.MultiProject.setUp
    prepare = fixture.MultiProject.prepare
    open = fixture.MultiProject.open
    close = staticmethod(fixture.MultiProject.close)
    call = fixture.MultiProject.call
    finish = fixture.MultiProject.finish

    def snapshot(self):
        return {file.name: (file.stat().st_mtime_ns, file.read_bytes())
                for file in self.book.home.iterdir() if file.is_file()}

    def status(self, root, chat, **kw):
        before = self.snapshot()
        reply = self.call(root, chat, "status", **kw)
        self.assertEqual(before, self.snapshot())
        self.assertNotIn(str(self.base), str(reply))
        return reply

    def doctor(self, home, *options):
        before = self.snapshot()
        proc = subprocess.run([sys.executable, "-m", "caseweave", "--home", str(home),
                               "doctor", *options], env=self.env, capture_output=True,
                              text=True, timeout=8, cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(before, self.snapshot())
        self.assertNotIn(str(self.base), proc.stdout)
        return proc.returncode, json.loads(proc.stdout)

    def test_doctor_without_initializing_missing_ledger(self):
        missing = self.base/"not registered"
        code, reply = self.doctor(missing)
        self.assertEqual((code, reply["status"]), (1, "no_ledger"))
        self.assertFalse(missing.exists())
        code, reply = self.doctor(self.book.home, "--project", "alpha")
        self.assertEqual((code, reply["status"], reply["mode"]), (0, "ok", "doctor"))
        self.assertEqual(reply["clients"], {"codex": True, "claude": False})
        self.assertEqual(reply["authentication"], "unchecked")

    def test_unbound_no_side_effects_no_foreign_issues(self):
        first = self.status(self.a, "new")
        self.assertEqual(first["version"], VERSION)
        self.assertEqual(first["binding"], "unbound")
        self.assertEqual(first["recent_issues"], [])
        self.assertEqual(first["budget"]["held"], 0)
        self.call(self.b, "beta-chat", "start", issue="OTHER", question="private")
        self.call(self.a, "alpha-chat", "start", issue="LOCAL", question="private")
        result = self.status(self.a, "new")
        self.assertEqual(result["recent_issues"], ["LOCAL"])
        self.assertNotIn("OTHER", str(result))
        self.assertNotIn("private", str(result))
        self.assertEqual(self.call(self.a, "new", "review")["status"], "unbound_session")
        self.assertEqual(self.status(self.a.parent, "new")["status"], "unregistered_workspace")
        self.assertEqual(self.status(self.a, "new", issue="LOCAL")["status"], "blocked")

    def test_bound_status_isolation_and_budget(self):
        key = self.finish(self.a, "one", "LOCAL")
        pending = self.status(self.a, "one")
        self.assertEqual((pending["binding"],pending["issue"],pending["phase"],pending["review"]),
                         ("bound","LOCAL","done","pending"))
        self.assertNotIn("recent_issues", pending)
        mismatch = self.status(self.b, "one")
        self.assertEqual(mismatch["status"], "session_mismatch")
        self.assertNotIn("LOCAL", str(mismatch))
        self.book.decide(key, "codex", 250)
        running = self.status(self.a, "one")
        self.assertEqual(running["review"], "running")
        self.assertEqual(running["budget"]["remaining"], 50)
        self.book.finish(key, "sensitive failure message", error=True, category="network")
        failed = self.status(self.a, "one")
        self.assertEqual(failed["review"], "failed")
        self.assertEqual(failed["budget"]["held"], 250)
        self.assertNotIn("sensitive", str(failed))

    def test_old_profile_and_missing_ledger(self):
        cfg = json.loads(self.profile.read_text())
        self.profile.write_text(json.dumps(dict(cfg, version="older")))
        self.assertEqual(self.status(self.a, "one")["status"], "version_mismatch")
        missing = self.base/"missing"
        self.profile.write_text(json.dumps(dict(cfg, home=str(missing))))
        self.assertEqual(self.status(self.a, "one")["status"], "no_ledger")
        self.assertFalse(missing.exists())

    def test_workspace_clients_are_never_used(self):
        (self.a/"codex").write_text("#!/bin/sh\nexit 0\n")
        (self.a/"codex").chmod(0o700)
        cfg = json.loads(self.profile.read_text())
        self.profile.write_text(json.dumps(dict(cfg, path=str(self.a))))
        self.assertFalse(self.status(self.b, "unbound")["clients"]["codex"])
