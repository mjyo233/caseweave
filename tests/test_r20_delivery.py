"""R20 branch acceptance launcher. Only synthetic data is used here."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from caseweave import delivery, flow
from caseweave.core import Book
import test_assessment as fx


@unittest.skipUnless(sys.platform.startswith("linux"), "WSL/Linux launcher")
class Verify(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="snapshot test ")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.parent = self.home/".local/state/caseweave-bench"
        self.root = self.home/"lab/sample-project"
        self.root.mkdir(parents=True)
        (self.root/"run.txt").write_text("item in 1.1\nitem out 1.2\nitem implementation\nitem retest\n")
        self.b = Book(self.parent/"r20-test/state")
        self.b.register("r20", self.root)
        self.key = flow.start(self.b, "r20", "R", "Changed output?")["investigation"]
        for i, step in enumerate((fx.OBS, fx.TRACE, fx.CHALLENGE, fx.FINAL)):
            result = self.advance(i, step)
            self.assertTrue(result["accepted"])
        self.ticket = result["ticket"]

    def advance(self, rev, data):
        return flow.advance(self.b, "r20", "R", rev, data)

    def invoke(self, draft, ok):
        before = self.b.db.read_bytes()
        command = [sys.executable, "-I", "benchmarks/r20/verify_delivery.py",
                   "r20-test", "R", "--sources", "4", "--revision", "4",
                   "--draft", str(draft), "--linux", "--prepare-only"]
        result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                                env=dict(os.environ, HOME=str(self.home)), timeout=30,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        self.assertEqual(self.b.db.read_bytes(), before)
        self.assertNotIn("private report", result.stdout)
        if not ok:
            self.assertFalse(list(self.root.parent.glob("host-verify-*")))
        return result.stdout

    def test_pending_does_not_open_card(self):
        self.invoke(1, False)

    def test_reviewed_isolated_and_zero_cap(self):
        self.b.decide(self.ticket, "codex", 125)
        self.b.finish(self.ticket, json.dumps(fx.ANSWER))
        drafts = [self.advance(4, dict(fx.revision(self.ticket), gaps=""))["draft"] for _ in range(2)]
        self.invoke(drafts[0], False)
        self.assertIn(self.ticket, self.invoke(drafts[-1], True))
        profile, = self.parent.glob("verify-delivery-*/host-*.json")
        self.assertEqual(json.loads(profile.read_text())["limit"], 0)
        self.assertEqual(delivery.export(self.b.home, self.key), delivery.export(profile.parent, self.key))
