import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from caseweave import flow
from caseweave.agents import command
from caseweave.core import Book

MATERIALS = [dict(component="clock", access=dict(source="missing",log="full"),
                  basis="private inventory", refs=[1])]
BOUNDARY = dict(contract="private contract", identity="private time", alignment="unknown",
                last_good=[], first_bad=[2], gap="private gap")
RCA = [dict(component="clock",level="L0",confidence="high",strength="confirmed",
            finding="private symptom",reason="private reason",refs=[1])]
OBS = dict(materials=MATERIALS, observation="private observation", ids=[1], sources=[
    dict(file="trial.csv", start=i,end=i,anchor="time=") for i in (1,2)])
TRACE = dict(boundary=BOUNDARY, derivation="private derivation", assumptions="private assumption", ids=[1,2],
             checks=[dict(op="sub",args=[[1,1,"0x10"],[2,2,"0.5"]])])
CHALLENGE = dict(alternative="private rival",test="private counter",gaps="private gap",ids=[2])
FINAL = dict(rca=RCA,no_claim="only raw timestamps",report="private conclusion",pivots=[
    dict(question="Are the clocks aligned?",if_false="Cannot infer ordering",refs=[1])])


class FlowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()/"trial project"
        self.root.mkdir()
        (self.root/"trial.csv").write_text("time=0x10\ntime=0.5\n")
        self.b = Book(self.root.parent/"db")
        self.b.register("p",self.root)
        self.start = flow.start(self.b,"p","A","Timing?")

    def submit(self, rev, data):
        return flow.advance(self.b,"p","A",rev,data)

    def prepare(self):
        for i, data in enumerate([OBS,TRACE,CHALLENGE]):
            r = self.submit(i,data)
            self.assertTrue(r["accepted"],r)

    def test_freeze_blind_and_approval(self):
        self.prepare()
        (self.root/"trial.csv").write_text("changed")
        result = self.submit(3,FINAL)
        ticket = result["ticket"]
        r = self.b.detail(ticket)
        self.assertEqual(r["status"],"pending")
        self.assertEqual(self.b.overview()["budget"]["held"],0)
        self.assertNotIn("private",r["prompt"])
        self.assertIn("time=0.5",r["prompt"])
        self.assertIn('"result": "15.5"',r["prompt"])
        self.assertIn("private conclusion",self.b.detail(result["investigation"])["reply"])
        for scope, amount in [("workspace",1),("brief",self.b.limit+1)]:
            with self.assertRaises(ValueError):
                self.b.decide(ticket,"codex",amount,scope=scope)
        self.b.decide(ticket,"codex",100)
        self.assertIn("features.shell_tool=false", command(self.b.detail(ticket),"tmp"))
        with self.assertRaises(ValueError):
            self.b.decide(ticket,"claude",100)
        self.b.finish(ticket,json.dumps(dict(answer="unknown",verdicts=[dict(id=1,status="unknown",refs=[],reason="no offsets")],
                    followups=[dict(task="clock",reason="order",stop="offset")])))
        self.assertEqual(self.b.followups("p",ticket)[0]["task"],"clock")

    def test_invalid_review_preserved(self):
        self.prepare()
        ticket=self.submit(3,FINAL)["ticket"]
        self.b.decide(ticket,"claude",10)
        raw=json.dumps(dict(answer="yes",verdicts=[dict(id=1,status="support",refs=[3],reason="unsupported")],followups=[]))
        self.b.finish(ticket,raw)
        r=self.b.detail(ticket)
        self.assertEqual(r["reply"],raw)
        self.assertNotIn("answer",r["packet"])

    def test_resume_and_overflow(self):
        self.assertFalse(self.submit(0,FINAL)["accepted"])
        self.assertFalse(self.submit(0,dict(OBS,ids=[3]))["accepted"])
        raw="长"*35000
        bad=self.submit(0,dict(OBS,observation=raw,sources=[dict(OBS["sources"][0],anchor="nope")]))
        self.assertFalse(bad["accepted"])
        b = Book(self.b.home)
        self.assertEqual(flow.start(b,"p","A","")["revision"],0)
        offset, chunks = 0, []
        while offset is not None:
            p=flow.recover(b,"p","A",bad["draft"],offset)
            chunks.append(p["raw"])
            offset=p["next_offset"]
        self.assertEqual(json.loads("".join(chunks))["data"]["observation"], raw)
        self.prepare()
        self.assertFalse(self.submit(3,dict(FINAL,pivots=[dict(FINAL["pivots"][0],refs=[9])]))["accepted"])
        self.assertTrue(self.submit(3,dict(FINAL,report=raw))["accepted"])

    def test_repair_without_resending_report(self):
        self.prepare()
        bad=self.submit(3,dict(FINAL,report="private"*5000,pivots=[]))
        self.assertFalse(bad["accepted"])
        ok=self.submit(3,dict(reuse_draft=bad["draft"],pivots=FINAL["pivots"]))
        self.assertTrue(ok["synthesis"]["truncated"])
        self.assertEqual(self.b.detail(ok["investigation"])["reply"],"private"*5000)
        self.assertNotIn("private",self.b.detail(ok["ticket"])["prompt"])

    def test_failed_math_cannot_pass(self):
        self.submit(0,OBS)
        for checks in [[],[{"op":"eval","args":[]}],[dict(op="sub",args=[[1,1,"10"],[2,2,"0.5"]])]]:
            self.assertFalse(self.submit(1,dict(TRACE,checks=checks))["accepted"])
        self.assertEqual(self.submit(1,TRACE)["phase"],"challenge")

    def test_project_and_issue_boundary(self):
        draft=self.submit(0,OBS)["draft"]
        other=self.root.parent/"other"
        other.mkdir()
        self.b.register("q",other)
        for project, issue in [("q","A"),("p","B")]:
            flow.start(self.b,project,issue,"Timing?")
            with self.assertRaises(ValueError):
                flow.recover(self.b,project,issue,draft,0)
        with self.assertRaises(ValueError):
            flow.start(self.b,"p","A","different")
        self.assertFalse(self.submit(1,dict(sources=[dict(OBS["sources"][0],file="../other/file")]))["accepted"])

    def test_stop_and_local(self):
        self.assertEqual(self.submit(0,dict(stop="no data"))["phase"],"done")
        flow.start(self.b,"p","B","Trial")
        for i, data in enumerate([OBS,TRACE,CHALLENGE,dict(FINAL,report="local",local_only=True)]):
            r=flow.advance(self.b,"p","B",i,data)
            self.assertTrue(r["accepted"])
        self.assertEqual(self.b.detail(r["ticket"])["status"],"pending")
        with self.assertRaises(ValueError):
            flow.backfill(self.b,self.start["investigation"])

    def test_default_ticket_even_when_local(self):
        self.prepare()
        self.b.limit=0
        result=self.submit(3,dict(FINAL,local_only=True))
        packet=self.b.detail(result["ticket"])
        self.assertIn("Are the clocks aligned?",packet["prompt"])
        self.assertEqual(packet["status"],"pending")
        self.assertEqual(packet["reserve"],0)
        with self.assertRaises(ValueError):
            self.b.decide(result["ticket"],"codex",1)
        self.b.decide(result["ticket"],"reject",note="need evidence")
        self.assertEqual(flow.backfill(self.b,result["investigation"])["status"],"rejected")
        self.assertEqual(len(self.b.overview()["rows"]),2)

    def legacy(self):
        self.prepare()
        bad=self.submit(3,dict(FINAL,report={"title":"old"},local_only=True))
        self.assertFalse(bad["accepted"])
        key=self.start["investigation"]
        with self.b.tx() as c:
            state=flow.load(self.b,c,"p","A")[2]
            self.b.event(c,key,"DSH","原始提交",json.dumps(dict(revision=3,
                         data=dict(reuse_draft=bad["draft"],report=FINAL["report"]))))
            state["drafts"]["synthesis"]=c.execute("SELECT last_insert_rowid()").fetchone()[0]
            state.pop("protocol_version")
            state.update(phase="done",revision=4)
            state["steps"]["synthesis"]=dict(report=FINAL["report"])
            c.execute("UPDATE packets SET metadata=? WHERE id=?",(json.dumps(state),key))
            c.execute("UPDATE requests SET status='done',reply=? WHERE id=?",(FINAL["report"],key))
        return key

    def test_unversioned_v034_freezes_identical_bytes(self):
        key = self.start["investigation"]
        with self.b.tx() as c:
            state = flow.load(self.b,c,"p","A")[2]
            del state["protocol_version"]
            c.execute("UPDATE packets SET metadata=? WHERE id=?", (json.dumps(state),key))
        for i, original in enumerate([OBS,TRACE,CHALLENGE,FINAL]):
            data = {k:v for k,v in original.items() if k not in ("materials","boundary","rca","no_claim")}
            entry = self.submit(i,data)
            self.assertTrue(entry["accepted"],entry)
        ticket = entry["ticket"]
        # Generated from v0.3.4 (897a3a4) using this unversioned fixture.
        self.assertEqual(hashlib.sha256(self.b.detail(ticket)["prompt"].encode()).hexdigest(),
                         "758c27ad7fb4069d4ad7797fe9a8e4adb89ac89f1ed28a4fa500f3c4040fcd57")
        self.b.decide(ticket,"codex",1)
        self.b.finish(ticket,json.dumps(dict(answer="old",verdicts=[dict(status="support",refs=[1])],followups=[])))
        self.assertEqual(self.b.detail(ticket)["packet"]["answer"],"old")
        self.assertNotIn("needs_revision",flow.start(self.b,"p","A",""))

    def test_backfill_accepted_draft_only(self):
        key=self.legacy()
        self.submit(4,dict(report="other",pivots=[]))
        (self.root/"trial.csv").unlink()
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda _:flow.backfill(self.b,key),range(2)))
        self.assertEqual(sum(x["created"] for x in results),1)
        self.assertEqual(len({x["ticket"] for x in results}),1)
        self.assertEqual(self.b.detail(key)["reply"],FINAL["report"])
        detail=self.b.detail(results[0]["ticket"])
        self.assertIn("Are the clocks aligned?",detail["prompt"])
        self.assertNotIn("private",detail["prompt"])
        self.assertEqual(detail["status"],"pending")

    def test_corrupt_snapshot_rolls_back(self):
        key=self.legacy()
        with self.b.tx() as c:
            state=flow.load(self.b,c,"p","A")[2]
            state["steps"]["trace"]["checks"][0]["result"]=99
            c.execute("UPDATE packets SET metadata=? WHERE id=?",(json.dumps(state),key))
        with self.assertRaises(ValueError):
            flow.backfill(self.b,key)
        self.assertEqual(len(self.b.overview()["rows"]),1)

    def test_split_budgets_and_remap(self):
        (self.root/"long.log").write_text("".join(f"row={i} "+("x"*800)+"\n" for i in range(1,31)))
        refs=[dict(file="long.log",start=i,end=i,anchor="row=") for i in range(1,31)]
        checks=[dict(op="add",args=[[30,30,"30"],[i,i,str(i)]]) for i in range(1,20)]
        self.assertTrue(self.submit(0,dict(OBS,sources=refs))["accepted"])
        self.assertTrue(self.submit(1,dict(TRACE,checks=checks))["accepted"])
        self.submit(2,CHALLENGE)
        pivot=FINAL["pivots"][0]
        bad=self.submit(3,dict(FINAL,pivots=[dict(pivot,refs=list(range(1,26)))]))
        self.assertFalse(bad["accepted"])
        result=self.submit(3,dict(FINAL,pivots=[dict(pivot,refs=[30,19])]))
        packet=self.b.detail(result["ticket"])
        local=self.b.detail(result["investigation"])["packet"]
        sel=packet["packet"]["selection"]
        self.assertEqual(len(local["sources"]),30)
        self.assertEqual(len(local["steps"]["trace"]["checks"]),19)
        self.assertEqual(len(sel["check_ids"]),6)
        self.assertIn(19,sel["check_ids"])
        self.assertLess(len(sel["source_ids"]),24)
        self.assertLessEqual(len(packet["prompt"]),24000)
        body=json.loads(packet["prompt"].split("\n\n")[3])
        idx=body["pivots"][0]["refs"][0]
        self.assertIn("row=30",body["sources"][idx-1])
        self.assertEqual(body["checks"][-1]["args"][0],[idx,30,"30"])
        self.assertEqual(body["checks"][-1]["result"],49)
        self.b.decide(result["ticket"],"codex",1)
        self.b.finish(result["ticket"],json.dumps(dict(answer="ok",followups=[],verdicts=[
            dict(id=1,status="support",reason="last",refs=[idx])])))
        self.assertEqual(flow.start(self.b,"p","A","")["review"]["verdicts"][0]["local_refs"], [30])

    def test_race(self):
        self.prepare()
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(lambda _:self.submit(3,FINAL),range(2)))
        self.assertEqual(sum(x["accepted"] for x in results),1)
        self.assertEqual(len({x["ticket"] for x in results}),1)
        self.assertEqual(len(self.b.overview()["rows"]),2)

    def test_native_linux_config(self):
        env = dict(os.environ)
        env.pop("WSL_DISTRO_NAME", None)
        cfg = json.loads(subprocess.check_output([
            sys.executable, "-m", "caseweave", "--home", str(self.b.home), "config", "p"
        ], env=env))["config"]
        self.assertEqual(cfg["transport"], "stdio")
        self.assertEqual(cfg["command"], sys.executable)
        self.assertEqual(cfg["args"], [
            "-I", "-m", "caseweave", "--home", str(self.b.home), "mcp", "p"
        ])

    def test_windows_bridge(self):
        cfg=json.loads(subprocess.check_output([sys.executable,"-m","caseweave","--home",
            str(self.b.home),"config","p","--windows"],env=dict(os.environ,WSL_DISTRO_NAME="Ubuntu")))["config"]
        self.assertEqual(cfg["command"],r"C:\Windows\System32\wsl.exe")
        self.assertEqual(cfg["args"][:5],["-d","Ubuntu","--cd",str(self.root),"--exec"])
        self.assertEqual(cfg["args"][-3:],[str(self.b.home),"mcp","p"])


class Stdio(unittest.IsolatedAsyncioTestCase):
    async def test_guided(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        with tempfile.TemporaryDirectory() as tmp:
            book=Book(Path(tmp)/"db")
            root=Path(tmp)/"files"
            root.mkdir()
            book.register("proj",root)
            (root/"trial.csv").write_text("time=0x10\ntime=0.5\n")
            params=StdioServerParameters(command=sys.executable,args=[
                "-m","caseweave","--home",str(book.home),"mcp","proj"])
            async with stdio_client(params) as (r,w), ClientSession(r,w) as client:
                self.assertIn("start_investigation",(await client.initialize()).instructions)
                async def call(name,**args):
                    result=await client.call_tool(name,dict(issue="A",**args))
                    self.assertFalse(result.isError,result)
                    return result.structuredContent
                state=await call("start_investigation",question="Timing?")
                bad=await call("advance_investigation",revision=0,data="malformed")
                self.assertFalse(bad["accepted"])
                self.assertIn("malformed",(await call("recover_draft"))["raw"])
                for data in (OBS,TRACE,CHALLENGE,FINAL):
                    state=await call("advance_investigation",revision=state["revision"],data=data)
                    self.assertTrue(state["accepted"],state)
                self.assertEqual(book.detail(state["ticket"])["status"],"pending")
                self.assertIn(str(book.home),state["review_command"])
                self.assertIn("review "+state["ticket"][:12],state["review_command"])
                book.decide(state["ticket"],"codex",1)
                book.finish(state["ticket"],"offline result")
                resumed=await call("start_investigation")
                self.assertEqual(resumed["review"]["reply"],"offline result")
                self.assertNotIn("review_command",resumed)
                self.assertTrue(resumed["needs_revision"])
                edited = await call("advance_investigation",revision=resumed["revision"],data=dict(
                    ticket=state["ticket"],report="revised",rca=RCA,gaps="no offset",next_test="sync",
                    decisions=[dict(id=1,decision="unresolved",refs=[],reason="unstructured")]))
                self.assertTrue(edited["accepted"],edited)
                self.assertEqual((await call("start_investigation"))["amendment"]["report"],"revised")
