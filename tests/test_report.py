import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from caseweave.report import run


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d=Path(tmp.name)
        self.paths=d/'s.zip',d/'a.json',d/'b.json'
        def event(t,**kw):
            return dict(type=t,data=kw)
        receipt=dict(answer="secret",ticket="b",status="done",investigation="a")
        events=[event("step/start"),event("llm/retry",failure=dict(code="TRANSPORT")),
                event("assistant/attempt"), event("assistant/message",usage=dict(totalTokens=9),
                stream=[dict(usage=dict(totalTokens=9))]),
                event("tool/call",name="caseweave_review",callId="abc"),
                event("tool/result",message=dict(toolCallId="abc",content=[
                    dict(type="text",text=json.dumps(receipt))]))]
        with zipfile.ZipFile(self.paths[0],"w") as z:
            z.writestr("session.v4.jsonl","\n".join(map(json.dumps,events)))
        base=dict(project="secret",issue="test",created="2026-01-01T00:00:00",events=[])
        a=dict(base,id="a",packet=dict(kind="investigation",ticket="b",amendment=dict(ticket="b")))
        digest=hashlib.sha256(b"prompt").hexdigest()
        attempt=dict(number=1,engine="claude",reserve=300,actual=None,status="failed",
                     ticket="b",digest=digest,started=None,finished=None,usage="")
        final=dict(attempt,number=2,engine="codex",actual=42,status="done",usage=json.dumps(
            dict(codex_usage_reports=[dict(input_tokens=10,cached_input_tokens=8,output_tokens=2)])))
        self.b=dict(base,id="b",status="done",prompt="prompt",attempts=[attempt,final],
                    packet=dict(kind="d2",investigation="a",answer="secret"))
        self.paths[1].write_text(json.dumps(a))
        self.paths[2].write_text(json.dumps(self.b))

    def test_no_duplicate_usage_or_body(self):
        out=run(*self.paths)
        self.assertEqual(out["ds"]["totalTokens"]["observed"],9)
        self.assertFalse(out["ds_total_coverage_complete"])
        self.assertEqual(out["premium"][1]["reported_or_derived_total"],12)
        self.assertIsNone(out["premium"][0]["reported_or_derived_total"])
        self.assertEqual(out["pending_cents"],300)
        self.assertTrue(out["amended"])
        self.assertNotIn("secret",json.dumps(out))

    def test_mismatched_exports(self):
        for key in ["prompt","id","project","issue"]:
            self.paths[2].write_text(json.dumps(dict(self.b,**{key:"wrong"})))
            with self.assertRaises(ValueError):
                run(*self.paths)
        self.b["packet"]["answer"]="wrong"
        self.paths[2].write_text(json.dumps(self.b))
        with self.assertRaises(ValueError):
            run(*self.paths)
