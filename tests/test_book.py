import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from caseweave.agents import execute
from caseweave.core import Book
from caseweave.web import handler, ThreadingHTTPServer


class BookTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name).resolve()
        self.book = Book(self.tmp / "state")
        self.book.limit = 30000
        self.project = self.tmp / "alpha"
        for name in ["alpha", "beta"]:
            path = self.tmp / name
            path.mkdir()
            self.book.register(name, path)
        self.source = self.project / "facts.txt"
        self.source.write_text("measurement: 78\nnext: 300\n")
        self.refs = [dict(file="facts.txt", start=1, end=1, anchor="measurement")]

    def item(self, issue="A1", **kwargs):
        return self.book.propose("alpha", str(self.project), issue, "What changed?", self.refs,
                                 impact="Compare periods", **kwargs)

    def test_snapshot_and_context(self):
        key = self.item()
        self.source.write_text("changed")
        self.assertIn("measurement: 78", self.book.detail(key)["prompt"])
        self.assertNotIn("next: 300", self.book.detail(key)["prompt"])
        with self.assertRaises(ValueError):
            self.item()

    def test_boundaries(self):
        key = self.item(finding="A claim")
        with self.assertRaises(ValueError):
            self.book.fetch("beta", key)
        with self.assertRaises(ValueError):
            self.item("DIFFERENT", inputs=[key])
        with self.assertRaises(ValueError):
            self.book.propose("alpha", str(self.tmp), "A1", "q", [], finding="wrong")
        outside = self.tmp / "outside"
        outside.write_text("measurement: 94")
        (self.project / "link").symlink_to(outside)
        for f in ["link", "../outside", str(outside)]:
            self.refs[0]["file"] = f
            with self.assertRaises(ValueError):
                self.item()

    def test_parallel_and_join(self):
        keys = [self.item(finding=f"branch {i}") for i in range(2)]
        self.book.verify("alpha", keys[0], "反驳", "Observation differs", self.refs)
        k = self.book.manual("alpha", "A1", "compare", "synthesize", keys)
        prompt = self.book.detail(k)["prompt"]
        for text in ["branch 0", "branch 1", "Observation differs"]:
            self.assertIn(text, prompt)
        self.assertEqual(self.book.overview()["budget"]["held"], 0)
        self.book.decide(k, "reject", note="Missing context")
        self.assertEqual(self.book.fetch("alpha", k)["status"], "rejected")

    def test_race(self):
        key = self.item()
        def approve(k):
            try:
                self.book.decide(k, "codex", 20000)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(3) as pool:
            self.assertEqual(sum(pool.map(approve, [key]*3)), 1)
        self.assertFalse(approve(self.item()))
        self.book.finish(key, "stopped", error=True)
        self.assertEqual(self.book.overview()["budget"]["held"], 20000)
        self.book.decide(key, "settle", 321)
        self.assertEqual(self.book.overview()["budget"]["remaining"], 29679)
        with self.assertRaises(ValueError):
            self.book.decide(key, "settle", 0)

    def test_resume(self):
        key = self.item()
        self.book.decide(key, "claude", 500, scope="workspace")
        self.book.finish(key, "answer", "S1")
        follow = self.item(parent=key)
        self.assertEqual(self.book.detail(follow)["previous"], "S1")
        with self.assertRaises(ValueError):
            self.book.decide(follow, "codex", 500, scope="workspace")
        with self.assertRaises(ValueError):
            self.item(parent=key)

    def test_manual_and_adapters(self):
        for engine in ("claude", "codex"):
            k = self.book.manual("alpha", "NEW", "help", "plan", [])
            self.book.decide(k, engine, 400, model="sample-v1")
            def fake(cmd, **kw):
                self.assertNotEqual(Path(kw["cwd"]), self.project)
                self.assertNotIn("shell", kw)
                self.assertIn("sample-v1", cmd)
                if cmd[0] == "claude":
                    self.assertIn("4.00",cmd)
                    raw = json.dumps(dict(result="ok",subtype="success",session_id="s",total_cost_usd=2))
                else:
                    Path(cmd[cmd.index("-o")+1]).write_text("ok")
                    raw = '{"type":"thread.started","thread_id":"s"}\n{"type":"turn.completed","usage":{}}'
                return subprocess.CompletedProcess(cmd, 0, raw.encode())
            with patch("caseweave.agents.subprocess.run", fake):
                execute(self.book,k)
            self.assertEqual(self.book.detail(k)["reply"], "ok")
            self.assertEqual(self.book.detail(k)["session"], "")

    def test_http_flow(self):
        server = ThreadingHTTPServer(("127.0.0.1",0),handler(self.book,"test",True))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        origin = f"http://127.0.0.1:{server.server_port}"
        with urllib.request.urlopen(origin) as response:
            self.assertIn(b"Caseweave",response.read())
        def post(action, token="test", **fields):
            data = json.dumps(dict(action=action,**fields)).encode()
            req = urllib.request.Request(origin+"/api", data, {"Authorization":"Bearer "+token})
            with urllib.request.urlopen(req) as res:
                return json.load(res)
        with self.assertRaises(urllib.error.HTTPError):
            post("list", token="bad")
        x = post("draft", project="alpha", issue="M", question="手动提问", mode="plan", inputs=[])
        self.assertEqual(x["status"], "pending")
        with patch("caseweave.web.execute") as run:
            y = post("claude", id=x["id"], amount=300)
            run.assert_not_called()
        self.assertEqual(y["status"], "done")
        post("settle",id=x["id"],amount=254)
        self.assertEqual(post("list")["budget"]["paid"],254)


class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_mcp(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        with tempfile.TemporaryDirectory() as directory:
            home=Path(directory).resolve()
            root=home/"repo"
            root.mkdir()
            book=Book(home/"db")
            book.register("test", root)
            params=StdioServerParameters(command=sys.executable,args=[
                "-m","caseweave","--home",str(book.home),"mcp","test"])
            async with stdio_client(params) as (r,w), ClientSession(r,w) as client:
                await client.initialize()
                tools=await client.list_tools()
                self.assertEqual({t.name for t in tools.tools},
                                 {"start_investigation","advance_investigation","recover_draft",
                                  "submit_review","review_result","record_finding","record_verification","record_evidence","record_claim",
                                  "get_case_state","prepare_handoff","get_followups","answer_followup"})
                base=dict(workspace=str(root),issue="A",question="Q",sources=[])
                f=await client.call_tool("record_finding",dict(**base,finding="F"))
                self.assertFalse(f.isError, f)
                reply=await client.call_tool("submit_review",dict(**base,impact="test",inputs=[f.structuredContent["ticket"]]))
                self.assertFalse(reply.isError, reply)
                key=reply.structuredContent["ticket"]
                view=await client.call_tool("review_result",{"ticket":key})
                self.assertEqual(view.structuredContent["status"],"pending")
                self.assertIn("F",book.detail(key)["prompt"])
                self.assertEqual(book.overview()["budget"]["held"],0)
                (root/"trial.txt").write_text("trial observed\n")
                async def call(name, **args):
                    result = await client.call_tool(name,args)
                    self.assertFalse(result.isError,result)
                    return result.structuredContent
                e = await call("record_evidence",issue="A",sources=[
                    dict(file="trial.txt",start=1,end=1,anchor="trial")])
                h = await call("record_claim",issue="A",kind="hypothesis",
                               statement="private guess",dependencies=[e["ticket"]])
                review = await call("prepare_handoff",issue="A",profile="blind",question="why?",
                                    inputs=[h["ticket"]],impact="private guess")
                ticket=review["ticket"]
                self.assertNotIn("private guess",book.detail(ticket)["prompt"])
                book.decide(ticket,"claude",50)
                book.finish(ticket,'{"answer":"test","followups":[{"task":"verify","reason":"scope","stop":"done"}]}')
                tasks=await call("get_followups",ticket=ticket)
                self.assertEqual(tasks["tasks"][0]["number"],1)
                await call("answer_followup",ticket=ticket,number=1,
                           observation="checked",evidence=[e["ticket"]])
                state=await call("get_case_state",issue="A")
                self.assertEqual(state["records"][-1]["kind"],"observation")
