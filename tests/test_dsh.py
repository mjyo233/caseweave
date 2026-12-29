import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from caseweave import dsh, flow
from caseweave.core import Book
from test_flow import OBS, TRACE, CHALLENGE, FINAL

PREPARE = Path(__file__).resolve().parents[1] / "integrations/dsh/prepare.py"


class Live(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.book = Book(self.base / "db")
        self.book.limit = 300
        self.root = self.base / "work"
        self.root.mkdir()
        self.book.register("p", self.root)
        (self.root / "trial.csv").write_text("time=0x10\ntime=0.5\n")
        self.key = self.make("A")
        self.cfg = dict(project="p", root=str(self.root), reserve=300,
                        models=dict(codex="test-model", claude=None))

    def make(self, issue):
        flow.start(self.book, "p", issue, "Timing?")
        for i, data in enumerate([OBS, TRACE, CHALLENGE, FINAL]):
            entry = flow.advance(self.book, "p", issue, i, data)
        self.assertIn("caseweave_review", entry["next"])
        return entry["ticket"]

    def choose(self, choice, before=lambda: None):
        cards = []

        def respond():
            before()
            return dict(choice=choice, nonce=cards[0]["nonce"])

        return dsh.handle(self.book, self.cfg, dict(ticket=self.key), respond, cards.append)

    def test_reject_foreign_or_ambiguous(self):
        other = self.make("B")
        for args in ({}, {"engine":"codex"}, {"ticket":self.key,"approved":True}, {"ticket":other[:7]}):
            with self.assertRaises(ValueError):
                dsh.handle(self.book, self.cfg, args, self.fail, self.fail)
        self.cfg["pin"] = other
        with self.assertRaises(ValueError):
            self.choose("codex")
        self.cfg.update(pin=None, project="other")
        with self.assertRaises(ValueError):
            self.choose("codex")

    @patch("caseweave.dsh.shutil.which", return_value="/local/cli")
    def test_nonce_and_skip(self, _):
        for choice in ("end", "continue", "timeout", "skip"):
            self.assertEqual(self.choose(choice)["status"], choice)
        for bad in (None, {}, {"choice":"codex","nonce":"stale"}):
            self.assertEqual(dsh.handle(self.book, self.cfg, {}, lambda: bad, lambda x: None)["status"], "cancel")
        self.assertEqual(self.book.detail(self.key)["status"], "pending")
        self.assertEqual(self.book.overview()["budget"]["held"], 0)

    @patch("caseweave.dsh.shutil.which", return_value=None)
    def test_missing_cli(self, _):
        self.assertEqual(self.choose("codex")["status"], "cancel")
        self.assertEqual(self.book.detail(self.key)["status"], "pending")

    @patch("caseweave.dsh.shutil.which", side_effect=lambda engine: "/local/cli" if engine == "codex" else None)
    @patch("caseweave.dsh.agents.execute")
    def test_local_budget_preview_never_authorizes_an_unavailable_client(self, execute, _):
        for limit in (0, 125):
            self.book.limit = limit
            cards = []
            def choose():
                return dict(choice="codex", nonce=cards[0]["nonce"])
            result = dsh.handle(self.book, self.cfg, {}, choose, cards.append)
            card, = cards
            self.assertEqual((card["limit_cents"], card["remaining"]), (limit, limit))
            self.assertEqual(card["offers"], {})
            self.assertEqual(card["unavailable"], {"codex": "budget", "claude": "missing"})
            self.assertEqual(card["required_cents"], {"codex": 300})
            self.assertNotIn("/local/cli", str(card))
            self.assertEqual(result["status"], "cancel")
        execute.assert_not_called()
        self.assertEqual(self.book.detail(self.key)["attempts"], [])
        self.assertEqual(self.book.detail(self.key)["status"], "pending")

    @patch("caseweave.dsh.shutil.which", return_value="/local/cli")
    def test_stale_packet_and_budget(self, _):
        other = self.make("B")

        def change():
            with self.book.tx() as c:
                c.execute("update requests set prompt='replacement' where id=?", (self.key,))

        with self.assertRaisesRegex(ValueError, "简报"):
            self.choose("codex", change)
        self.key = other
        with self.assertRaisesRegex(ValueError, "剩余"):
            self.choose("codex", lambda: setattr(self.book, "limit", 0))
        self.assertEqual(self.choose("codex")["status"], "cancel")
        self.assertEqual(self.book.overview()["budget"]["held"], 0)

    @patch("caseweave.dsh.shutil.which", return_value="/local/cli")
    def test_two_approvals_one_execution(self, _):
        wait = Barrier(2, timeout=5)
        def go(engine):
            try:
                return self.choose(engine, wait.wait)["status"]
            except ValueError as exc:
                self.assertIn("重复", str(exc))
                return "blocked"

        with patch.object(dsh.agents, "execute", lambda b, k: b.finish(k, "unstructured")):
            with ThreadPoolExecutor(2) as pool:
                self.assertCountEqual(pool.map(go, dsh.ENGINES), ["done", "blocked"])
        result = self.choose("codex")
        self.assertFalse(result["structured"])
        self.assertEqual(result["answer"], "unstructured")
        self.assertEqual(self.book.overview()["budget"]["held"], 300)

    @patch("caseweave.dsh.shutil.which", return_value="/local/cli")
    def test_failure_no_stderr_or_retry(self, _):
        with patch("caseweave.agents.subprocess.run", side_effect=OSError("private")) as run:
            self.assertEqual(self.choose("claude")["status"], "failed")
            self.assertEqual(self.choose("codex")["status"], "failed")
            run.assert_called_once()
        self.assertNotIn("private", self.book.detail(self.key)["reply"])
        self.assertEqual(self.book.overview()["budget"]["held"], 300)

    def test_usage_whitelist(self):
        raw = json.dumps(dict(claude_usage=dict(output_tokens=123, extra="secret"),
                              claude_session_total_usd_estimate=0.02))
        self.assertNotIn("secret", str(dsh.usage_summary(raw)))
        self.assertIn("123", str(dsh.usage_summary(raw)))

    def test_windows_launch_config(self):
        path = self.base / "wslpath"
        path.write_text("#!" + sys.executable + "\nprint('C:/test project')\n")
        path.chmod(0o700)
        out = self.base / "host"
        env = dict(os.environ, PATH=str(self.base), WSL_DISTRO_NAME="Linux Work",
                   CASEWEAVE_CENTS="0", DEEPSEEK_API_KEY="dummy-secret")
        subprocess.run([sys.executable, "-I", str(PREPARE), "--windows", "--project", "p",
                        "--home", str(self.book.home), "--output", str(out)],
                       check=True, env=env, stdout=subprocess.PIPE)
        host = (out / "start.mjs").read_text()
        profile = next(self.book.home.glob("host-*.json")).read_text()
        self.assertNotIn("dummy-secret", host + profile)
        self.assertIn("wsl.exe", host)
        self.assertIn('"Linux Work"', host)
        self.assertIn('"--exec"', host)
        self.assertIn("C:/test project", host)
        self.assertEqual(json.loads(profile)["limit"], 0)

    def test_replay_frozen_bytes_and_stdio(self):
        b = self.book
        b.decide(self.key, "codex", 300)
        b.finish(self.key, "PRIOR ANSWER", usage="original usage")
        old = b.detail(self.key)
        (self.root / "trial.csv").unlink()
        self.root.rmdir()
        before = b.db.read_bytes()
        for engine in dsh.ENGINES:
            fake = self.base / engine
            fake.write_text("#!" + sys.executable + "\n" + """
from pathlib import Path
import sys,json
Path(__file__).with_suffix('.seen').write_bytes(sys.stdin.buffer.read())
answer=json.dumps(dict(answer="ok",verdicts=[dict(id=1,status="unknown",refs=[],reason="missing clocks")],
    followups=[dict(task="test",reason="clocks",stop="done")]))
if sys.argv[0].endswith("codex"):
    assert "--ephemeral" in sys.argv and "test-model" in sys.argv
    Path(sys.argv[sys.argv.index("-o")+1]).write_text(answer)
    print(json.dumps(dict(type="thread.started",thread_id="fake")))
    print(json.dumps(dict(type="turn.completed",usage={"input_tokens":123})))
else:
    assert sys.argv[sys.argv.index("--tools")+1]==""
    print(json.dumps(dict(subtype="success",result=answer,session_id="fake",usage={"input_tokens":123})))
""")
            fake.chmod(0o700)
            home = self.base / ("new " + engine)
            out = self.base / ("out " + engine)
            env = dict(os.environ, PATH=str(self.base), CASEWEAVE_CENTS="300")
            cmd = [sys.executable, "-I", str(PREPARE), "--replay", old["packet"]["investigation"],
                   "--source", str(b.home), "--home", str(home), "--output", str(out),
                   "--codex-model", "test-model", "--usd", "3"]
            subprocess.run(cmd, check=True, env=env, stdout=subprocess.PIPE)
            self.assertNotEqual(subprocess.run(cmd, env=env, capture_output=True).returncode, 0)
            self.assertTrue((out / "live.patch.yml").is_file())
            new = Book(home)
            self.assertNotIn(b"PRIOR ANSWER", new.db.read_bytes())
            profile = next(home.glob("host-*.json"))
            key = json.loads(profile.read_text())["pin"]
            self.assertNotEqual(key, self.key)
            self.assertEqual(new.detail(key)["status"], "pending")
            self.assertEqual(new.detail(key)["reserve"], 0)
            with subprocess.Popen([sys.executable, "-I", str(PREPARE), "--bridge", str(profile)],
                                  env=env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
                proc.stdin.write("{}\n")
                proc.stdin.flush()
                card = json.loads(proc.stdout.readline())
                self.assertNotIn("private", str(card))
                self.assertFalse(fake.with_suffix(".seen").exists())
                reply, _ = proc.communicate(json.dumps(dict(nonce=card["nonce"], choice=engine))+"\n",timeout=10)
            self.assertEqual(fake.with_suffix(".seen").read_bytes(), old["prompt"].encode())
            result = json.loads(reply)
            self.assertEqual(result["answer"], "ok")
            self.assertEqual(result["followups"][0]["task"], "test")
            self.assertIn("123", str(result["usage"]))
            self.assertEqual(new.detail(key)["engine"], engine)
            self.assertEqual(b.db.read_bytes(), before)
