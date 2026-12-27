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
            model="gpt-6-astra",effort="medium",archive_sha256=lab.nova.corpus.INDEX["R07"][1],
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

    def test_harbor(self):
        import corpus
        from coverage_audit import reports, records
        cases = ("R17", "R18", "R19")
        self.invoke("batch.py", *cases, "--name", "harbor", "--run")
        self.assertEqual(len((self.root/"calls").read_text().splitlines()), 3)
        stats = list(reports(self.root/"caseweave-exports/harbor/results.zip"))
        self.assertEqual(len(stats), 3)
        self.assertTrue(all(r["joinable"] == r["anomaly_keys"] > 100 for r in stats))
        common = set()
        symptoms = set()
        for case in cases:
            manifest, files = corpus.read(case)
            common.add(tuple(sorted((n,h) for n,h in manifest.items() if not n.startswith("east/"))))
            symptoms.add(frozenset(records(files, "Harbor")[0]))
            self.assertGreater(corpus.stats(case)["log_lines"], 30000)
            for n, data in files.items():
                if n.startswith("west/sink"):
                    self.assertNotIn(b"stale", data)
                if n.startswith("vendor/"):
                    self.assertIn(b"Permission is hereby granted", data)
        self.assertEqual(len(common), 1)
        self.assertEqual(len(symptoms), 3)

    def test_mosaic(self):
        import corpus
        for name in ["../x", "/tmp/x", "a\\b", "a/./b", "judge/file", "x:1"]:
            self.assertFalse(corpus.valid_path(name))
        self.invoke("batch.py", "R14", "R15", "R16", "--name", "captures", "--run")
        self.assertEqual(len((self.root/"calls").read_text().splitlines()), 3)
        for case in ("R14", "R15", "R16"):
            stats = corpus.stats(case)
            self.assertGreater(stats["log_lines"], 25000)
            self.assertGreater(stats["source_files"], 100)
            self.assertGreater(stats["source_lines"], stats["vendor_lines"])
        from coverage_audit import reports
        stats = list(
            reports(self.root/"caseweave-exports/captures/results.zip"))
        self.assertEqual(len(stats), 3)
        self.assertTrue(all(r["joinable"] == r["anomaly_keys"] > 0 for r in stats))
        self.assertTrue(all(r["cited_pairs"] == 0 for r in stats))
        self.invoke("lab.py", "pack", "R14", "D2")
        with zipfile.ZipFile(next((self.root/"caseweave-exports").glob("R14-*.zip"))) as z:
            self.assertIn("testbed/vendor/LICENSE.pillow.txt", z.namelist())
            self.assertNotIn("testbed/manifest.json", z.namelist())

    def test_pair_audit(self):
        from coverage_audit import records
        files = {
            "incident/w21/access": b"1 G2 aabbccdd n9/1 110ms 202 ui=grey\n",
            "incident/w21/access.1": b"",
            "incident/w21/trace.tsv": b"1 n9 aabbccdd 0 22000\n",
        }
        self.assertEqual(len(records(files, "Delta")[1]), 1)
        files["incident/w21/trace.tsv"] *= 2
        self.assertEqual(len(records(files, "Delta")[1]), 0)
        files["incident/w21/trace.tsv"] = b""
        self.assertEqual(len(records(files, "Delta")[1]), 0)
