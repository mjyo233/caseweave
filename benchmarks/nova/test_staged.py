"""Offline failure injection for live DSH telemetry and resumable Nova investigation."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import checkpoint
import staged
import windows
from lab import load, nova


class Stages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(setattr,nova,"CASE",nova.CASE)
        self.root = Path(tmp.name).resolve()
        self.calls = []
        self.fail = "trace"
        self.invalid = True
        self.out = self.root/"one"
        self.out.mkdir()
        self.model = "gpt-6-astra"
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(windows,"probe",return_value=(self.root,"test")))
        stack.enter_context(patch.object(windows,"run",self.fake))
        stack.enter_context(patch.object(nova,"codex",side_effect=AssertionError))

    def fake(self, home, check):
        folder = home/"testbed"
        packet = load(folder,"handoff.json")
        index = len(packet["notes"])
        phase = [*staged.PHASES,"synthesis"][index]
        self.calls.append(phase)
        if phase == "synthesis":
            self.assertFalse((folder/"vendor").exists())
            self.assertEqual(len(load(folder,"ds-refs.json")),3)
            (folder/"ds-report.md").write_text("report")
            nova.write(folder/"ds-review.json",dict(pivots=[dict(question="why",if_false="other",refs=[1])],checks=[]))
        else:
            if phase == "trace" and self.calls.count("trace")==2:
                self.assertNotIn("unverified_draft",packet)
                self.assertEqual(packet["unverified_attempted_paths"],["ISSUE.md"])
            nova.write(folder/"milestone.json",dict(note="test",refs=[
                dict(file="ISSUE.md",start=1,end=1,anchor="现场工单")]))
        if self.invalid and phase == self.fail:
            (folder/"milestone.json").write_text('{"note":')
        return subprocess.CompletedProcess([],int(phase==self.fail),
            '{"type":"tool_call","args":{"path":"ISSUE.md"}}\n'
            '{"type":"status","phase":"step_end","usage":{"totalTokens":42}}\n',"")

    def test_valid_nonzero(self):
        self.invalid = False
        staged.investigate(self.out,"R17",self.model)
        progress=load(self.out,"progress.json")
        self.assertTrue(progress["ready"])
        self.assertEqual(progress["history"][1]["exit"],1)
        self.assertEqual(progress["history"][1]["delivery"],"accepted")
        self.assertEqual(self.calls, [*staged.PHASES,"synthesis"])
        self.assertEqual(load(self.out/"checkpoints/trace","index.json")["state"],"failed")

    def test_valid_synthesis_nonzero(self):
        self.fail = "synthesis"
        self.invalid = False
        staged.investigate(self.out,"R17",self.model)
        self.assertTrue(load(self.out,"progress.json")["ready"])
        self.assertEqual(load(self.out,"run.json")["stage_exits"][-1]["exit"],1)

    def test_modified_input_blocks_admission(self):
        self.invalid = False
        def mutate(home, check):
            result = self.fake(home, check)
            (home/"testbed"/"ISSUE.md").write_text("changed")
            return result
        with patch.object(windows,"run",mutate), self.assertRaisesRegex(ValueError,"输入变化"):
            staged.investigate(self.out,"R17",self.model)
        self.assertEqual(load(self.out,"progress.json")["done"],{})

    def test_legacy_draft(self):
        self.invalid = False
        staged.investigate(self.out,"R17",self.model)
        progress=load(self.out,"progress.json")
        progress["ready"]=False
        progress["history"]=progress["history"][:2]
        del progress["done"]["challenge"]
        progress["draft"]={"phase":"trace","sha":progress["done"].pop("trace")}
        (self.out/"trace.json").rename(self.out/"trace-draft.json")
        nova.write(self.out/"progress.json",progress)
        self.calls.clear()
        new=self.make("legacy")
        staged.investigate(new,"R17",self.model,self.out,accept_draft=True)
        self.assertEqual(self.calls,["challenge","synthesis"])
        self.assertEqual(load(new,"progress.json")["accepted_draft"],"trace")
        (self.out/"trace-draft.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"草稿摘要"):
            staged.investigate(self.make("bad"),"R17",self.model,self.out,accept_draft=True)

    def test_resume(self):
        with self.assertRaisesRegex(ValueError,"trace"):
            staged.investigate(self.out,"R17",self.model)
        self.assertEqual(list(load(self.out,"progress.json")["done"]),["observe"])
        self.fail = None
        new = self.root/"two"
        new.mkdir()
        staged.investigate(new,"R17",self.model,self.out)
        self.assertEqual(self.calls,["observe","trace","trace","challenge","synthesis"])
        self.assertEqual(load(new,"usage.json")["DS"]["total"],210)
        self.assertTrue(load(new,"progress.json")["ready"])
        verify = self.root/"verify"
        verify.mkdir()
        nova.restore(new,verify,self.model,"D2")
        self.assertEqual(load(verify,"review.json")["selected"],[1,2,3])
        with self.assertRaises(ValueError):
            staged.investigate(self.make("done"),"R17",self.model,new)

    def make(self,name):
        p = self.root/name
        p.mkdir()
        return p

    def test_tamper(self):
        with self.assertRaises(ValueError):
            staged.investigate(self.out,"R17",self.model)
        with self.assertRaises(ValueError):
            staged.investigate(self.make("other"),"R18",self.model,self.out)
        (self.out/"observe.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"变化"):
            staged.investigate(self.make("tamper"),"R17",self.model,self.out)
        self.assertEqual(len(self.calls),2)

    def test_stream(self):
        win = self.make("win")
        (win/"testbed").mkdir()
        def client(home,check):
            code = """
import json,sys,time
def send(**kw): print(json.dumps(kw),flush=True)
send(type="tool_call",id=12,name="read",args={"path":"ISSUE.md","text":"SECRET"})
send(type="tool_result",id=12,status="error",error="ENOENT SECRET")
send(type="status",phase="step_end",usage={"cacheReadTokens":120,"inputTokens":42})
send(type="status",phase="step_end",usage={"totalTokens":170})
send(type="error",error="context_length_exceeded SECRET")
print("SECRET",file=sys.stderr)
sys.exit(1)
"""
            return windows.streaming([sys.executable,"-c",code],5,windows.observer.get(),
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding="utf8")
        with patch.object(windows,"run",client),patch.dict(os.environ,NOVA_CONTEXT_WARN="150"):
            checkpoint.run(self.out,win,"DS",[],known={"ISSUE.md"})
        d=self.out/"checkpoints/DS"
        info=load(d,"index.json")
        self.assertEqual(info["category"],"context_limit")
        self.assertEqual(info["diagnostics"]["recent_failures"][0]["reason"],"missing_file")
        self.assertTrue(info["diagnostics"]["pressure"])
        self.assertEqual((d/"events.jsonl").read_text().count('"pressure"'),1)
        for p in d.iterdir():
            self.assertNotIn("SECRET",p.read_text())

    def test_stream_timeout(self):
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            windows.streaming([sys.executable,"-c",
                "import time; print(123,flush=True); time.sleep(5)"],0.5,
                lambda *args: None,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding="utf8")
        self.assertEqual(caught.exception.stdout.strip(),b"123")

    def test_no_writes(self):
        win=self.make("win")
        (win/"testbed").mkdir()
        with patch.object(windows,"run",return_value=subprocess.CompletedProcess([],1,
                 '{"type":"status","phase":"step_end","usage":{"totalTokens":213372}}',"")):
            checkpoint.run(self.out,win,"DS",checkpoint.PRIMARY)
        index=load(self.out/"checkpoints/DS","index.json")
        self.assertEqual(index["latest"],{})
        self.assertEqual(index["category"],"unknown")
        self.assertTrue(index["diagnostics"]["pressure"])
