import json
import os
import subprocess
import sys
import zipfile
from unittest import TestCase

import lab



class Lab(TestCase):
    def setUp(self):
        from test_nova import Nova
        Nova.setUp(self)
        self.env = dict(os.environ, HOME=str(self.root), PATH=str(self.root),
                        EXPECTED_ORDER="D")

    def invoke(self, name, *args, success=True):
        proc = subprocess.run([sys.executable, str(lab.HERE/name), *args],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(proc.returncode == 0, success, proc.stdout + proc.stderr)

    def test_propose(self):
        ref = dict(file="x", start=1, end=1, anchor="some text")
        self.assertIsNone(lab.propose(ref, ["abc","some text","some text"]))
        self.assertIsNone(lab.propose(ref, ["some test"]))
        self.assertEqual(lab.propose(ref, ["some   text"])["anchor"], "some   text")
        self.assertIsNone(lab.propose(ref, [""]*5+["some text"]))

    def test_recovery(self):
        lab.nova.CASE = "R07"
        src = self.root/".local/state/caseweave-bench/nova-r07"
        lab.nova.fixture(src, True)
        ref = dict(file="edge.py",start=1,end=1,anchor="return i*150")
        lab.nova.write(src/"ds-refs.json", [ref])
        lab.nova.write(src/"ds-review.json", dict(pivots=[dict(question="q",if_false="x",refs=[1])],checks=[]))
        (src/"ds-report.md").write_text("test")
        names=["ds-report.md","ds-review.json","ds-refs.json","job.txt"]
        hashes={k:lab.digest((src/k).read_text()) for k in names}
        lab.nova.write(src/"run.json", dict(case="R07",check=False,order="D2",
            model="gpt-6-astra",effort="medium",archive_sha256=lab.nova.RELAY_SHA,
            review_origin="cold",review_plan=True,input_sha256=hashes))
        lab.nova.write(src/"usage.json",dict(DS=dict(status="invalid-evidence",
            steps=[{}],started=1,tools=2,failed_tools=0)))
        self.invoke("lab.py","repair","R07")
        dst=next(src.parent.glob("fixed-*"))
        self.assertEqual(lab.load(src,"ds-refs.json"),[ref])
        self.assertEqual(lab.load(dst,"ds-refs.json")[0]["end"],2)
        self.assertFalse((self.root/"calls").exists())
        (src/"ds-report.md").write_text("altered")
        self.invoke("lab.py","repair","R07",success=False)
        self.assertTrue(next(self.root.rglob("R07-D2-*.zip")).is_file())

    def test_batch(self):
        args=["R11","R12","R13","--name","check"]
        self.invoke("batch.py",*args)
        self.assertFalse((self.root/"calls").exists())
        for _ in range(2):
            self.invoke("batch.py",*args,"--run")
        self.assertEqual(len((self.root/"calls").read_text().splitlines()),3)
        with zipfile.ZipFile(next(self.root.rglob("results.zip"))) as z:
            self.assertEqual(len(z.namelist()),4)
            self.assertEqual(json.loads(z.read("batch.json"))["runs"]["R11"]["astra"]["total"],110)

    def test_failed_batch(self):
        self.env["FAULT"]="refs"
        args=["R11","R12","--name","interrupted","--run"]
        self.invoke("batch.py",*args,success=False)
        self.assertFalse((self.root/"calls").exists())
        del self.env["FAULT"]
        self.invoke("batch.py",*args,success=False)
        self.assertEqual(len((self.root/"calls").read_text().splitlines()),1)
        with zipfile.ZipFile(next(self.root.rglob("results.zip"))) as z:
            rows=json.loads(z.read("batch.json"))["runs"]
            self.assertEqual(rows["R11"]["status"],"invalid-evidence")
            self.assertEqual(rows["R12"]["status"],"ok")
