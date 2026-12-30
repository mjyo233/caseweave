"""Cross-process contract tests. No real clients on the generated bridge's search path."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from benchmarks.r20 import lab
import test_assessment as fx

FAKE = """
import json, sys
from pathlib import Path
base = Path(__file__).parent
name = Path(__file__).name
assert 'item in' in sys.stdin.read()
with (base/'calls').open('a') as log:
    print(name, file=log)
answer = (base/'answer').read_text()
if (base/'quota').exists():
    sys.exit('insufficient_quota SECRET')
usage = dict(input_tokens=413, cached_input_tokens=111, output_tokens=97,
             reasoning_output_tokens=45, SECRET=777)
if name == 'codex':
    assert '--ephemeral' in sys.argv and 'features.shell_tool=false' in sys.argv
    Path(sys.argv[sys.argv.index('-o')+1]).write_text(answer)
    if not (base/'invalid').exists():
        print(json.dumps(dict(type='thread.started', thread_id='fake')))
    print(json.dumps(dict(type='turn.completed', usage=usage)))
else:
    assert sys.argv[sys.argv.index('--tools')+1] == ''
    print(json.dumps(dict(subtype='success', result=answer, session_id='fake', usage=usage)))
"""


@unittest.skipUnless(shutil.which("node"), "needs Linux Node")
class NativeHost(unittest.TestCase):
    def scenario(self, mode, expected=None):
        with tempfile.TemporaryDirectory(prefix="lab 跨进程 ") as tmp:
            base = Path(tmp).resolve()
            clients = base / "bin"
            clients.mkdir()
            for name in ("codex", "claude"):
                exe = clients/name
                exe.write_text("#!"+sys.executable+"\n"+FAKE)
                exe.chmod(0o700)
            (clients/"answer").write_text(json.dumps(fx.ANSWER))
            if mode in ("quota", "invalid"):
                (clients/mode).touch()
            with patch.object(lab, "linux_path", return_value=str(clients)), \
                 patch.dict(os.environ, CASEWEAVE_CENTS="300"):
                run = lab.create(base, 0 if mode == "no-budget" else 300)
            (run.root/"run.txt").write_text("item in 1.1\nitem out 1.2\nitem implementation\nitem retest\n")
            trace = dict(fx.TRACE, checks=[dict(op="sub",args=[[2,2,"1.2"],[1,1,"1.1"]])])
            trace.pop("no_math")
            payload = dict(mode=mode, steps=[fx.OBS, trace, fx.CHALLENGE, fx.FINAL],
                           revision=fx.revision(""))
            if mode == "volume":
                # Exercise selection and paging with real fixture lines, without an answer key.
                refs = []
                for f in sorted(run.root.rglob("*")):
                    if not f.is_file() or f.name == "run.txt":
                        continue
                    for n, line in enumerate(f.read_text().splitlines(), 1):
                        if 12 <= len(line.strip()) <= 500:
                            refs.append(dict(file=f.relative_to(run.root).as_posix(),
                                             start=n, end=n, anchor=line.strip()[:12]))
                        if len(refs) == 67:
                            break
                    if len(refs) == 67:
                        break
                self.assertEqual(len(refs), 67)
                payload["steps"][0] = dict(fx.OBS, sources=fx.OBS["sources"] + refs)
                pivots = [dict(fx.PIVOT, question="Check %d?"%i, refs=[1,2,i]) for i in (5,36,71)]
                payload["steps"][3] = dict(fx.FINAL, pivots=pivots, report="long report " * 800)
                payload["revision"]["decisions"] = [dict(fx.TAKE, id=i) for i in (1,2,3)]
                answer = dict(fx.ANSWER, verdicts=[dict(fx.VERDICT, id=i) for i in (1,2,3)])
                (clients/"answer").write_text(json.dumps(answer))
            subprocess.run([shutil.which("node"), str(Path(__file__).with_name("lab_host.mjs").resolve())],
                           env=dict(HOME=tmp, PATH=str(clients), LANG="C.UTF-8"),
                           input=json.dumps(payload), text=True, cwd=run.base, timeout=35, check=True)
            log = clients/"calls"
            self.assertEqual(log.read_text().splitlines() if log.exists() else [], [expected] if expected else [])
            before = run.db.read_bytes()
            report, issue, detail = run.snapshot()
            self.assertEqual((issue, report["sources"]), ("lab-case", 71 if mode == "volume" else 4))
            self.assertEqual(len(report["attempts"]), int(bool(expected)))
            if not expected:
                self.assertEqual(report["review"], "pending")
            elif mode in ("quota", "invalid"):
                if mode == "invalid":
                    self.assertEqual(report["attempts"][0]["reports"][0]["input_tokens"], 413)
                self.assertEqual(report["review"], "failed")
                self.assertEqual(report["attempts"][0]["reserve_cents"], 300)
                self.assertIsNone(report["attempts"][0]["actual_cents"])
            else:
                self.assertEqual(report["attempts"][0]["reports"][0]["reasoning_output_tokens"], 45)
                self.assertEqual(report["delivery"], "reviewed_with_gaps" if mode == "gaps" else "revised")
                self.assertEqual(report["revision_errors"], 2 if mode == "gaps" else 0)
            with zipfile.ZipFile(lab.export(run)) as z:
                self.assertEqual(z.namelist(), ["summary.json"])
                summary = z.read("summary.json").decode()
                self.assertEqual(json.loads(summary), report)
                for value in (tmp, "private", "SECRET", issue, detail["ticket"], "item in"):
                    self.assertNotIn(value, summary)
            with zipfile.ZipFile(lab.export(run, True)) as z:
                self.assertEqual(json.loads(z.read("delivery.json"))["report"], payload["steps"][3]["report"])
                self.assertEqual(report["facts"], 1)
                if mode == "volume":
                    self.assertEqual(report["disagreements"], 3)
            self.assertEqual(before, run.db.read_bytes())

    def test_large_ledger_three_pivots_and_paged_delivery(self):
        self.scenario("volume", "codex")

    def test_codex_lost_reply(self):
        self.scenario("codex", "codex")

    def test_claude_lost_reply(self):
        self.scenario("claude", "claude")

    def test_two_rejected_amendments_and_read_only_delivery(self):
        self.scenario("gaps", "codex")

    def test_quota_then_later(self):
        self.scenario("quota", "codex")

    def test_malformed_codex_receipt_keeps_usage_and_stops(self):
        self.scenario("invalid", "codex")

    def test_card_without_dispatch(self):
        for mode in ("no-budget", "timeout", "stale", "switch-root", "local", "end"):
            with self.subTest(mode=mode):
                self.scenario(mode)
