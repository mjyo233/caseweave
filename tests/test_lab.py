"""Linux/WSL launcher tests. No real DSH, Windows commands, npm or model clients."""
import fcntl
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from benchmarks.r20 import lab
from caseweave import flow
from caseweave.core import Book


class Lab(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="lab menu ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        env = patch.dict(os.environ, CASEWEAVE_CENTS="300")
        env.start()
        self.addCleanup(env.stop)

    def test_integrity_empty_and_independent_budgets(self):
        for cap in (0, 300):
            run = lab.create(self.base, cap)
            self.assertEqual(len([p for p in run.root.rglob("*") if p.is_file()]), 82)
            before = run.db.read_bytes()
            state = run.probe()
            self.assertEqual((state["binding"], state["budget"]["limit"]), ("unbound", cap))
            self.assertFalse(state["auto_register"] or state["soft_budget"])
            self.assertEqual(run.snapshot()[0]["phase"], "empty")
            self.assertEqual(before, run.db.read_bytes())
            self.assertNotIn("wsl.exe", run.patch.with_name("start.mjs").read_text())
            self.assertNotIn("Astra", lab.prompt(*run.snapshot()[:2]))
        self.assertEqual(len(list(self.base.glob("lab-*"))), 2)

    def test_partial_recovery_export_no_legacy_scan(self):
        run = lab.create(self.base, 0)
        other = self.base/"r20-old"
        other.mkdir()
        (other/"lab.json").write_text("private")
        b = Book(run.db.parent)
        start = flow.start(b, "r20", "original", "SECRET")
        flow.advance(b, "r20", "original", 0, {"note":"SECRET"})
        before = run.db.read_bytes()
        with patch("builtins.input", return_value="1"):
            self.assertEqual(lab.choose(self.base), run)
        report, issue, _ = run.snapshot()
        self.assertIn("original", lab.prompt(report, issue))
        self.assertEqual(report["phase"], "observe")
        with zipfile.ZipFile(lab.export(run)) as archive:
            summary = archive.read("summary.json").decode()
            for secret in ["SECRET", start["investigation"], issue, str(run.root)]:
                self.assertNotIn(secret, summary)
        with self.assertRaises(ValueError):
            lab.export(run, True)
        self.assertEqual(run.db.read_bytes(), before)
        self.assertEqual((other/"lab.json").read_text(), "private")

    def test_two_issues_never_guessed(self):
        run = lab.create(self.base, 0)
        b = Book(run.db.parent)
        for issue in ("one","two"):
            flow.start(b, "r20", issue, "Test?")
        with self.assertRaises(ValueError):
            run.snapshot()

    def test_snapshot_and_host_substitution_fail_closed(self):
        run = lab.create(self.base, 0)
        run.patch.write_text("edited")
        with self.assertRaises(ValueError):
            run.verify()
        run = lab.create(self.base, 0)
        run.db.rename(self.base/"copy")
        with self.assertRaises(OSError):
            run.snapshot()
        self.assertFalse(run.db.exists())
        run.db.symlink_to(self.base/"copy")
        with self.assertRaises(ValueError):
            run.snapshot()

    def test_busy_port_chooses_another_loopback_socket(self):
        with socket.socket() as sock:
            port = lab.port_for_web()
            sock.bind((lab.HOST,port))
            sock.listen()
            self.assertNotEqual(lab.port_for_web(), port)
            self.assertEqual(sock.getsockname(), ("127.0.0.1", port))
        with patch("socket.socket.bind", side_effect=OSError):
            with self.assertRaises(ValueError):
                lab.port_for_web()

    def test_no_dsh_or_bad_help_no_run(self):
        with patch.object(lab, "client", return_value=None):
            with self.assertRaises(ValueError):
                lab.start(self.base)
        with patch.object(lab, "client", return_value="fake"), patch.object(
                subprocess, "run", return_value=subprocess.CompletedProcess([],0,b"--port",b"")):
            with self.assertRaises(ValueError):
                lab.start(self.base)
        with patch.dict(os.environ, CASEWEAVE_CENTS="0"):
            with self.assertRaises(ValueError):
                lab.create(self.base, 300)
        self.assertFalse(list(self.base.iterdir()))

    def test_native_path_only(self):
        with patch.dict(os.environ, PATH="/mnt/c/Users/demo/bin:/usr/bin:.:/mnt/d/npm"):
            self.assertEqual(lab.linux_path(), "/usr/bin")

    def test_no_second_host_same_ledger(self):
        run = lab.create(self.base, 0)
        with (run.base/"lab.json").open("rb") as lock, patch.object(lab, "preflight", return_value=("fake",3081)):
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, "已在运行"):
                lab.start(self.base, run)

    def test_failed_web_restart_same_patch_and_state(self):
        fake = self.base / "dsh"
        fake.write_text("#!" + sys.executable + """
import sys, json
from pathlib import Path
if '--help' in sys.argv:
    print('--host --port --no-open')
    sys.exit(0)
with (Path(__file__).parent/'runs').open('a') as out:
    print(json.dumps([str(Path.cwd()),sys.argv[1:]]), file=out)
sys.exit(7)
""")
        fake.chmod(0o700)
        env = dict(HOME=str(self.base), PATH=str(self.base)+":"+os.environ["PATH"], LANG="C.UTF-8")
        menu = [sys.executable, "-I", "-B", str(lab.REPO/"benchmarks/r20/lab.py")]
        for choice in ("4", "6\n1"):
            proc = subprocess.run(menu, env=env, input=choice+"\n", capture_output=True, text=True, timeout=12)
            self.assertEqual(proc.returncode, 130, proc.stderr)
            self.assertIn("工作区", proc.stdout)
        first, second = map(json.loads, (self.base/"runs").read_text().splitlines())
        self.assertEqual(first[0], second[0])
        self.assertEqual(first[1][2], second[1][2])
        for root,args in (first, second):
            self.assertEqual(args[:2], ["web","--patch"])
            self.assertTrue(Path(args[2]).is_file())
            self.assertEqual(args[3:6], ["--host","127.0.0.1","--port"])
            self.assertIn(int(args[6]), range(3081,3101))
            self.assertEqual(args[7:], ["--no-open"])
            self.assertTrue(Path(root,"ISSUE.md").is_file())

    def test_explicit_install_consent(self):
        with patch.object(lab, "client", side_effect=lambda k: None if k=="dsh" else k), \
             patch("builtins.input", side_effect=["8", "", "0"]), patch("subprocess.run") as sub:
            lab.menu()
            sub.assert_not_called()

    def test_private_install_only_after_opt_in(self):
        bins = {"node": "node", "npm": "/usr/bin/npm", "dsh": None}
        calls = []
        def fake(args, **kwargs):
            calls.append((args, kwargs))
            if "node@24" not in args:
                bins["dsh"] = "local"
        with patch.object(lab, "PRIVATE", self.base/"dsh"), patch.object(lab,"client",side_effect=bins.get), \
             patch("builtins.input", return_value="YES"), patch("subprocess.run", side_effect=fake):
            lab.install()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0][-1], "node@24")
        self.assertEqual(calls[1][0][-2:], ["--engine-strict", "@deepseek-ai/dsh"])
        for args, kwargs in calls:
            self.assertNotIn("-g", args)
            self.assertEqual(kwargs["cwd"], self.base/"dsh")
            self.assertTrue(kwargs["env"]["PATH"].startswith(str(self.base/"dsh/node_modules/.bin")))
