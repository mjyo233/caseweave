"""Offline DSH/SQLite integration for project-specific external assets."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from caseweave import assets, flow, routing
from caseweave.core import Book
from test_dsh import PREPARE


@unittest.skipUnless(os.name == "posix", "Linux/WSL directory descriptors")
class Assets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="case assets ")
        self.addCleanup(temp.cleanup)
        base = self.base = Path(temp.name).resolve()
        self.book = Book(base/"state")
        self.root = base/"work"
        self.other = base/"other"
        self.sdk = base/"外部 版本"
        for folder in (self.root, self.other, self.sdk):
            folder.mkdir()
        self.book.register("a", self.root)
        self.book.register("b", self.other)
        (self.root/"ISSUE.md").write_text("project note")
        (self.sdk/"defs.txt").write_text("version 159")
        subprocess.run([sys.executable, "-I", str(PREPARE), "--home", str(self.book.home),
                        "--output", str(base/"host"), "--all-projects"], check=True, capture_output=True)
        self.profile, = self.book.home.glob("host-*.json")

    def cli(self, *args):
        result = subprocess.run([sys.executable, "-m", "caseweave", "--home", str(self.book.home),
                                 "asset", *args], check=True, text=True, capture_output=True)
        return result.stdout

    def call(self, op="start", *, session="one", root=None, **args):
        msg = dict(workspace=str(root or self.root), op=op, args=args, session=session)
        result = subprocess.run([sys.executable, "-I", str(PREPARE), "--bridge", str(self.profile)],
                                input=json.dumps(msg)+"\n", check=True, text=True, capture_output=True, timeout=10)
        self.assertNotIn(str(self.sdk), result.stdout)
        return json.loads(result.stdout)

    @staticmethod
    def ref(file="@sdk/defs.txt"):
        return dict(file=file, start=1, end=1, anchor="version")

    def test_grant_after_start_and_revoke_preserves_frozen_snapshot(self):
        kwargs = dict(issue="EX", question="Which release?")
        self.assertEqual(self.call(**kwargs, materials=["ISSUE.md","@sdk"])["status"], "asset_not_authorized")
        self.assertFalse(self.book.overview()["rows"])
        initial = self.call(**kwargs, materials=["ISSUE.md"])
        self.assertEqual(self.call(materials=["@sdk"])["status"], "asset_not_authorized")
        self.cli("grant", "a", "sdk", str(self.sdk))
        self.assertEqual(json.loads(self.cli("list", "a")), {"sdk": str(self.sdk)})
        resumed = self.call(materials=["@sdk", "@sdk/defs.txt"])
        self.assertEqual(initial["investigation"], resumed["investigation"])
        self.assertEqual(resumed["revision"], 0)
        commit = dict(data=dict(sources=[self.ref()]))
        recorded = self.call("advance", revision=0, **commit)
        self.assertTrue(recorded["accepted"])
        self.assertEqual(recorded["material_coverage"], [
            dict(path="ISSUE.md", status="unrecorded"),
            dict(path="@sdk/", status="recorded"),
            dict(path="@sdk/defs.txt", status="recorded"),
        ])
        self.cli("revoke", "a", "sdk")
        self.assertEqual(json.loads(self.cli("list", "a")), {})
        denied = self.call("advance", revision=1, **commit)
        self.assertFalse(denied["accepted"])
        self.assertIn("未授权", denied["error"])
        self.assertEqual(self.call()["revision"], 1)
        self.assertEqual(len(self.book.overview()["rows"]), 1)
        snapshots = self.book.detail(initial["investigation"])["packet"]["sources"]
        self.assertEqual(snapshots[0]["block"], "@sdk/defs.txt:1-1\n1 | version 159")
        self.assertFalse(self.book.overview()["budget"]["held"])

    def test_project_and_host_isolation(self):
        assets.manage(self.book, "grant", "a", "sdk", self.sdk)
        params = dict(issue="I", question="Q", materials=["ISSUE.md", "@sdk/"])
        self.assertEqual(self.call(**params)["phase"], "observe")
        self.assertEqual(self.call(root=self.other, materials=["@sdk"])["status"], "session_mismatch")
        self.assertEqual(self.call(root=self.other, session="two", issue="I", question="Q",
                                   materials=["@sdk"])["status"], "asset_not_authorized")
        self.assertEqual(self.call(session="unbound", materials=["@sdk"])["status"], "unbound_session")
        self.assertEqual(self.call(issue="NO", materials=["@sdk"])["status"], "blocked")
        self.assertEqual(self.call(assets={"sdk":str(self.sdk)})["status"], "blocked")
        self.assertEqual(self.call()["issue"], "I")
        with self.assertRaises(ValueError):
            self.book.register("third", self.sdk)
        cfg = dict(windows=False, output=str(self.sdk/"host"))
        with self.assertRaises(routing.RouteError):
            routing.context(self.book, cfg, dict(workspace=str(self.root), session="one", op="start", args={}))

    def test_links_special_files_and_directories(self):
        self.assertRaises(ValueError, assets.manage, self.book, "grant", "a", "bad", self.book.home)
        for path in (self.root, self.other, self.base, Path("/")):
            with self.assertRaises(ValueError):
                assets.manage(self.book, "grant", "a", "bad", path)
        assets.manage(self.book, "grant", "a", "sdk", self.sdk)
        (self.sdk/"link").symlink_to(self.book.home, target_is_directory=True)
        (self.sdk/"file").symlink_to(self.root/"ISSUE.md")
        os.mkfifo(self.sdk/"fifo")
        os.link(self.root/"ISSUE.md", self.sdk/"hard")
        flow.start(self.book, "a", "T", "Q")
        for path in ("link/cases.sqlite3", "file", "fifo", "hard", "../state", ".hidden", "/etc"):
            with self.subTest(path=path):
                name = "@sdk/"+path
                with self.book.tx() as c, self.assertRaises(routing.RouteError):
                    routing.preflight(self.root, "", [name], c=c, project="a")
                result = flow.advance(self.book, "a", "T", 0, dict(sources=[self.ref(name)]))
                self.assertFalse(result["accepted"])
        self.assertEqual(self.call(issue="T")["revision"], 0)

    def test_replaced_root_and_alias_reassignment(self):
        assets.manage(self.book, "grant", "a", "sdk", self.sdk)
        old = self.base/"moved"
        self.sdk.rename(old)
        self.sdk.mkdir()
        (self.sdk/"defs.txt").write_text("version 160")
        self.assertEqual(self.call(issue="EX", question="Q", materials=["@sdk"])["status"], "unsafe_material")
        assets.manage(self.book, "revoke", "a", "sdk")
        with self.assertRaises(ValueError):
            assets.manage(self.book, "grant", "a", "sdk", self.sdk)
        with self.assertRaises(ValueError):
            assets.manage(self.book, "grant", "a", "sdk", old)
