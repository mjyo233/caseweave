import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from caseweave import routing
from caseweave.core import Book
from test_dsh import PREPARE
from test_flow import OBS, TRACE, CHALLENGE, FINAL


class MultiProject(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = self.base = Path(directory.name).resolve()
        self.book = Book(base / "state")
        self.env = dict(os.environ, CASEWEAVE_CENTS="300", PATH=str(base))
        # Create the patch before registering projects. Both roots have identical basenames.
        self.prepare("--all-projects", self.book.home, "host")
        self.profile = next(self.book.home.glob("host-*.json"))
        self.a, self.b = [base / name / "project" for name in ("alpha", "beta")]
        for root in (self.a, self.b):
            root.mkdir(parents=True)
            self.book.register(root.parent.name, root)
            (root / "trial.csv").write_text("time=0x10\ntime=0.5\n")
        client = base / "codex"
        client.write_text("#!" + sys.executable + """
import json, sys
from pathlib import Path
assert "time=0x10" in sys.stdin.read()
Path(sys.argv[sys.argv.index("-o")+1]).write_text("fake review")
print(json.dumps(dict(type="thread.started",thread_id="fake")))
print(json.dumps(dict(type="turn.completed",usage={"input_tokens":10})))
""")
        client.chmod(0o700)

    def prepare(self, mode, home, output, *extra):
        return subprocess.run([sys.executable, "-I", str(PREPARE), mode, *extra,
                               "--home", str(home), "--output", str(self.base / output)],
                              env=self.env, capture_output=True, check=True, text=True)

    def open(self, root, chat, op, **args):
        child = subprocess.Popen([sys.executable, "-I", str(PREPARE), "--bridge", str(self.profile)],
                                 env=self.env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.close, child)
        child.stdin.write(json.dumps(dict(workspace=str(root), session=chat, op=op, args=args)) + "\n")
        child.stdin.flush()
        return child

    @staticmethod
    def close(child):
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)
        child.stdin.close()
        child.stdout.close()

    def call(self, *args, **kw):
        child = self.open(*args, **kw)
        output, _ = child.communicate(timeout=8)
        # A review preview followed by EOF records cancellation and leaves the ticket pending.
        return json.loads(output.splitlines()[0])

    def finish(self, root, session, issue="SAME"):
        result = self.call(root, session, "start", issue=issue, question="Timing?")
        self.assertEqual(result["phase"], "observe")
        for rev, data in enumerate([OBS, TRACE, CHALLENGE, FINAL]):
            result = self.call(root, session, "advance", revision=rev, data=data)
            self.assertTrue(result["accepted"])
        self.assertNotIn("review_command", result)
        return result["ticket"]

    def test_same_issue_distinct_projects_and_chats(self):
        a = self.finish(self.a, "one")
        b = self.finish(self.b, "two")
        another = self.finish(self.a, "three", "OTHER")
        self.assertEqual(self.call(self.a, "one", "review")["ticket"], a)
        self.assertEqual(self.call(self.b, "two", "review")["ticket"], b)
        self.assertEqual(self.call(self.a, "three", "start")["ticket"], another)
        self.assertEqual(self.call(self.a, "one", "review", ticket=another)["status"], "session_mismatch")
        self.assertEqual(self.call(self.b, "one", "review")["status"], "session_mismatch")
        self.assertEqual(self.call(self.b, "two", "review", ticket=a)["status"], "ticket_mismatch")
        self.assertEqual(self.call(self.a, "four", "review")["status"], "unbound_session")
        self.assertEqual(self.call(self.a, "four", "review", ticket=a)["ticket"], a)
        self.assertEqual(self.call(self.a, "four", "review")["ticket"], a)
        self.assertEqual(self.book.overview()["budget"]["held"], 0)

    def test_drafts_and_rejections(self):
        self.call(self.a, "one", "start", issue="A", question="Timing?")
        self.assertEqual(self.call(self.a, "one", "review")["status"], "not_ready")
        self.call(self.a, "one", "advance", revision=0, data={"note":"alpha private"})
        self.assertIn("alpha private", str(self.call(self.a, "one", "recover")))
        self.assertEqual(self.call(self.b, "one", "recover")["status"], "session_mismatch")
        self.assertEqual(self.call(self.b, "one", "start", issue="B", question="x")["status"], "session_mismatch")
        self.assertEqual(len(self.book.overview()["rows"]), 1)
        for root in (self.a.parent, self.base, self.a / "subdir"):
            err = self.call(root, "two", "review")
            self.assertEqual(err["status"], "unregistered_workspace")
            self.assertNotIn(str(self.a), str(err))
        for args in ({"project":"beta"}, {"workspace":str(self.b)}, {"session":"one"}, {"engine":"codex"}):
            self.assertEqual(self.call(self.a, "two", "review", **args)["status"], "blocked")

    def test_two_projects_share_one_budget_at_approval(self):
        first = self.finish(self.a, "one")
        second = self.finish(self.b, "two")
        children = [self.open(self.a, "one", "review"), self.open(self.b, "two", "review")]
        cards = [json.loads(child.stdout.readline()) for child in children]
        self.assertEqual([c["remaining"] for c in cards], [300, 300])
        for child, card in zip(children, cards):
            child.stdin.write(json.dumps(dict(nonce=card["nonce"], choice="codex"))+"\n")
            child.stdin.flush()
        replies = [json.loads(p.communicate(timeout=10)[0]) for p in children]
        self.assertCountEqual([r["status"] for r in replies], ["done", "blocked"])
        self.assertCountEqual([self.book.detail(k)["status"] for k in (first, second)], ["done","pending"])
        self.assertEqual(self.book.overview()["budget"]["held"], 300)
        for root, session in ((self.a,"one"), (self.b,"two")):
            result = self.call(root, session, "review")
            if result["status"] == "preview":
                self.assertFalse(result["offers"])
                self.assertEqual(result["overrides"]["codex"]["overrun_cents"], 300)
                child = self.open(root, session, "review")
                preview = json.loads(child.stdout.readline())
                reply = child.communicate(json.dumps(dict(nonce=preview["nonce"], choice="over:codex"))+"\n",
                                          timeout=10)[0]
                self.assertEqual(json.loads(reply)["status"], "done")
                state = self.call(root, session, "status")
                self.assertEqual(state["budget"]["remaining"], -300)
                self.assertTrue(state["soft_budget"])
                self.assertEqual(state["budget"]["limit"], 300)
            else:
                self.assertEqual(result["answer"], "fake review")

    def test_revision_stays_in_bound_project(self):
        first = self.finish(self.a, "one")
        other = self.finish(self.b, "two")
        self.book.decide(first,"codex",100)
        self.book.finish(first,json.dumps(dict(answer="incomplete",
            verdicts=[dict(id=1,status="refute",reason="different units",refs=[1])],followups=[])))
        receipt = self.call(self.a,"one","review")
        self.assertIn("caseweave_start_investigation()",receipt["action"])
        pending = self.call(self.a,"one","start")
        self.assertTrue(pending["needs_revision"])
        self.assertIn("caseweave_advance_investigation",pending["next"])
        data = dict(ticket=first,report="revised in alpha",rca=FINAL["rca"],gaps="offset",
                    next_test="align clocks",decisions=[
                        dict(id=1,decision="reject",reason="compare units",refs=[1,2])])
        self.assertEqual(self.call(self.b,"one","advance",revision=4,data=data)["status"],"session_mismatch")
        self.assertFalse(self.call(self.a,"one","advance",revision=4,data=dict(data,ticket=other))["accepted"])
        saved = self.call(self.a,"one","advance",revision=4,data=data)
        self.assertTrue(saved["accepted"],saved)
        self.assertEqual(saved["amendment"]["report"],data["report"])
        self.assertNotIn("amendment",self.call(self.b,"two","start"))
        self.assertEqual(self.book.detail(other)["status"],"pending")
        self.assertEqual(self.book.overview()["budget"]["held"],100)

    def test_windows_drive_roundtrip(self):
        win = r"C:\Work Dir\project"
        with patch("caseweave.routing.subprocess.check_output", side_effect=[str(self.a), win]) as convert:
            self.assertEqual(routing.linux_path(win, True), str(self.a))
            self.assertEqual(convert.call_args_list[0].args[0][-1], win)
        with patch("caseweave.routing.subprocess.check_output", side_effect=[str(self.a), "D:\\other"]):
            with self.assertRaises(routing.RouteError):
                routing.linux_path(win, True)

    def test_resume_keeps_replay_ticket_and_workspace(self):
        old = self.finish(self.a, "one")
        inv = self.book.detail(old)["packet"]["investigation"]
        home = self.base / "isolated"
        self.prepare("--replay", home, "replay", inv, "--source", str(self.book.home))
        trial = Book(home)
        original = trial.db.read_bytes()
        self.assertTrue(trial.root("alpha").name.startswith("CW-alpha-D2-"))
        self.prepare("--resume-test", home, "resumed")
        profiles = [json.loads(p.read_text()) for p in home.glob("host-*.json")]
        self.assertEqual(len(profiles), 2)
        self.assertEqual(profiles[0]["pin"], profiles[1]["pin"])
        self.assertEqual(profiles[0]["root"], profiles[1]["root"])
        self.assertNotEqual(profiles[0]["pin"], old)
        self.assertEqual(original, trial.db.read_bytes())
        with self.assertRaises(subprocess.CalledProcessError):
            self.prepare("--resume-test", self.book.home, "bad")
