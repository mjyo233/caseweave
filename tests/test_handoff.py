import json
import tempfile
import unittest
from pathlib import Path
from caseweave.core import Book


class HandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        self.root = home / "repo"
        self.root.mkdir()
        self.b = Book(home / "state")
        self.b.register("p", self.root)
        (home / "second").mkdir()
        self.b.register("q", home / "second")
        self.log = self.root / "run.log"
        self.log.write_text("sample=42\nsample=77\n")
        self.e = self.evidence(1)
        self.other = self.evidence(2)
        self.o = self.b.record("p","A","observation","DS extracted 42",[self.e])
        self.d = self.b.record("p","A","derivation","DS derived 43",[self.o])
        self.h = self.b.record("p","A","hypothesis","DS suspects timer",[self.d],
                               assumptions="shared clock",counter=[self.other])

    def evidence(self, n):
        return self.b.record("p","A","evidence",refs=[dict(file="run.log",start=n,end=n,anchor="sample")])

    def packet(self, profile="targeted", inputs=None, base="", parent=""):
        return self.b.propose("p",str(self.root),"A","what follows?",[],profile=profile,
                              inputs=[self.h] if inputs is None else inputs,impact="DS suspects timer",
                              base=base,parent=parent)

    def review(self):
        key = self.packet(inputs=[self.o])
        self.b.decide(key,"codex",200,scope="workspace")
        self.b.finish(key,json.dumps(dict(answer="check sequence",followups=[
            dict(task="get next",reason="sequence",stop="one sample")])),"sid")
        return key

    def test_blind(self):
        self.log.write_text("changed")
        key = self.packet("blind")
        prompt = self.b.detail(key)["prompt"]
        for word in ("DS ", "shared clock","changed"):
            self.assertNotIn(word,prompt)
        for word in ("sample=42","sample=77"):
            self.assertIn(word,prompt)
        with self.assertRaises(ValueError):
            self.b.decide(key,"codex",100,scope="workspace")
        with self.assertRaises(ValueError):
            self.packet("blind",base=self.review())

    def test_targeted(self):
        prompt=self.b.detail(self.packet(inputs=[self.h,self.o,self.evidence(1)]))["prompt"]
        self.assertEqual(prompt.count("sample=42"),1)
        for word in ("shared clock","DS derived 43","sample=77","counter"):
            self.assertIn(word,prompt)
        self.assertEqual(len(self.b.case_state("p","A")),7)

    def test_followup_round_trip(self):
        key=self.review()
        self.assertEqual(len(self.b.followups("p",key)),1)
        reply=self.b.record("p","A","observation","next sample",[self.other],task=(key,1))
        with self.assertRaises(ValueError):
            self.b.record("p","A","observation","duplicate",[self.other],task=(key,1))
        self.assertEqual(self.b.followups("p",key)[0]["result"],reply)
        delta=self.packet("continue",[self.o],key)
        resume=self.packet("continue",[],key,key)
        for k in (delta,resume):
            row=self.b.detail(k)
            self.assertIn("sample=77",row["prompt"])
            self.assertNotIn("sample=42",row["prompt"])
            self.assertEqual(row["status"],"pending")
        self.assertIn("check sequence",self.b.detail(delta)["prompt"])
        self.assertNotIn("check sequence",self.b.detail(resume)["prompt"])
        self.assertEqual(self.b.overview()["budget"]["held"],200)
        with self.assertRaises(ValueError):
            self.b.decide(resume,"claude",100,scope="workspace")

    def test_invalid(self):
        with self.assertRaises(ValueError):
            self.b.record("p","B","observation","wrong issue",[self.e])
        with self.assertRaises(ValueError):
            self.b.record("p","A","observation","opinion",[self.h])
        with self.assertRaises(ValueError):
            self.b.followups("q",self.h)
        with self.assertRaises(ValueError):
            self.packet("continue",[],self.h)
        with self.assertRaises(ValueError):
            self.b.record("p","A","hypothesis","self conflict",[self.e],counter=[self.e])

    def test_bad_output(self):
        key=self.packet()
        self.b.decide(key,"claude",100)
        self.b.finish(key,'{"answer":"x","followups":[{"task":"bad"}]}')
        row=self.b.detail(key)
        self.assertEqual(row["status"],"done")
        self.assertIn("bad",row["reply"])
        self.assertFalse(row["followups"])
        self.assertTrue(any("格式异常" in e["action"] for e in row["events"]))

    def test_upgrade_legacy(self):
        from caseweave.__main__ import seed
        old = seed(self.root)
        before = old.overview()["rows"]
        with old.tx() as conn:
            conn.execute("DROP TABLE packets")
            conn.execute("DROP TABLE followups")
        updated = Book(old.home)
        self.assertEqual(updated.overview()["rows"], before)
        old_row = before[-1]
        self.assertEqual(updated.detail(old_row["id"])["packet"], {})
        self.assertEqual(updated.overview()["budget"]["paid"], 76)
