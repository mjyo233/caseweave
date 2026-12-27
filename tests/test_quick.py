import argparse
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from caseweave import quick, flow
from caseweave.core import Book
from test_flow import OBS, TRACE, CHALLENGE, FINAL


class Quick(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.book = Book(self.root/"db")
        self.key = self.create("linux")
        parser = argparse.ArgumentParser()
        quick.add_parser(parser.add_subparsers())
        self.args = parser.parse_args(["review"])
        self.executed = []

    def create(self, project):
        folder = self.root/project
        folder.mkdir()
        (folder/"trial.csv").write_text("time=0x10\ntime=0.5\n")
        self.book.register(project,folder)
        flow.start(self.book,project,"T1","Why?")
        for i,data in enumerate([OBS, TRACE, CHALLENGE, FINAL]):
            result = flow.advance(self.book,project,"T1",i,data)
        return result["ticket"]

    def cli(self, responses, tty=True, installed=True):
        def fake(book,key):
            self.executed.append(key)
            book.finish(key,"offline answer")
        output = io.StringIO()
        with contextlib.redirect_stdout(output), patch.object(output,"isatty",return_value=True), \
                patch("sys.stdin.isatty",return_value=tty),patch("builtins.input",side_effect=responses), \
                patch("shutil.which",return_value=installed),patch.object(quick.agents,"execute",fake):
            quick.run(self.book,self.args)
        return output.getvalue()

    def test_preview_cancel(self):
        self.assertIn("Are the clocks aligned?",self.cli(["p",""]))
        self.assertFalse(self.executed)
        self.assertEqual(self.book.detail(self.key)["status"],"pending")

    def test_confirm_once(self):
        self.args.ticket=self.key[:12]
        self.cli(["m","1","my-model","1.25","1"])
        detail=self.book.detail(self.key)
        self.assertEqual((detail["engine"],detail["model"],detail["reserve"],detail["scope"]),
                         ("codex","my-model",125,"brief"))
        self.assertEqual(quick.defaults(self.book,"linux","codex",None,None),("my-model",125))
        self.assertEqual(quick.defaults(self.book,"linux","claude",None,None),("",300))
        self.assertEqual(quick.defaults(self.book,"other","codex",None,None),("",300))
        with self.assertRaises(ValueError):
            self.cli(["1"])
        self.assertEqual(self.executed,[self.key])

    def test_multiple(self):
        key=self.create("second")
        self.cli(["1","2"])
        self.assertEqual(self.executed,[key])
        self.assertEqual(self.book.detail(key)["engine"],"claude")
        self.assertEqual(self.book.detail(self.key)["status"],"pending")

    def test_guards(self):
        for kwargs in (dict(tty=False),dict(installed=False)):
            with self.assertRaises(ValueError):
                self.cli(["1"],**kwargs)
        self.book.limit=0
        with self.assertRaises(ValueError):
            self.cli(["2"])
        self.assertFalse(self.executed)
        self.assertEqual(self.book.detail(self.key)["status"],"pending")

    def test_terminal_escape(self):
        self.assertNotIn("\033",quick.display("\033[2J"))
        self.assertNotIn("\r",quick.display("foo\rbar"))
