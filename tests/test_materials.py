"""Stateful material preflight tests. Local paths only, no model or CLI."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from caseweave import routing
from caseweave.core import Book


class Materials(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.book = Book(self.base / "db")
        self.workspace = self.base / "项目 A"
        self.workspace.mkdir()
        self.book.register("alpha", self.workspace)
        self.cfg = dict(windows=False, output=str(self.base / "host"))

    def start(self, question="分析请求超时", workspace=None, **kw):
        args = dict(issue="test", question=question, **kw)
        req = dict(session="chat", workspace=str(workspace or self.workspace), op="start", args=args)
        cfg = routing.context(self.book, self.cfg, req)
        return routing.investigation(self.book, cfg, "start", args)

    def blocked(self, status, **kw):
        with self.assertRaises(routing.RouteError) as exc:
            self.start(**kw)
        self.assertEqual(exc.exception.status, status, exc.exception)
        self.assertIn("停止", str(exc.exception))
        return str(exc.exception)

    def test_missing_then_ready_then_resume(self):
        q = "请使用 Caseweave 调查 ISSUE.md 中的问题。"
        self.assertIn("ISSUE.md", self.blocked("missing_material", question=q))
        self.assertFalse(self.book.overview()["rows"])
        with self.book.tx() as c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='dsh_context'").fetchone():
                self.assertFalse(c.execute("SELECT 1 FROM dsh_context").fetchall())
        f = self.workspace / "ISSUE.md"
        f.write_text("test")
        created = self.start(q)
        self.assertEqual(created["phase"], "observe")
        f.unlink()
        later = self.start("", materials=["ISSUE.md"])
        self.assertEqual(later["investigation"], created["investigation"])
        self.assertEqual(len(self.book.overview()["rows"]), 1)

    def test_explicit_files_and_directories(self):
        folder = self.workspace / "报错 日志"
        folder.mkdir()
        name = "报错 日志/诊断 FILE.log"
        (self.workspace/name).write_text("test")
        self.blocked("missing_material", materials=[name, "missing.csv"])
        self.blocked("unsafe_material", materials=[name + "/"])
        (self.workspace/"ISSUE.md").mkdir()
        self.blocked("unsafe_material", materials=["ISSUE.md"])
        if not (self.workspace/name.lower()).exists():
            self.blocked("missing_material", materials=[name.lower()])
        with patch("caseweave.routing.os.access", return_value=False):
            self.blocked("unreadable_material", materials=[name])
        self.assertFalse(self.book.overview()["rows"])
        self.assertEqual(self.start(materials=[name, folder.name])["phase"], "observe")

    def test_natural_language_does_not_require_a_template(self):
        self.assertEqual(self.start("没有 ISSUE.md，分析服务超时")["phase"], "observe")

    def test_reject_escape_or_special_file_without_reading(self):
        (self.workspace/"out").symlink_to(self.base)
        os.mkfifo(self.workspace/"pipe")
        for bad in ("../a", ".git", "/tmp", "X:/x", "x\\y", "out/db", "pipe", "", ".", None):
            with self.subTest(bad=bad):
                self.blocked("unsafe_material", materials=[bad])
        for bad in ("path", {}, None, ["a"]*25):
            self.blocked("unsafe_material", materials=bad)
        self.assertFalse(self.book.overview()["rows"])

    def test_foreign_chat_cannot_probe_same_issue_elsewhere(self):
        self.start()
        other = self.base/"other"
        other.mkdir()
        self.book.register("beta", other)
        msg = self.blocked("session_mismatch", workspace=other, materials=["private"])
        self.assertNotIn("private", msg)
        self.assertEqual(len(self.book.overview()["rows"]), 1)

    def test_moved_project_or_host_collision(self):
        self.cfg["output"] = str(self.workspace/"host")
        self.blocked("unsafe_workspace")
        self.cfg["output"] = str(self.base/"host")
        target = self.base/"renamed"
        self.workspace.rename(target)
        self.workspace.symlink_to(target)
        self.blocked("unsafe_workspace")
