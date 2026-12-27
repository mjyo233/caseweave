"""Offline regression tests. All command-line model clients are stand-ins."""

import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location("runner", HERE / "__main__.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

FAKE = r"""
import sys,json,os,base64
from pathlib import Path
what=Path(sys.argv[0]).name
home=Path.home()
def emit(**keys):print(json.dumps(keys))
if what=="wslpath":
    print(sys.argv[-1])
elif what=="powershell.exe":
    script=base64.b64decode(sys.argv[-1]).decode("utf-16le")
    if 'ConvertTo-Json' in script:
        emit(temp=str(home),version='dsh-test',launcher='dsh.cmd')
    elif '--help' in script:
        print('--approval-policy')
    else:
        assert 'workspace-write' in script and 'auth-overlay.yml' in script
        path=next(home.glob('nova-*/testbed'))
        if (path/"bank.json").exists():
            assert not list(path.rglob("*.answer.txt")) and not (path/"ds-report.md").exists()
            assert "private verdict" not in (path/"bank.json").read_text()
            fault=os.getenv("FAULT")
            target=(path/"requests.json").exists()
            with (home/"vaultcalls").open("a") as f:f.write("T" if target else "A")
            emit(type="status",phase="step_end",usage=dict(totalTokens=60 if target else 50))
            if target:
                assert not (path/"ds-audit.json").exists()
                assert len(json.loads((path/"requests.json").read_text()))==1
                name="ds-target.json"
                status="search" if fault=="search_more" else "found"
                data=dict(id=1,refs=[1],add=[],status=status,finding="target result")
                if fault=="bad_target":data["refs"]=[999]
            else:
                name="ds-audit.json"
                data=dict(id=1,refs=[1],status="external" if fault=="external" else "search",need="test",finding="gap")
                if fault=="bad_audit":data["id"]=3
                if fault=="mutate":(path/"bank.json").write_text("{}")
            (path/name).write_text(json.dumps({"items":[data]}))
            sys.exit()
        if (path/"dispatch.json").exists():
            assert not any((path/n).exists() for n in ["D2.answer.txt","ds-report.md","ds-review.json","review.json"])
            assert (path/"ds-refs.json").is_file()
            tasks=json.loads((path/"dispatch.json").read_text())
            assert [x["id"] for x in tasks]==[1,2] and "private verdict" not in str(tasks)
            with (home/"dispatches").open("a") as f:f.write("1")
            emit(type="status",phase="step_end",usage=dict(totalTokens=77))
            emit(type="tool_call")
            fault=os.getenv("FAULT")
            if fault=="partial":emit(type="status",phase="step_end",usage={})
            if fault=="tools":emit(type="tool_call")
            src=path/"telemetry.py" if (path/"routing.py").exists() else next(p for p in sorted(path.rglob("*.c")) if p.read_text().startswith('#include'))
            plan={"refs":[dict(file=src.relative_to(path).as_posix(),start=1,end=1,anchor=src.read_text()[:6] if src.suffix==".py" else "#include",tasks=[2])],
                  "unresolved":[1],"checks":[]}
            if '"paths"' in (path.parent/"job.txt").read_text():
                plan["refs"][0].pop("tasks")
                del plan["unresolved"]
                plan["paths"]=[dict(task=n,steps=[[1,"what is required","contract"],[25,"where used","reference"]],counter=[[1],"alternative"],gap=None if n==1 else ["external","need a measurement"]) for n in (1,2)]
                if fault=="search":plan["paths"][1]["gap"][0]="search"
                if fault=="missing_path":plan["paths"].pop()
                if fault=="wrong_ref":plan["paths"][0]["steps"][0][0]=26
                if fault=="bad_anchor":plan["refs"][0]["anchor"]="does not exist"
            if fault=="empty":plan.update(refs=[],unresolved=[1,2])
            if fault=="uncovered":plan["unresolved"]=[]
            if fault=="tamper":(path/"dispatch.json").write_text("{}")
            (path/"ds-chain.json").write_text(json.dumps(plan))
            sys.exit()
        if (path/"ds-review.json").exists():
            assert "ds-chain.json" in (path.parent/"job.txt").read_text()
            assert not list(path.rglob("*.answer.txt")) and not list(path.rglob("*.prompt.txt"))
            assert not (path/"review.json").exists()
            assert "DO_NOT_LEAK_123" in (path/"ds-report.md").read_text()
            with (home/"chains").open("a") as f:f.write("1")
            emit(type="status",phase="step_end",usage=dict(totalTokens=77))
            src=path/"telemetry.py" if (path/"routing.py").exists() else next(p for p in sorted(path.rglob("*.c")) if p.read_text().startswith('#include'))
            plan={"refs":[dict(file=src.relative_to(path).as_posix(),start=1,end=1,anchor=src.read_text()[:6] if src.suffix==".py" else "#include",pivots=[1])],
                  "unresolved":[],"checks":[dict(pivot=1,expr=["count","def collect" if src.suffix==".py" else "#include"])]}
            if os.getenv("FAULT")=="number":plan["checks"][0]["expr"]=["sub",[1,1,"999"],[1,1,"555"]]
            if os.getenv("FAULT")=="modify":(path/"ds-review.json").write_text("tampered")
            (path/"ds-chain.json").write_text(json.dumps(plan))
            sys.exit()
        if (path/"evidence.json").exists():
            assert {p.name for p in path.iterdir()}=={"ISSUE.md","evidence.json","ds-refs.json","ds-report.md"}
            assert "只补生成" in (path.parent/"job.txt").read_text()
            assert "第三个文件" not in (path.parent/"job.txt").read_text()
            assert "Nova" in json.loads((path/"evidence.json").read_text())[0]["lines"]["1"]
            with (home/"supplements").open("a") as marker: marker.write("1")
            emit(type="status",phase="step_end",usage=dict(totalTokens=45))
            fault=os.getenv("FAULT")
            if fault=="error":sys.exit(1)
            if fault=="modify":(path/"ds-report.md").write_text("tampered")
            plan={"pivots":[{"question":"测试前提","if_false":"排除","refs":[1]}],"checks":[]}
            if fault!="missing":(path/"ds-review.json").write_text(json.dumps({} if fault=="bad_plan" else plan))
            sys.exit()
        (path/'ds-report.md').write_text("DO_NOT_LEAK_123")
        refs=[dict(file='ISSUE.md',start=1,end=1,anchor="Nova")]
        if (path/"adapter/port.h").exists():
            refs=[dict(file="adapter/port.h",start=1,end=1,anchor="stddef.h")]
        if (path/"native/format.h").exists():
            refs=[dict(file="native/format.h",start=1,end=1,anchor="pragma")]
        if (path/"svc/config.py").exists():
            refs=[dict(file="svc/config.py",start=1,end=1,anchor="def effective")]
        if (path/"routing.py").exists():
            assert not list(path.rglob("*.zip")) and not (path/"judge").exists()
            refs=[dict(file="routing.py",start=1,end=1,anchor="def resolve")]*24
            refs[-1]=dict(file="logs/field.log",start=1,end=1,anchor=(path/"logs/field.log").read_text()[:8])
        if os.getenv('FAULT')=='refs':refs[0]['file']='ds-report.md'
        (path/'ds-refs.json').write_text(json.dumps(refs))
        if 'D' in os.environ["EXPECTED_ORDER"]:
            assert "ds-review.json" in (path.parent/"job.txt").read_text()
            checks=[]
            if (path/"ISSUE.md").read_text().startswith("# R01"):
                checks=[dict(op="sub",args=[[24,1,"1"],[24,1,"0"]])]
            (path/"ds-review.json").write_text(json.dumps({"pivots":[{"question":"测试前提","if_false":"排除","refs":[1]}],"checks":checks}))
        for i in range(2):
            emit(type="status",phase="step_end",usage=dict(inputTokens=40,cacheReadTokens=8,outputTokens=5,totalTokens=45))
        emit(type="thinking",text="never-save-this")
        emit(type="final",text="done")
elif what=="codex":
    if "exec" not in sys.argv:print("test version");sys.exit()
    assert sys.argv[sys.argv.index('-m')+1]==os.getenv('EXPECTED_MODEL','gpt-6-astra') and 'resume' not in sys.argv
    if os.getenv("FAULT")=="model":
        emit(type="turn.started")
        emit(type="turn.failed",error=dict(message="The model is not supported secret-example"))
        sys.exit(1)
    prompt=sys.stdin.read()
    log=home/'calls'
    index=len(log.read_text().splitlines()) if log.exists() else 0
    arm=os.environ['EXPECTED_ORDER'][0 if prompt.startswith(("工单","现场工单")) else index]
    assert ('DO_NOT_LEAK_123' in prompt)==(arm=='A')
    if prompt.startswith(('# R','工单','现场工单')):
        assert '正常组为何不挂' not in prompt
    else:
        assert ('独立判断' in prompt)==(arm=='B' or 'strong_inference' in prompt)
    assert '仅返回 JSON 对象' in prompt
    if arm=='C': assert 'snapshot' not in prompt
    if arm=='D':
        assert not any(x.startswith("mcp_servers.nova") for x in sys.argv)
        assert 'mcp_servers={}' in sys.argv and '禁止调用工具' in prompt
        with log.open('a') as f:print(os.getcwd(),file=f)
        emit(type="turn.started")
        if "strong_inference" in prompt and "grade" in prompt:
            assert "private verdict" not in prompt
            grade=dict(candidate="candidate",location="file",grade="conditional",refs=[1],missing=["trace"],alternatives=["alternative"],verification="test")
            if os.getenv("FAULT")=="bad_grade":grade["grade"]="demonstrated"
            emit(type="item.completed",item=dict(type="agent_message",text=json.dumps(dict(answer="sample",rca=grade,followups=[],verdicts=[dict(status="refute",refs=[1])]))))
            emit(type="turn.completed",usage=dict(input_tokens=100,output_tokens=10))
            sys.exit()
        if prompt.startswith("# R"):
            rows=[dict(task=t,reason="why",stop="enough") for t in ("trace","compare")]
            emit(type="item.completed",item=dict(type="agent_message",text=json.dumps(dict(answer="private verdict",followups=rows,verdicts=[dict(status="unknown",refs=[1])]))))
            emit(type="turn.completed",usage=dict(input_tokens=100,output_tokens=10))
            sys.exit()
        emit(type="item.completed",item=dict(type="agent_message",text=json.dumps(dict(answer="E1",followups=[],verdicts=[dict(status="support",refs=[1])]*(1 if "测试前提" in prompt else 3)))))
        emit(type="turn.completed",usage=dict(input_tokens=100,output_tokens=10))
        sys.exit()
    args=json.loads(next(x for x in sys.argv if x.startswith("mcp_servers.nova.args=")).split("=",1)[1])
    assert not (Path(args[1])/'ds-report.md').exists()
    assert 'Nova R7' in prompt
    with log.open('a') as f:print(os.getcwd(),file=f)
    emit(type="turn.started")
    emit(type="item.completed",item=dict(type="mcp_tool_call",status="completed"))
    emit(type="item.completed",item=dict(type="agent_message",text="test answer"))
    emit(type="turn.completed",usage=dict(input_tokens=100,cached_input_tokens=40,output_tokens=10,reasoning_output_tokens=3))
    if os.getenv('FAULT')=='codex':sys.exit(1)
"""


class Nova(unittest.TestCase):
    def test_relay_cases(self):
        from unittest.mock import patch
        for case in runner.CASES[1:]:
            with patch.object(runner, "CASE", case):
                dest = self.root / case
                files = runner.fixture(dest, True)
                root = dest / "testbed"
                self.assertEqual(set(files), {
                    p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()
                })
                if runner.corpus.INDEX[case][0] == "Delta":
                    self.assertIn("incident/w21/trace.tsv", files)
                    self.assertNotIn(case, (root / "ISSUE.md").read_text())
                elif runner.corpus.INDEX[case][0] == "Harbor":
                    self.assertIn("adapter/link.py", files)
                    self.assertNotIn(case, (root / "ISSUE.md").read_text())
                    self.assertFalse(any(n.endswith((".diff", ".patch", ".json")) for n in files))
                elif runner.corpus.INDEX[case][0] == "Mosaic":
                    self.assertIn("vendor/PIL/Image.py", files)
                    self.assertIn("vendor/LICENSE.pillow.txt", files)
                    self.assertNotIn(case, (root / "ISSUE.md").read_text())
                else:
                    self.assertEqual((root / "ISSUE.md").read_text().splitlines()[0], "# " + case)
                self.assertNotIn("manifest.json", files)
                self.assertIn("ds-review.json", (dest / "job.txt").read_text())
                self.assertFalse(runner.matches(dict(archive_sha256=runner.corpus.INDEX["R01"][1])))
        with patch.dict(runner.corpus.INDEX, {"R01": ("Relay10", "bad", "paths", ("R01",))}):
            with patch.object(runner, "CASE", "R01"):
                with self.assertRaises(ValueError):
                    runner.fixture(self.root)
        self.replay("--case", "R07", "--check-case")
        self.replay("--case", "R99", "--check-case", ok=False)
        self.replay("--case", "R01", "--run", ok=False)
        self.assertFalse((self.root / "calls").exists())

    def test_relay_pipeline(self):
        def run(arm, source=None):
            args = ["--case", "R01", "--order", arm, "--run"]
            if source:
                args.extend(["--from-ds", source])
            self.replay(*args)
            calls = self.root / "calls"
            self.assertEqual(len(calls.read_text().splitlines()), 1)
            calls.unlink()
            dst = next(self.root.rglob(arm + ".prompt.txt")).parent
            meta = json.loads((dst / "run.json").read_text())
            self.assertEqual(meta["case"], "R01")
            self.assertEqual(meta["archive_sha256"], runner.corpus.INDEX["R01"][1])
            return dst

        d2 = run("D2")
        audit = json.loads((d2 / "review.json").read_text())
        self.assertEqual(audit["baseline_selected"], [1])
        self.assertEqual(audit["checks"][0]["result"], 1)
        self.assertIsNone(audit["baseline_prompt_sha256"])
        self.assertEqual(set(json.loads((d2 / "usage.json").read_text())), {"DS", "D2"})
        self.replay("--case", "R01", "--validate-only", d2, "--order", "D2")
        for src in (d2, "latest-D2"):
            self.replay("--case", "R02", "--validate-only", src, "--order", "D3", ok=False)
        run("D3", "latest-D2")
        run("E3", d2)
        e4 = run("E4", "latest-E3")
        bank = json.loads((e4 / "bank-seed.json").read_text())
        self.assertEqual(set(bank["extensions"]), {"E3", "D3"})
        self.replay("--case", "R07", "--validate-only", e4, "--order", "E4", ok=False)
        self.replay("--case", "R01", "--validate-only", e4, "--order", "E4")
        self.assertFalse((self.root / "calls").exists())

    def make_d2(self):
        src = self.legacy()
        self.replay("--run", "--from-ds", src, "--order", "D", "--supplement-review")
        first = next(self.root.rglob("comparison.json")).parent
        (self.root / "calls").unlink()
        self.replay("--run", "--from-ds", first, "--order", "D2")
        (self.root / "calls").unlink()
        d2 = next(self.root.rglob("D2.prompt.txt")).parent
        (d2 / "D2.answer.txt").write_text("FORBIDDEN")
        return d2

    def initial(self):
        src = self.make_d2()
        # Existing D2 archives predate answer digests.
        meta = json.loads((src / "run.json").read_text())
        del meta["output_sha256"]
        runner.write(src / "run.json", meta)
        runner.write(
            src / "D2.answer.txt",
            dict(
                answer="private verdict",
                verdicts=[dict(status="unknown", refs=[1])],
                followups=[
                    dict(task=t, reason="why", stop="enough")
                    for t in ("trace", "compare")
                ],
            ),
        )
        return src

    def test_e_digest(self):
        src = self.make_d2()
        result = self.replay("--run", "--from-ds", src, "--order", "E", ok=False)
        self.assertIn("初审答案已改变", result.stdout + result.stderr)
        self.assertFalse((self.root / "dispatches").exists())

    def test_e_dispatch(self):
        src = self.initial()
        self.replay("--validate-only", "latest-D2", "--order", "E")
        self.assertFalse((self.root / "dispatches").exists())
        self.replay("--from-ds", "latest-D2", "--order", "E", "--run")
        dst = next(self.root.rglob("E.prompt.txt")).parent
        self.assertEqual(
            (dst / "D2.answer.txt").read_bytes(), (src / "D2.answer.txt").read_bytes()
        )
        prompt = (dst / "E.prompt.txt").read_text()
        data = json.loads(
            next(x for x in prompt.splitlines() if x.startswith('{"pivots"'))
        )
        self.assertEqual(list(data["prior_sources"]), ["E1"])
        self.assertEqual(data["delta"]["links"], {"E25": [2]})
        self.assertEqual(data["prior_answer"], "private verdict")
        metrics = json.loads((dst / "comparison.json").read_text())
        self.assertEqual(
            (
                metrics["codex_total"],
                metrics["review_total"],
                metrics["incremental_tokens"],
            ),
            (110, 220, 187),
        )
        self.assertIsNone(metrics["experiment_total"])
        self.replay("--validate-only", dst, "--order", "E")
        (dst / "D2.answer.txt").write_text("{}")
        self.replay("--from-ds", dst, "--order", "E", "--run", ok=False)
        self.assertEqual((self.root / "dispatches").read_text(), "1")
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)

    def finished_e(self):
        src = self.initial()
        self.replay("--from-ds", src, "--order", "E", "--run")
        (self.root / "calls").unlink()
        (self.root / "powershell.exe").unlink()
        return next(self.root.rglob("E.prompt.txt")).parent

    def e4_source(self):
        src = self.initial()
        self.replay("--run", "--from-ds", src, "--order", "E3")
        (self.root / "calls").unlink()
        dst = next(self.root.rglob("E3.prompt.txt")).parent
        (dst / "E3.answer.txt").write_text("DO_NOT_LEAK_123")
        return dst

    def test_e4_two_roles_and_resume(self):
        src = self.e4_source()
        self.replay("--validate-only", src, "--order", "E4")
        self.assertFalse((self.root / "vaultcalls").exists())
        self.replay("--run", "--from-ds", "latest-E3", "--order", "E4")
        dst = next(self.root.rglob("E4.prompt.txt")).parent
        self.assertEqual((self.root / "vaultcalls").read_text(), "AT")
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)
        self.assertEqual(
            json.loads((dst / "rca.json").read_text())["grade"], "conditional"
        )
        metrics = json.loads((dst / "comparison.json").read_text())
        self.assertEqual(
            (metrics["incremental_tokens"], metrics["review_total"]), (220, 220)
        )
        (self.root / "powershell.exe").unlink()
        (self.root / "calls").unlink()
        self.replay("--validate-only", dst, "--order", "E4")
        self.replay("--run", "--from-ds", dst, "--order", "E4")
        other = next(
            p.parent for p in self.root.rglob("E4.prompt.txt") if p.parent != dst
        )
        self.assertEqual(
            (dst / "E4.prompt.txt").read_bytes(), (other / "E4.prompt.txt").read_bytes()
        )
        self.assertEqual(
            json.loads((other / "comparison.json").read_text())["incremental_tokens"],
            110,
        )
        (dst / "bank-seed.json").write_text("{}")
        self.replay("--validate-only", dst, "--order", "E4", ok=False)

    def test_e4_skip_target(self):
        from unittest.mock import patch

        src = self.e4_source()
        with patch.dict(os.environ, FAULT="external"):
            self.replay("--run", "--from-ds", src, "--order", "E4")
        self.assertEqual((self.root / "vaultcalls").read_text(), "A")
        dst = next(self.root.rglob("E4.prompt.txt")).parent
        self.assertEqual(
            json.loads((dst / "comparison.json").read_text())["incremental_tokens"], 160
        )

    def test_e4_stop(self):
        from unittest.mock import patch

        src = self.e4_source()
        for fault in ("bad_audit", "bad_target", "search_more", "mutate"):
            with patch.dict(os.environ, FAULT=fault):
                self.replay("--run", "--from-ds", src, "--order", "E4", ok=False)
        self.assertFalse((self.root / "calls").exists())
        with patch.dict(os.environ, FAULT="bad_grade"):
            self.replay("--run", "--from-ds", src, "--order", "E4", ok=False)
        self.assertFalse(list(self.root.rglob("rca.json")))
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)

    def test_e4_budget_checkpoint(self):
        src = self.e4_source()
        self.replay(
            "--run",
            "--from-ds",
            src,
            "--order",
            "E4",
            "--ds-token-limit",
            "49",
            ok=False,
        )
        self.assertFalse((self.root / "calls").exists())
        dst = next(self.root.rglob("ds-audit.json")).parent
        errors = json.loads((dst / "validation.json").read_text())["errors"]
        self.assertTrue(any("超过 49" in e for e in errors), errors)
        self.replay("--run", "--from-ds", dst, "--order", "E4")
        self.assertEqual((self.root / "vaultcalls").read_text(), "AT")
        resumed = next(self.root.rglob("E4.prompt.txt")).parent
        self.assertEqual(
            json.loads((resumed / "comparison.json").read_text())["incremental_tokens"],
            170,
        )

    def test_e4_grade_contract(self):
        rca = dict(
            candidate="input",
            location="source",
            grade="demonstrated",
            refs=[1],
            missing=[],
            alternatives=["other"],
            verification="replay",
        )

        def valid(status):
            return runner.vault.valid_grade(
                json.dumps(dict(rca=rca, verdicts=[dict(status=status, refs=[1])])),
                dict(selected=[1]),
            )

        self.assertTrue(valid("support"))
        self.assertFalse(valid("unknown"))
        rca["missing"] = ["observation"]
        self.assertFalse(valid("support"))
        for grade in ("strong_inference", "conditional", "insufficient"):
            rca["grade"] = grade
            self.assertTrue(valid("unknown"))
        rca["refs"] = [2]
        self.assertFalse(valid("unknown"))

    def test_e4_bank_overlap(self):
        import hashlib

        content = "line one\nline two\nline three"
        (self.root / "notes").write_text(content)
        b = runner.vault.Bank(
            self.root,
            {"notes": hashlib.sha256(content.encode()).hexdigest()},
            "archive",
            "baseline",
        )
        a = dict(file="notes", start=1, end=2, anchor="line two")
        b.add("X:1", a)
        self.assertEqual(b.add("Y:1", dict(a, start=2, end=3)), ([1, 2], True))
        self.assertEqual(b.add("Z:1", a), ([1], False))
        self.assertEqual(len(b.locations), 3)
        self.assertEqual(b.view()["2"], ["notes", "3 line three"])
        with self.assertRaises(ValueError):
            b.add("bad", dict(a, file="../notes"))
        with self.assertRaises(ValueError):
            b.add("bad", dict(a, anchor="wrong"))

    def test_e3_only(self):
        src = self.initial()
        self.replay("--validate-only", "latest-D2", "--order", "E3")
        self.assertFalse((self.root / "dispatches").exists())
        self.replay("--run", "--from-ds", "latest-D2", "--order", "E3")
        dst = next(self.root.rglob("E3.prompt.txt")).parent
        packet = json.loads(
            next(
                l
                for l in (dst / "E3.prompt.txt").read_text().splitlines()
                if l.startswith('{"pivots"')
            )
        )
        self.assertEqual(len(packet["prior_sources"]), 24)
        self.assertEqual(packet["delta"]["links"], {"E25": [1, 2]})
        self.assertEqual(packet["delta"]["unresolved"], [2])
        self.assertEqual(
            packet["tasks"],
            [
                dict(id=i, **row)
                for i, row in enumerate(
                    json.loads((src / "D2.answer.txt").read_text())["followups"], 1
                )
            ],
        )
        self.assertTrue(json.loads((dst / "acceptance.json").read_text())["eligible"])
        metrics = json.loads((dst / "comparison.json").read_text())
        self.assertEqual(
            (metrics["incremental_tokens"], metrics["review_total"]), (187, 220)
        )
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)
        self.assertEqual((self.root / "dispatches").read_text(), "1")
        self.replay("--validate-only", dst, "--order", "E3")
        (dst / "dispatch.json").write_text("[]")
        self.replay("--run", "--from-ds", dst, "--order", "E3", ok=False)
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)

    def test_e3_pause_and_resume(self):
        src = self.initial()
        self.replay(
            "--run",
            "--from-ds",
            src,
            "--order",
            "E3",
            "--ds-token-limit",
            "70",
            ok=False,
        )
        self.assertFalse((self.root / "calls").exists())
        (self.root / "powershell.exe").unlink()
        paused = next(self.root.rglob("ds-chain.json")).parent
        self.replay("--run", "--from-ds", paused, "--order", "E3")
        dst = next(self.root.rglob("E3.prompt.txt")).parent
        self.assertEqual(
            json.loads((dst / "comparison.json").read_text())["incremental_tokens"], 110
        )
        self.assertEqual((self.root / "dispatches").read_text(), "1")

    def test_e3_stop_before_review(self):
        from unittest.mock import patch

        src = self.initial()
        for fault in ("search", "missing_path", "wrong_ref", "bad_anchor"):
            with patch.dict(os.environ, FAULT=fault):
                self.replay("--run", "--from-ds", src, "--order", "E3", ok=False)
        self.replay(
            "--run", "--from-ds", src, "--order", "E3", "--delta-chars", "50", ok=False
        )
        self.replay("--run", "--order", "E3", ok=False)
        record = json.loads(next(self.root.rglob("acceptance.json")).read_text())
        self.assertEqual(record["pending_search"], [2])
        self.assertFalse(record["eligible"])
        self.assertFalse((self.root / "calls").exists())

    def test_e3_counter_scope(self):
        path = dict(
            task=1,
            steps=[[1, "source", "a"], [25, "sink", "b"]],
            counter=[list(range(1, 19)), "alternatives"],
            gap=None,
        )
        raw = dict(
            refs=[dict(file="sample", start=1, end=1, anchor="test")],
            paths=[path],
            checks=[],
        )

        def parse():
            return runner.evidence_plan.prepare(raw, [dict(id=1)], 24)

        self.assertEqual(parse()["unresolved"], [])
        for ids in ([1, 1], [1, 26], [0], [True], [[]]):
            path["counter"] = [ids, "check"]
            with self.assertRaisesRegex(ValueError, "任务 1 counter"):
                parse()
        path["counter"] = [[1], "x" * 121]
        with self.assertRaisesRegex(ValueError, "120"):
            parse()

    def test_integer_after_addition(self):
        match = runner.chain.contains_integer
        for line in ("offset+0x15", "(base)+0x15UL", "v[1]+0x15", "mask = 0x15;"):
            self.assertTrue(match(line, "0x15"))
        for line in ("a0x15", "x+0x150", "x+0x15foo", "x=-0x15", "x=+0x15"):
            self.assertFalse(match(line, "0x15"))
        for line in ("1e+12", "1.0E+12", "0x1p+12", "v=-12", "v=12.3", "v=.12"):
            self.assertFalse(match(line, "12"))
        self.assertTrue(match("age+12", "12"))

    def test_e3_non_code_paths(self):
        from copy import deepcopy

        raw = dict(
            refs=[dict(file="sample.csv", start=1, end=1, anchor="rows")],
            paths=[
                dict(
                    task=1,
                    steps=[[1, "units?", "ms"], [3, "elapsed?", "difference"]],
                    counter=[[1], "check units"],
                    gap=None,
                )
            ],
            checks=[
                dict(
                    task=1,
                    expr=["sub", [3, 1, "10"], [1, 1, "4"]],
                    basis=1,
                    meaning="subtract timestamps in ms",
                )
            ],
        )

        def parse(obj):
            return runner.evidence_plan.prepare(obj, [dict(id=1)], 2)

        self.assertEqual(parse(raw)["refs"][0]["tasks"], [1])
        for field, value in [
            ("basis", 2),
            ("meaning", ""),
            ("expr", ["sub", [2, 1, "10"], [1, 1, "4"]]),
        ]:
            bad = deepcopy(raw)
            bad["checks"][0][field] = value
            with self.assertRaises(ValueError):
                parse(bad)
        for field, value in [
            ("task", True),
            ("counter", [[], "unchecked"]),
            ("steps", [[3, "why", "a"], [3, "what", "b"]]),
            ("gap", ["other", "missing"]),
        ]:
            bad = deepcopy(raw)
            bad["paths"][0][field] = value
            with self.assertRaises(ValueError):
                parse(bad)
        raw["refs"].append(dict(raw["refs"][0]))
        with self.assertRaises(ValueError):
            parse(raw)

    def test_e2_only(self):
        src = self.finished_e()
        (src / "E.answer.txt").write_text("DO_NOT_LEAK_123")
        self.replay("--validate-only", src, "--order", "E2")
        self.assertFalse((self.root / "calls").exists())
        self.replay("--run", "--from-ds", "latest-E", "--order", "E2")
        dst = next(self.root.rglob("E2.prompt.txt")).parent
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)
        self.assertEqual((self.root / "dispatches").read_text(), "1")
        for name in (
            "ds-chain.json",
            "dispatch.json",
            "D2.answer.txt",
            "ds-review.json",
            "ds-refs.json",
        ):
            self.assertEqual((src / name).read_bytes(), (dst / name).read_bytes())

        def packet(p):
            return json.loads(
                next(x for x in p.read_text().splitlines() if x.startswith('{"pivots"'))
            )

        old = packet(src / "E.prompt.txt")
        new = packet(dst / "E2.prompt.txt")
        self.assertEqual(len(old["prior_sources"]), 1)
        old["prior_sources"] = packet(next(self.root.rglob("D2.prompt.txt")))["sources"]
        self.assertEqual(new, old)
        self.assertEqual(
            json.loads((dst / "review.json").read_text())["selected"],
            list(range(1, 26)),
        )
        metrics = json.loads((dst / "comparison.json").read_text())
        self.assertEqual(metrics["incremental_tokens"], 110)
        self.assertEqual(metrics["review_total"], 220)
        self.assertNotIn("E", json.loads((dst / "usage.json").read_text()))

    def test_e2_requires_frozen_e(self):
        src = self.finished_e()
        for name in (
            "E.prompt.txt",
            "D2.answer.txt",
            "dispatch.json",
            "ds-chain.json",
            "review.json",
            "d2-baseline.json",
        ):
            path = src / name
            before = path.read_bytes()
            path.write_text("{}")
            self.replay("--run", "--from-ds", src, "--order", "E2", ok=False)
            path.write_bytes(before)
        usage = json.loads((src / "usage.json").read_text())
        del usage["E"]
        runner.write(src / "usage.json", usage)
        for source in (
            src,
            "latest-E",
            "latest-D2",
            next(self.root.rglob("D2.prompt.txt")).parent,
        ):
            self.replay("--run", "--from-ds", source, "--order", "E2", ok=False)
        self.assertFalse((self.root / "calls").exists())
        self.assertEqual((self.root / "dispatches").read_text(), "1")

    def test_e_soft_targets(self):
        from contextlib import redirect_stdout
        from io import StringIO

        budget = runner.dispatch.Budget()

        def check(tools, observed, **options):
            stats = runner.telemetry([{"total": observed}, {}], 2)
            runner.dispatch.gate(
                dict(tools=tools, total=None, audit=stats["audit"]),
                runner.dispatch.Budget(**options),
            )

        with redirect_stdout(StringIO()) as output:
            check(20, 158246)
            check(budget.tools + 1, budget.tokens + 1)
            check(1, budget.tokens + 1, enforce_tools=True)
            check(budget.tools + 1, 1, enforce_tokens=True)
        self.assertEqual(output.getvalue().count("继续校验证据"), 4)
        with self.assertRaises(ValueError):
            check(20, 158246, tokens=150000, enforce_tokens=True)
        with self.assertRaises(ValueError):
            check(20, 158246, strict=True)
        with self.assertRaises(ValueError):
            runner.dispatch.gate(
                dict(tools=1, total=None, audit=runner.telemetry([{}], 1)["audit"]),
                budget,
            )

    def test_invalid_budget_diagnostic(self):
        for value in ("0", "bad"):
            result = self.replay("--order", "E", "--run", "--ds-token-limit", value, ok=False)
            path = Path(result.stderr.strip().split("诊断文件 ")[-1])
            self.assertEqual(path.name, "validation.json")
            self.assertIn("预算必须", json.loads(path.read_text())["errors"][0])

    def test_e_budget_resume(self):
        src = self.initial()
        from unittest.mock import patch
        with patch.dict(os.environ, FAULT="tools"):
            self.replay(
                "--from-ds",
                src,
                "--order",
                "E",
                "--run",
                "--ds-token-limit",
                "76",
                "--ds-tool-limit",
                "1",
                ok=False,
            )
        self.assertFalse((self.root / "calls").exists())
        dst = next(self.root.rglob("ds-chain.json")).parent
        errors = json.loads((dst / "validation.json").read_text())["errors"]
        self.assertTrue(any("超过 76" in e for e in errors), errors)
        self.assertTrue(any("DS 调用" in e for e in errors), errors)
        (self.root / "powershell.exe").unlink()
        self.replay("--from-ds", dst, "--order", "E", "--run")
        new = next(self.root.rglob("E.prompt.txt")).parent
        self.assertEqual(
            json.loads((new / "comparison.json").read_text())["incremental_tokens"], 110
        )
        self.assertEqual((self.root / "dispatches").read_text(), "1")

    def test_e_reject(self):
        from unittest.mock import patch

        src = self.initial()
        for fault, opts in [
            ("empty", []),
            ("uncovered", []),
            ("tamper", []),
            ("partial", ["--strict-usage"]),
            ("tools", ["--ds-tool-limit", "1"]),
            ("", ["--delta-chars", "15"]),
        ]:
            with patch.dict(os.environ, FAULT=fault):
                self.replay("--from-ds", src, "--order", "E", "--run", *opts, ok=False)
        p = src / "D2.answer.txt"
        obj = json.loads(p.read_text())
        obj["followups"][1] = obj["followups"][0]
        for tasks in [obj["followups"], []]:
            runner.write(
                p,
                dict(obj, followups=tasks, verdicts=[dict(status="support", refs=[1])]),
            )
            self.replay("--from-ds", src, "--order", "E", "--run", ok=False)
        self.replay("--order", "E", "--run", ok=False)
        self.assertEqual(len((self.root / "dispatches").read_text()), 6)
        self.assertFalse((self.root / "calls").exists())

    def test_d3_only(self):
        d2 = self.make_d2()
        before = {f: f.read_bytes() for f in d2.iterdir() if f.is_file()}
        self.replay("--validate-only", "latest-D2", "--order", "D3")
        self.assertFalse((self.root / "chains").exists())
        self.replay("--run", "--from-ds", "latest-D2", "--order", "D3")
        d3 = next(self.root.rglob("D3.prompt.txt")).parent
        self.assertEqual(
            before, {f: f.read_bytes() for f in d2.iterdir() if f.is_file()}
        )
        self.assertEqual((self.root / "chains").read_text(), "1")
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)
        self.assertEqual(
            list(json.loads((d3 / "usage.json").read_text())),
            ["DS", "DS_review", "DS_chain", "D3"],
        )
        self.assertEqual(
            json.loads((d3 / "comparison.json").read_text())["incremental_tokens"], 187
        )

        def raw(p):
            return json.loads(
                next(
                    l for l in p.read_text().splitlines() if l.startswith('{"pivots":')
                )
            )

        old = raw(d2 / "D2.prompt.txt")
        new = raw(d3 / "D3.prompt.txt")
        self.assertEqual(old["pivots"], new["pivots"])
        self.assertTrue(all(new["sources"][k] == v for k, v in old["sources"].items()))
        self.assertEqual(len(new["sources"]), 25)
        self.assertGreater(new["calculations"][0]["result"], 0)
        self.assertNotIn("FORBIDDEN", (d3 / "D3.prompt.txt").read_text())
        (self.root / "powershell.exe").unlink()
        (self.root / "calls").unlink()
        self.replay("--validate-only", d3, "--order", "D3")
        self.replay("--run", "--from-ds", d3, "--order", "D3")
        self.assertEqual((self.root / "chains").read_text(), "1")
        metrics = [
            json.loads(p.read_text())["incremental_tokens"]
            for p in self.root.rglob("comparison.json")
            if (p.parent / "D3.prompt.txt").exists()
        ]
        self.assertEqual(sorted(metrics), [110, 187])

    def test_d3_stop(self):
        from unittest.mock import patch

        d2 = self.make_d2()
        with patch.dict(os.environ, FAULT="modify"):
            self.replay("--run", "--from-ds", d2, "--order", "D3", ok=False)
        (d2 / "ds-review.json").write_text("{}")
        self.replay("--run", "--from-ds", d2, "--order", "D3", ok=False)
        self.replay("--run", "--order", "D3", ok=False)
        self.assertFalse((self.root / "calls").exists())
        self.assertEqual((self.root / "chains").read_text(), "1")

    def test_d3_partial_calculation(self):
        from unittest.mock import patch
        d2 = self.make_d2()
        with patch.dict(os.environ, FAULT="number"):
            self.replay("--run", "--from-ds", d2, "--order", "D3")
        out = next(self.root.rglob("D3.prompt.txt")).parent
        audit = json.loads((out/"review.json").read_text())
        self.assertEqual(audit["checks"][-1]["status"], "skipped")
        self.assertNotIn("result", audit["checks"][-1])
        self.assertTrue(json.loads((out/"validation.json").read_text())["warnings"])

    def test_chain_calculations(self):
        source = {(1, 1): "alpha=34, beta=0x1fUL, bits=0xff, width=65"}

        def calc(expr):
            return runner.chain.expression(expr, source, None, None)

        a, b, c, d = ([1, 1, x] for x in ["34", "0x1f", "0xff", "65"])
        self.assertEqual(calc(["and", ["xor", a, b], c]), 61)
        self.assertEqual(calc(["mod", a, b]), 3)
        self.assertEqual(calc(["shr", a, ["sub", a, b]]), 4)
        for expr in [
            ["shl", a, d],
            ["sub", a, [1, 1, "4"]],
            ["eq", a, [1, 1, "0x1"]],
            ["div", a, ["sub", b, b]],
            ["add", ["lt", b, a], c],
        ]:
            with self.assertRaises(ValueError):
                calc(expr)

    def test_chain_reject_uncovered_or_too_large(self):
        (self.root / "memo").write_text("Alpha\nBeta extensions\n" + "x" * 14500 + "\n")
        refs = [dict(file="memo", start=1, end=1, anchor="Alpha")]
        plan = {
            "pivots": [
                dict(question=q, if_false="change", refs=[1]) for q in ["a", "b"]
            ],
            "checks": [],
        }
        packet, audit = runner.review.compile_packet(
            self.root, refs, plan, "issue", all_refs=True
        )
        delta = {
            "refs": [dict(file="memo", start=2, end=2, anchor="Beta", pivots=[1])],
            "checks": [dict(pivot=1, expr=["count", "Alpha"])],
            "unresolved": [],
        }

        def extend():
            return runner.chain.extend(
                self.root, {"memo"}, refs, packet, dict(audit), delta
            )

        with self.assertRaisesRegex(ValueError, "未决"):
            extend()
        delta["unresolved"] = [2]
        self.assertEqual(json.loads(extend())["unresolved"], [2])
        delta["refs"][0]["end"] = 3
        with self.assertRaisesRegex(ValueError, "14000"):
            extend()

    def test_chain_generic(self):
        (self.root / "records").write_text(
            "base=12 units\nactual=0x10 units\ncount=3\n"
        )
        refs = [dict(file="records", start=1, end=1, anchor="base")]
        plan = {
            "pivots": [dict(question="口径一致吗", if_false="不可比较", refs=[1])],
            "checks": [],
        }
        packet, audit = runner.review.compile_packet(
            self.root, refs, plan, "intro", all_refs=True
        )
        delta = {
            "refs": [dict(file="records", start=2, end=3, anchor="actual", pivots=[1])],
            "checks": [
                dict(
                    pivot=1,
                    expr=["mul", ["sub", [2, 2, "0x10"], [1, 1, "12"]], [2, 3, "3"]],
                )
            ],
            "unresolved": [],
        }

        def extend():
            return runner.chain.extend(
                self.root, {"records"}, refs, packet, dict(audit), delta
            )

        self.assertEqual(json.loads(extend())["calculations"][0]["result"], 12)
        for key, v in [("file", "../x"), ("anchor", "missing"), ("pivots", [9])]:
            saved = delta["refs"][0][key]
            delta["refs"][0][key] = v
            with self.assertRaises(ValueError):
                extend()
            delta["refs"][0][key] = saved
        for expr in [
            ["eval", "x"],
            ["add", [2, 2, "10"], [2, 3, "3"]],
            ["count", "absent"],
            ["div", [1, 1, "12"], ["sub", [1, 1, "12"], [1, 1, "12"]]],
        ]:
            delta["checks"][0]["expr"] = expr
            rejected = json.loads(extend())["calculations"][-1]
            self.assertEqual(rejected["status"], "skipped")
            self.assertNotIn("result", rejected)
            self.assertNotIn("expr", rejected)
        delta["checks"] = []
        with self.assertRaises(ValueError):
            extend()

    def test_d2_only(self):
        src = self.legacy()
        refs = json.loads((src / "ds-refs.json").read_text())
        refs[-1] = dict(file="fw/compare.c", start=2, end=5, anchor="match")
        runner.write(src / "ds-refs.json", refs)
        self.replay("--run", "--from-ds", src, "--order", "D", "--supplement-review")
        first = next(self.root.rglob("comparison.json")).parent
        before = {f: f.read_bytes() for f in first.iterdir() if f.is_file()}
        for name in ("powershell.exe", "wslpath", "calls"):
            (self.root / name).unlink()
        self.replay("--validate-only", first, "--order", "D2")
        self.assertFalse((self.root / "calls").exists())
        self.replay("--run", "--from-ds", first, "--order", "D2")
        self.assertEqual(
            before, {f: f.read_bytes() for f in first.iterdir() if f.is_file()}
        )
        self.assertEqual((self.root / "supplements").read_text(), "1")
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)
        out = next(self.root.rglob("D2.prompt.txt")).parent
        self.assertFalse((out / "D.answer.txt").exists())
        self.assertEqual(
            (first / "ds-review.json").read_bytes(),
            (out / "ds-review.json").read_bytes(),
        )

        def parse(path):
            text = path.read_text()
            raw = next(
                line for line in text.splitlines() if line.startswith('{"pivots":')
            )
            data = json.loads(raw)
            sources = data.pop("sources")
            return text.replace(raw, ""), data, sources

        a, b, old = parse(first / "D.prompt.txt")
        c, d, new = parse(out / "D2.prompt.txt")
        self.assertEqual((a, b), (c, d))
        self.assertEqual(len(old), 1)
        self.assertEqual(len(new), 24)
        self.assertEqual(old["E1"], new["E1"])
        self.assertIn("fw/compare.c", new["E24"])
        audit = json.loads((out / "review.json").read_text())
        self.assertEqual(audit["baseline_selected"], [1])
        self.assertEqual(audit["selected"], list(range(1, 25)))
        self.assertEqual(
            list(json.loads((out / "usage.json").read_text())),
            ["DS", "DS_review", "D2"],
        )
        comparison = json.loads((out / "comparison.json").read_text())
        self.assertEqual(comparison["incremental_tokens"], 110)
        self.assertEqual(comparison["codex_total"], 110)
        self.assertIsNone(comparison["experiment_total"])
        self.assertEqual(comparison["codex_delta_pct"], {})
        audit_file = first / "review.json"
        original = json.loads(audit_file.read_text())
        original["prompt_sha256"] = "0" * 64
        runner.write(audit_file, original)
        self.replay("--run", "--from-ds", first, "--order", "D2", ok=False)
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)

    def test_d2_rejects_wrong_sources(self):
        src = self.legacy()
        for args in [[], ["--from-ds", src], ["--from-ds", src, "--supplement-review"]]:
            self.replay("--run", "--order", "D2", *args, ok=False)
        self.assertFalse((self.root / "calls").exists())
        self.assertFalse((self.root / "supplements").exists())

    def test_d2_fixed_questions(self):
        (self.root / "sample").write_text("alpha 15\nbeta 10\n" + "x" * 8100)
        refs = [dict(file="sample", start=n, end=n) for n in (1, 2, 3)]
        plan = {
            "pivots": [
                dict(question=f"Q{i}", if_false="exclude", refs=[1]) for i in range(3)
            ],
            "checks": [dict(op="sub", args=[[1, 1, "15"], [1, 1, "15"]])],
        }
        original = json.loads(
            runner.review.compile_packet(self.root, refs, plan, "issue")[0]
        )
        full = json.loads(
            runner.review.compile_packet(
                self.root, refs[:2], plan, "issue", all_refs=True
            )[0]
        )
        self.assertEqual(original["pivots"], full["pivots"])
        self.assertEqual(original["calculations"], full["calculations"])
        self.assertEqual(len(full["sources"]), 2)
        raw, _ = runner.review.compile_packet(self.root, refs, plan, "issue", all_refs=True)
        overhead = len(raw) - 8100
        for n in (8000, 8001, 24000, 24001):
            body = "文" * (n - overhead)
            (self.root / "sample").write_text("alpha 15\nbeta 10\n" + body)
            if n == 24001:
                with self.assertRaisesRegex(ValueError, "24001/24000"):
                    runner.review.compile_packet(self.root, refs, plan, "issue", all_refs=True)
                continue
            raw, info = runner.review.compile_packet(self.root, refs, plan, "issue", all_refs=True)
            self.assertEqual(len(raw), n)
            self.assertIn(body, raw)
            self.assertEqual(bool(info["warnings"]), n > 8000)
            self.assertEqual(info["packet_budget"]["hard_limit"], 24000)
        plan["pivots"][0]["refs"].append(3)
        with self.assertRaisesRegex(ValueError, "8000"):
            runner.review.compile_packet(self.root, refs, plan, "issue")

    def test_windows_path_fallback(self):
        from unittest.mock import patch

        win = runner.windows
        fake = self.root / "powershell.exe"
        with (
            patch.object(win, "SYSTEM_PS", fake),
            patch.dict(os.environ, PATH="", HOME=str(self.root)),
        ):
            self.assertEqual(win.powershell(), str(fake))
            self.assertIn("dsh-test", win.ps("ConvertTo-Json").stdout)
            with self.assertRaisesRegex(ValueError, "找不到 wslpath"):
                win.probe()
            with patch.object(
                win.subprocess, "run", side_effect=OSError(8, "Exec format error")
            ):
                with self.assertRaisesRegex(ValueError, "互操作"):
                    win.ps("")
            fake.unlink()
            with self.assertRaisesRegex(ValueError, "找不到 powershell.exe"):
                win.powershell()

    def test_revalidate_legacy_supplement(self):
        src = self.legacy()
        self.replay("--run", "--from-ds", src, "--order", "D", "--supplement-review")
        out = next(self.root.rglob("comparison.json")).parent
        # Model the old 150-character guard stopping after the Windows copy.
        import hashlib

        usage = json.loads((out / "usage.json").read_text())
        del usage["D"]
        usage["DS_review"]["status"] = "invalid-evidence"
        runner.write(out / "usage.json", usage)
        meta = json.loads((out / "run.json").read_text())
        plan = json.loads((out / "ds-review.json").read_text())
        for value, expected in [
            (None, "必须是字符串"),
            ("  ", "去除首尾空白后为空"),
            ("长" * 8100, "8000"),
            ("长" * 151, "151 字符"),
        ]:
            plan["pivots"][0]["if_false"] = value
            runner.write(out / "ds-review.json", plan)
            meta["input_sha256"]["ds-review.json"] = hashlib.sha256(
                (out / "ds-review.json").read_bytes()
            ).hexdigest()
            runner.write(out / "run.json", meta)
            r = self.replay(
                "--validate-only", out, "--order", "D", ok=expected == "151 字符"
            )
            self.assertIn(expected, r.stdout + r.stderr)
        (self.root / "calls").unlink()
        (self.root / "powershell.exe").unlink()
        self.replay("--run", "--from-ds", out, "--order", "D")
        self.assertEqual((self.root / "supplements").read_text(), "1")
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)
        self.assertEqual(
            json.loads((out / "usage.json").read_text())["DS_review"]["status"],
            "invalid-evidence",
        )
        (out / "ds-review.json").write_text("{}")
        r = self.replay("--validate-only", out, "--order", "D", ok=False)
        self.assertIn("已改变", r.stderr)

    def test_supplement(self):
        src = self.legacy()
        (src / "A.answer.txt").write_text("forbidden")
        before = {p: p.read_bytes() for p in src.iterdir() if p.is_file()}
        self.replay("--run", "--from-ds", src, "--order", "D", "--supplement-review")
        self.assertEqual(
            before, {p: p.read_bytes() for p in src.iterdir() if p.is_file()}
        )
        out = next(self.root.rglob("comparison.json")).parent
        self.assertEqual(
            json.loads((out / "review.json").read_text())["protocol"], "pivots-v1"
        )
        stats = json.loads((out / "usage.json").read_text())
        self.assertEqual(list(stats), ["DS", "DS_review", "D"])
        self.assertEqual(stats["DS_review"]["total"], 45)
        metrics = json.loads((out / "comparison.json").read_text())
        self.assertEqual(metrics["incremental_tokens"], 155)
        self.assertIsNone(metrics["experiment_total"])
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)
        self.assertEqual((self.root / "supplements").read_text(), "1")
        self.replay(
            "--run", "--from-ds", out, "--order", "D", "--supplement-review", ok=False
        )
        self.replay("--validate-only", out, "--order", "D")
        self.assertEqual((self.root / "supplements").read_text(), "1")

    def test_block_bad_supplement(self):
        from unittest.mock import patch

        src = self.legacy()
        for fault in ["modify", "bad_plan", "missing", "error"]:
            with patch.dict(os.environ, FAULT=fault):
                self.replay(
                    "--run",
                    "--from-ds",
                    src,
                    "--order",
                    "D",
                    "--supplement-review",
                    ok=False,
                )
        self.assertFalse((self.root / "calls").exists())
        for usage in (self.root / ".local").rglob("usage.json"):
            stats = json.loads(usage.read_text())
            self.assertEqual(stats["DS"]["status"], "ok")
            self.assertIn(stats["DS_review"]["status"], ["invalid-evidence", "failed"])

    def test_supplement_requires_explicit_d(self):
        src = self.legacy()
        self.replay("--run", "--from-ds", src, "--supplement-review", ok=False)
        self.replay(
            "--run", "--from-ds", src, "--order", "CAB", "--supplement-review", ok=False
        )
        (src / "ds-refs.json").write_text("[]")
        self.replay(
            "--run", "--from-ds", src, "--order", "D", "--supplement-review", ok=False
        )
        self.assertFalse((self.root / "supplements").exists())
        self.assertFalse((self.root / "calls").exists())

    def test_d_legacy(self):
        from unittest.mock import patch

        src = self.legacy()
        self.replay("--validate-only", src, "--order", "D")
        self.assertFalse((self.root / "calls").exists())
        with patch.dict(os.environ, EXPECTED_MODEL="gpt-6-astra"):
            self.replay("--run", "--from-ds", src, "--order", "D")
        out = next(self.root.rglob("comparison.json")).parent
        self.assertEqual(
            json.loads((out / "review.json").read_text())["protocol"], "legacy-fixed-v1"
        )
        self.assertEqual(
            list(json.loads((out / "usage.json").read_text())), ["DS", "D"]
        )
        self.assertEqual(
            json.loads((out / "comparison.json").read_text())["codex_total"], 110
        )
        self.assertFalse((out / "A.prompt.txt").exists())
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)

    def test_four(self):
        self.launch(order="DBCA")
        out = next(self.root.rglob("comparison.json")).parent
        self.assertEqual(
            json.loads((out / "review.json").read_text())["protocol"], "pivots-v1"
        )
        metrics = json.loads((out / "comparison.json").read_text())
        self.assertEqual(metrics["experiment_total"], 530)
        self.assertEqual(metrics["codex_delta_pct"]["D_vs_B"], 0)
        self.assertNotIn("测试前提", (out / "B.prompt.txt").read_text())
        self.assertIn("测试前提", (out / "D.prompt.txt").read_text())
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 4)

    def test_bad_d_before_any_client(self):
        src = self.legacy()
        runner.write(src / "ds-review.json", {"pivots": [], "checks": []})
        self.replay("--run", "--from-ds", src, "--order", "ABCD", ok=False)
        self.assertFalse((self.root / "calls").exists())
        self.replay("--run", "--order", "D", ok=False)

    def test_duration_in_full_packet(self):
        refs = [dict(file="sample", start=i, end=i) for i in (1, 2)]
        plan = dict(pivots=[dict(question="Q", if_false="x", refs=[1])],
                    checks=[dict(op="sub", args=[[2, 2, "115"], [1, 1, "84"]])])

        def build(all_refs):
            return runner.review.compile_packet(
                self.root, refs, plan, "issue", all_refs=all_refs
            )[1]

        for duration in ("115ms", "115ns", "115us", "115µs", "115μs", "115s"):
            (self.root / "sample").write_text("84\n" + duration)
            self.assertIn("E2", build(False)["checks"][0]["reason"])
            self.assertEqual(build(True)["checks"][0]["result"], 31)
        for bad in ("115ms2", "115ms_x", "a115ms", "1115ms", "115.0ms", "-115ms", "115id"):
            (self.root / "sample").write_text("84\n" + bad)
            self.assertIn("原文数字不匹配", build(True)["checks"][0]["reason"])

    def test_domain_independent(self):
        review = runner.review
        (self.root / "data").write_text("plan 45 units\nactual 17 units\nprivate\n")
        refs = [{"file": "data", "start": n, "end": n} for n in [1, 2, 3]]
        plan = {
            "pivots": [
                {
                    "question": "两份报表口径一致吗？",
                    "if_false": "不能比较",
                    "refs": [1, 2],
                }
            ],
            "checks": [{"op": "sub", "args": [[1, 1, "45"], [2, 2, "17"]]}],
        }
        packet, audit = review.compile_packet(self.root, refs, plan, "issue")
        self.assertEqual(audit["checks"][0]["result"], 28)
        self.assertNotIn("private", packet)
        for arg in [[1, 1, "5"], [1, 1, "46"], [3, 3, "0"], [1, 2, "17"]]:
            plan["checks"][0]["args"][0] = arg
            packet, info = review.compile_packet(self.root, refs, plan, "issue")
            self.assertEqual(info["checks"][0]["status"], "skipped")
            self.assertNotIn("result", info["checks"][0])
            self.assertNotIn("private", packet)
        (self.root / "data").write_text("x" * 8001 + "\n")
        with self.assertRaises(ValueError):
            review.compile_packet(self.root, refs[:1], None, "issue")

    def test_verdicts(self):
        audit = {"selected": [1], "pivot_count": 1}
        data = {
            "answer": "a",
            "followups": [],
            "verdicts": [{"status": "unknown", "refs": []}],
        }
        self.assertFalse(runner.review.valid_answer(json.dumps(data), audit))
        data["followups"] = [{"task": "a", "reason": "b", "stop": "c"}]
        self.assertTrue(runner.review.valid_answer(json.dumps(data), audit))
        data["verdicts"][0]["refs"] = [2]
        self.assertFalse(runner.review.valid_answer(json.dumps(data), audit))

    def test_metrics(self):
        def item(tool, text):
            return {
                "type": "item.completed",
                "item": {
                    "type": "mcp_tool_call",
                    "tool": tool,
                    "result": {"content": [{"text": text}]},
                },
            }

        stats = runner.review.retrieval(
            [item("read", "f\n1 a\n2 b"), item("grep", "1 matches\nf:2 b")],
            [{"file": "f", "start": 2, "end": 2}],
        )
        self.assertEqual(
            (stats["unique_lines"], stats["repeated_lines"], stats["ds_ref_hits"]),
            (2, 1, 2),
        )
        self.assertIsNone(
            runner.review.retrieval([item("grep", "unknown")], [])["repeated_lines"]
        )
        self.assertFalse(runner.review.valid_answer('{"answer":"ok","followups":[{}]}'))

    def legacy(self):
        src = self.root / "prior"
        runner.fixture(src)
        runner.write(
            src / "run.json",
            dict(check=False, order="CAB", archive_sha256=runner.DIGEST, dsh="rc.4"),
        )
        runner.write(
            src / "usage.json",
            {
                "DS": dict(
                    status="invalid-evidence",
                    tools=55,
                    failed_tools=0,
                    started=2,
                    steps=[{"total": 17}, {}],
                )
            },
        )
        (src / "ds-report.md").write_text("DO_NOT_LEAK_123".ljust(6574, "字") + "\n")
        runner.write(
            src / "ds-refs.json",
            [dict(file="ISSUE.md", start=1, end=1, anchor="Nova")] * 24,
        )
        return src

    def replay(self, *args, ok=True):
        env = dict(
            os.environ,
            HOME=str(self.root),
            PATH=str(self.root),
            EXPECTED_ORDER="D"
            if "D" in args
            or "D2" in args
            or "D3" in args
            or "E" in args
            or "E2" in args
            or "E3" in args
            or "E4" in args
            else "CAB",
        )
        result = subprocess.run(
            [sys.executable, str(HERE), *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr + result.stdout)
        return result

    def test_model_override(self):
        from unittest.mock import patch

        src = self.legacy()
        with patch.dict(os.environ, EXPECTED_MODEL="gpt-5.6-sol"):
            self.replay("--from-ds", src, "--model", "gpt-5.6-sol", "--run")
        out = next(self.root.rglob("comparison.json")).parent
        self.assertEqual(
            json.loads((out / "run.json").read_text())["model"], "gpt-5.6-sol"
        )
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 3)

    def test_diagnose(self):
        log = self.root / "rollout.jsonl"
        runner.write(
            log,
            {
                "type": "event_msg",
                "payload": {"type": "error", "message": "model_not_found private"},
            },
        )
        log.write_text(json.dumps(json.loads(log.read_text())))
        result = self.replay("--diagnose", log)
        self.assertIn("model_unavailable", result.stdout)
        self.assertNotIn("private", result.stdout)
        self.assertEqual(
            runner.diagnosis('{"type":"message","text":"model_not_found"}'), "unknown"
        )
        self.assertEqual(runner.diagnosis("", "429 rate limit"), "quota_or_rate_limit")
        self.assertEqual(runner.diagnosis("", "MCP startup failed"), "mcp_startup")

    def test_model_failure(self):
        self.launch(fault="model")
        log = next(self.root.rglob("usage.json")).read_text()
        self.assertNotIn("secret-example", log)
        usage = json.loads(log)
        self.assertEqual(usage["A"]["failure_category"], "model_unavailable")
        self.assertNotIn("B", usage)

    def test_legacy_resume(self):
        src = self.legacy()

        def snapshot():
            return {f: f.stat().st_mtime_ns for f in src.rglob("*")}

        before = snapshot()
        for name in ("powershell.exe", "wslpath", "codex"):
            (self.root / name).rename(self.root / (name + ".disabled"))
        self.assertIn("6574", self.replay("--validate-only", src).stdout)
        self.assertFalse((self.root / ".local").exists())
        (self.root / "codex.disabled").rename(self.root / "codex")
        self.replay("--from-ds", src, ok=False)
        self.replay("--run", "--from-ds", src)
        self.assertEqual(before, snapshot())
        out = next(self.root.rglob("comparison.json")).parent
        data = json.loads((out / "usage.json").read_text())
        self.assertEqual(list(data), ["DS", "C", "A", "B"])
        self.assertEqual(data["DS"]["tools"], 55)
        self.assertEqual(data["DS"]["audit"]["fields"]["total"]["observed"], 17)
        self.assertIsNone(data["DS"]["total"])
        self.assertIsNone(
            json.loads((out / "comparison.json").read_text())["experiment_total"]
        )
        self.assertIn(
            (src / "ds-report.md").read_text().strip(),
            (out / "A.prompt.txt").read_text(),
        )
        self.assertEqual(
            json.loads((out / "run.json").read_text())["source_status"],
            "invalid-evidence",
        )
        self.assertTrue(json.loads((out / "validation.json").read_text())["warnings"])

    def test_limits(self):
        src = self.legacy()
        for n in (6000, 6001, 8000, 8001, 0):
            with self.subTest(n=n):
                (src / "ds-report.md").write_text("中" * n + "\n")
                r = self.replay("--validate-only", src, ok=0 < n <= 8000)
                self.assertEqual("警告" in r.stdout, 6000 < n <= 8000)

    def test_collect_errors(self):
        src = self.legacy()
        (src / "ds-report.md").write_text("x" * 8001)
        ref = dict(file="ISSUE.md", start=1, end=1, anchor="Nova")
        runner.write(
            src / "ds-refs.json",
            [
                {},
                dict(ref, file="../job.txt"),
                dict(ref, end=51),
                dict(ref, anchor="NO_MATCH"),
            ],
        )
        r = self.replay("--run", "--from-ds", src, ok=False)
        for key in ["8001", "#1", "#2", "#3", "#4"]:
            self.assertIn(key, r.stderr)
        self.assertFalse((self.root / "calls").exists())

    def test_ref_limits(self):
        src = self.legacy()
        log = "logs/control.log"
        anchor = (src / "testbed" / log).read_text().splitlines()[0][:12]
        ref = {"file": log, "start": 1, "end": 50, "anchor": anchor}
        for refs, reason in [
            ({"bad": 1}, "JSON 数组"),
            ([ref] * 25, "引用数量"),
            ([ref] * 24, "超过 16000"),
        ]:
            runner.write(src / "ds-refs.json", refs)
            r = self.replay("--validate-only", src, ok=False)
            self.assertIn(reason, r.stderr)
        self.assertFalse((self.root / "calls").exists())

    def test_integrity(self):
        src = self.legacy()
        (src / "testbed/ISSUE.md").write_text("changed")
        self.assertIn(
            "testbed", self.replay("--run", "--from-ds", src, ok=False).stderr
        )
        self.assertFalse((self.root / "calls").exists())

    def test_incomplete_usage(self):
        s = runner.telemetry([{"total": 0, "reasoning": 0}, {}], 3)
        self.assertIsNone(s["totals"]["total"])
        self.assertEqual(s["audit"]["fields"]["reasoning"]["observed"], 0)
        self.assertIsNone(s["audit"]["fields"]["cached"]["observed"])
        self.assertEqual(s["audit"]["empty_steps"], [2])
        self.assertEqual(s["audit"]["unmatched_starts"], 1)
        self.assertEqual(
            s["audit"]["reasons"], ["missing_end_events", "missing_total_samples"]
        )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="含 空格 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("powershell.exe", "wslpath", "codex"):
            p = self.root / name
            p.write_text("#!" + sys.executable + "\n" + FAKE)
            p.chmod(0o700)

    def launch(self, flag="--run", fault="", order="ABC"):
        env = dict(
            os.environ,
            HOME=str(self.root),
            PATH=str(self.root) + os.pathsep + os.environ["PATH"],
            FAULT=fault,
            EXPECTED_ORDER=order,
        )
        p = subprocess.run(
            [sys.executable, str(HERE), flag, "--order", order],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(p.returncode == 0, not fault, p.stderr + p.stdout)

    def test_workflow(self):
        self.launch("--check")
        self.assertFalse((self.root / "calls").exists())
        self.launch(order="CBA")
        self.assertEqual(len(set((self.root / "calls").read_text().splitlines())), 3)
        out = next(self.root.rglob("usage.json"))
        d = json.loads(out.read_text())
        self.assertEqual(d["DS"]["total"], 90)
        self.assertIsNone(d["DS"]["reasoning"])
        self.assertEqual(d["A"]["total"], 110)
        self.assertEqual(d["B"]["reasoning"], 3)
        self.assertNotIn("never-save-this", out.read_text())
        self.assertIn("独立判断", (out.parent / "B.prompt.txt").read_text())

        self.assertEqual(list(d), ["DS", "C", "B", "A"])
        self.assertEqual(d["C"]["uncached_input"], 60)
        self.assertEqual(
            (out.parent / "C.prompt.txt").read_text(),
            (out.parent / "testbed/ISSUE.md").read_text()
            + "\n"
            + runner.QUESTION
            + "\n\n"
            + runner.FORMAT,
        )
        metrics = json.loads((out.parent / "comparison.json").read_text())
        self.assertEqual(metrics["experiment_total"], 420)
        self.assertEqual(
            metrics["standalone_workflow_tokens"], dict(A=200, B=200, C=110)
        )

    def test_relative(self):
        data = {
            k: dict(total=v) for k, v in zip(["DS", "A", "B", "C"], [None, 80, 60, 100])
        }
        metrics = runner.comparison(data)
        self.assertEqual(
            metrics["codex_delta_pct"], dict(A_vs_C=-20, B_vs_C=-40, B_vs_A=-25)
        )
        self.assertIsNone(metrics["experiment_total"])
        data["C"]["total"] = 0
        self.assertIsNone(runner.comparison(data)["codex_delta_pct"]["A_vs_C"])

    def test_bad_ref(self):
        self.launch(fault="refs")
        self.assertFalse((self.root / "calls").exists())

    def test_failure_accounted(self):
        self.launch(fault="codex")
        d = json.loads(next(self.root.rglob("usage.json")).read_text())
        self.assertEqual(d["A"]["status"], "failed")
        self.assertEqual(d["A"]["total"], 110)
        self.assertNotIn("B", d)

    def test_missing_usage(self):
        u, _ = runner.summarize(
            "\n".join(
                json.dumps(dict(type="status", phase="step_end", usage=step))
                for step in [
                    dict(inputTokens=10, reasoningTokens=0),
                    dict(inputTokens=4),
                ]
            ),
            True,
        )
        self.assertEqual(u["input"], 14)
        self.assertIsNone(u["reasoning"])
        self.assertIsNone(u["total"])

    def test_real_search(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        manifest = runner.fixture(self.root)
        self.assertEqual(len(manifest), 243)

        async def probe():
            server = StdioServerParameters(
                command=sys.executable,
                args=[str(HERE / "search.py"), str(self.root / "testbed")],
            )
            async with (
                stdio_client(server) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                r = await client.call_tool(
                    "grep", dict(terms=["GPU_STALL"], prefix="logs/")
                )
                self.assertIn("32858", r.content[0].text)
                r = await client.call_tool("read", dict(paths=["../job.txt"]))
                self.assertIn("Missing", r.content[0].text)

        asyncio.run(probe())


if __name__ == "__main__":
    unittest.main()
