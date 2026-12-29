"""Native DSH bridge, isolated ledgers, no live models."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import subprocess
import sys
import unittest

import test_routing as fixtures
from caseweave import assets
from caseweave.core import Book


class AutoWorkspace(unittest.TestCase):
    setUp = fixtures.MultiProject.setUp
    prepare = fixtures.MultiProject.prepare
    open = fixtures.MultiProject.open
    call = fixtures.MultiProject.call
    close = staticmethod(fixtures.MultiProject.close)

    def start(self, root, session="first", **kw):
        return self.call(root, session, "start", issue="EX", question="Failure?", **kw)

    def test_empty_install_exact_root_audit_and_disable(self):
        home = self.base / "fresh"
        self.prepare("--all-projects", home, "new-host")
        self.profile, = home.glob("host-*.json")
        self.book = Book(home)
        first = self.start(self.a)
        self.assertEqual(first["project"], "project")
        self.assertIn("自动注册为 project", first["next"])
        self.assertEqual(self.book.root("project"), self.a)
        self.assertNotIn(str(self.a), json.dumps(first))
        self.assertEqual(self.start(self.a, "other")["investigation"], first["investigation"])
        with self.book.tx() as c:
            event, = c.execute("SELECT body FROM events WHERE id=? AND action='自动注册项目'",
                               (first["investigation"],)).fetchall()
            self.assertEqual(json.loads(event[0]), dict(root=str(self.a), project="project",
                             session_hash=hashlib.sha256(b"first").hexdigest()))
            self.assertFalse(c.execute("SELECT * FROM asset_roots").fetchall())
        cmd = [sys.executable, "-m", "caseweave", "--home", str(home), "workspace"]
        subprocess.run(cmd+["disable","project"], check=True)
        self.assertEqual(self.start(self.a)["status"], "workspace_disabled")
        subprocess.run(cmd+["enable","project"], check=True)
        self.assertEqual(self.start(self.a)["investigation"], first["investigation"])

    def test_status_recovery_foreign_session_bad_input_never_register(self):
        root = self.base / "new"
        root.mkdir()
        for op, kw in [("status",{}), ("start",{}), ("start",dict(issue="EX")),
                       ("review",{}), ("recover",{}), ("advance",{}), ("delivery",{})]:
            self.assertEqual(self.call(root, "idle", op, **kw)["status"], "unregistered_workspace")
        self.assertEqual(self.start(root, materials=["missing"])["status"], "missing_material")
        self.assertEqual(self.start(root, materials=["@symbols"])["status"], "asset_not_authorized")
        self.assertEqual(self.start(root, **{"project":"spoof"})["status"], "blocked")
        self.start(self.a)
        self.assertEqual(self.start(root)["status"], "session_mismatch")
        self.assertEqual(len(self.book.overview()["projects"]), 2)
        self.prepare("--all-projects", self.book.home, "restricted", "--registered-only", "--hard-budget")
        self.profile, = [f for f in self.book.home.glob("host-*.json") if f != self.profile]
        self.assertEqual(self.start(root, "fresh")["status"], "unregistered_workspace")
        self.assertFalse(json.loads(self.profile.read_text())["soft_budget"])

    def test_registration_concurrency_distinct_roots_and_nonportable_names(self):
        one, two, three = [self.base / p for p in ("third/work", "fourth/work", "工程 A")]
        for root in [one,two,three]:
            root.mkdir(parents=True)
        with ThreadPoolExecutor(2) as pool:
            a,b = pool.map(lambda n: self.start(one,str(n)),range(2))
        self.assertEqual(a["investigation"], b["investigation"])
        self.assertEqual(a["project"], "work")
        for i,root in enumerate((two,three)):
            ack = self.start(root, "extra"+str(i))
            self.assertNotEqual(ack["project"], "work")
            self.assertEqual(self.book.root(ack["project"]), root)
        self.assertEqual(len(self.book.overview()["projects"]), 5)

    def test_invalid_roots_fail_closed(self):
        alias = self.base/"link"
        target = self.base/"unregistered"
        target.mkdir()
        alias.symlink_to(target)
        sub = self.a/"child"
        sub.mkdir()
        private = self.base/"SDK"
        private.mkdir()
        assets.manage(self.book, "grant", "alpha", "sdk", private)
        for path in ("/", self.a.parent, sub, alias, self.book.home, self.base/"host",
                     private, "relative", str(target)+"/../unregistered", self.base/"missing"):
            with self.subTest(path=path):
                self.assertEqual(self.start(path)["status"], "unsafe_workspace")
        self.assertEqual(len(self.book.overview()["projects"]), 2)
