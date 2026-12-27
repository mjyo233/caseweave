import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

import checkpoint
import lab
import recover
import windows


class Checkpoints(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name).resolve()
        self.win = self.out/"windows"
        self.folder = self.win/"testbed"
        self.folder.mkdir(parents=True)
        self.store = self.out/"checkpoints"/"DS"
        self.nova = lab.nova
        old = self.nova.CASE
        self.addCleanup(setattr,self.nova,"CASE",old)
        self.nova.CASE = "R14"

    def test_durations(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(windows.deadline(),10800)
            os.environ["NOVA_DSH_TIMEOUT"]="0"
            self.assertIsNone(windows.deadline())
            os.environ["NOVA_DSH_TIMEOUT"]="36001"
            self.assertEqual(windows.deadline(),36001)

    def test_interrupted(self):
        def slow(*args):
            p=self.folder/"ds-report.md"
            p.write_text("first")
            for i in range(100):
                if list(self.store.glob("ds-report.md.*")):
                    break
                time.sleep(.01)
            p.write_text("last"*2000001)
            raise subprocess.TimeoutExpired("local",5,output=b'{"type":"final","text":"partial"}')
        with patch.object(windows,"run",slow), self.assertRaises(subprocess.TimeoutExpired):
            checkpoint.run(self.out,self.win,"DS",checkpoint.PRIMARY,interval=.01)
        # Polling can also capture intermediate writes of the large report.
        for data in (b"first", b"last"*2000001):
            sha = hashlib.sha256(data).hexdigest()
            self.assertEqual((self.store/("ds-report.md."+sha)).read_bytes(), data)
        info=lab.load(self.store,"index.json")
        self.assertEqual(info["state"],"timeout")
        self.assertEqual(info["latest"]["ds-report.md"]["sha256"],sha)
        self.assertEqual(info["latest"]["ds-report.md"]["bytes"],8000004)
        self.assertEqual(next(self.store.glob("final.txt.*")).read_text(),"partial")

    def test_nonzero_partial(self):
        (self.folder/"ds-report.md").write_text("saved")
        (self.folder/"ds-refs.json").symlink_to(self.folder/"ds-report.md")
        proc=subprocess.CompletedProcess([],1,'{"type":"thinking","text":"secret"}','rate limit')
        with patch.object(windows,"run",return_value=proc):
            checkpoint.run(self.out,self.win,"DS",checkpoint.PRIMARY)
        info=lab.load(self.store,"index.json")
        self.assertEqual(info["category"],"rate_limit")
        self.assertEqual(list(info["latest"]),["ds-report.md"])
        self.assertFalse(any(b"secret" in p.read_bytes() for p in self.store.iterdir()))

    def test_cold_nonzero(self):
        self.folder.rmdir()
        self.nova.write(self.out/"run.json",dict(case="R14",archive_sha256=self.nova.archive_sha(),
            check=False,order="D2",model="gpt-6-astra",effort="medium"))
        def complete(*args):
            (self.folder/"ds-report.md").write_text("report")
            self.nova.write(self.folder/"ds-refs.json", [dict(file="native/format.h",
                start=1,end=1,anchor="pragma")])
            self.nova.write(self.folder/"ds-review.json",dict(
                pivots=[dict(question="why",if_false="other",refs=[1])],checks=[]))
            return subprocess.CompletedProcess([],1,"","")
        with patch.object(windows,"run",complete), patch.object(self.nova,"run_reviews") as review:
            self.nova.execute(self.out,self.win,False,"D2","gpt-6-astra")
        review.assert_called_once()
        ds = lab.load(self.out,"usage.json")["DS"]
        self.assertEqual((ds["process_exit"],ds["status"]),(1,"ok"))
        self.assertTrue(lab.load(self.out,"validation.json")["warnings"])

    def test_resume(self):
        self.folder.rmdir()
        self.nova.write(self.out/"run.json",dict(case="R14",archive_sha256=self.nova.archive_sha(),
            check=False,order="D2",model="gpt-6-astra",effort="medium"))
        def fail(*args):
            (self.folder/"ds-report.md").write_text("大"*42000)
            self.nova.write(self.folder/"ds-refs.json",[dict(file="native/format.h",
                start=1,end=1,anchor="pragma")])
            self.nova.write(self.folder/"ds-review.json",dict(
                pivots=[dict(question="why",if_false="other",refs=[1])],checks=[]))
            return subprocess.CompletedProcess([],1,'{"type":"status","phase":"step_end","usage":{"totalTokens":10}}','')
        with patch.object(windows,"run",fail),patch.object(self.nova,"codex",side_effect=AssertionError):
            # Recreate an old failure that stopped before admission.
            self.nova.fixture(self.out, True)
            self.folder.mkdir()
            proc = checkpoint.run(self.out,self.win,"DS",checkpoint.PRIMARY)
            stats, _ = self.nova.summarize(proc.stdout, True)
            self.nova.save(self.out, {"DS":dict(stats,status="failed")})
            lab.export(self.out,self.out/"export",compact=True)
            archive=next(self.out.glob("export/*.zip"))
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(len(z.read("checkpoints/DS/ds-report.md")),126000)
            with patch.object(self.nova.review, "D2_LIMIT", 100):
                with self.assertRaisesRegex(ValueError, "/100"):
                    recover.prepare(archive, self.out/"recovery")
            rejection = next((self.out/"recovery").glob("validation-*/validation.json"))
            data = json.loads(rejection.read_text())
            self.assertEqual(data["packet_budget"]["status"], "blocked")
            self.assertEqual(data["report_chars"], 42000)
            self.assertEqual(len(data["errors"]), 1)
            self.assertIn("/100", data["errors"][0])
            self.assertTrue(data["warnings"])
            self.assertEqual(list(rejection.parent.iterdir()), [rejection])
            for src in [archive,self.out]:
                target,_,_=recover.prepare(src,self.out/"recovery")
                self.assertEqual(lab.load(target,"validation.json")["report_chars"],42000)
                self.assertEqual(lab.load(target,"recovery.json")["original_status"],"failed")
                self.assertLess(lab.load(target,"review.json")["packet_chars"],8000)
            self.assertEqual(lab.load(self.out,"usage.json")["DS"]["status"],"failed")
