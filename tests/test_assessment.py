"""Closed interfaces, inference audit and the unpaid post-review step."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from caseweave import flow, dsh
from caseweave.core import Book
from integrations.dsh.prepare import load_source, replay

MATERIALS = [
    dict(component="client", access=dict(source="full"), basis="private code", refs=[3]),
    dict(component="worker", access=dict(source="blocked", symbols="partial"),
         basis="private symbol map", refs=[1]),
    dict(component="service", access=dict(source="blocked", trace="full"),
         basis="private contract", refs=[2]),
    dict(component="proxy", access=dict(source="unknown"), basis="private unchecked", refs=[]),
]
BOUNDARY = dict(contract="private interface", identity="private request and build", alignment="matched",
                last_good=[1], first_bad=[2], gap="private missing internals")
OBS = dict(observation="private observation", ids=[1,2], materials=MATERIALS, sources=[
    dict(file="run.txt", start=i, end=i, anchor="item") for i in range(1,5)])
TRACE = dict(derivation="private inference", assumptions="private scope", ids=[1,2],
             no_math="compare rounded output", boundary=BOUNDARY)
CHALLENGE = dict(alternative="private alternative", test="private experiment", gaps="private gaps", ids=[2])
INTERVAL = dict(component="service",level="L2",confidence="high",strength="confirmed",
                finding="private interval",reason="private basis",refs=[1,2])
HYPOTHESIS = dict(INTERVAL,level="L3",confidence="medium",strength="conditional")
CLAIM = dict(statement="Different inputs always produce different rounded outputs",kind="generalization",
             premises="round to nearest",scope="finite decimals",falsifier="two inputs in one bin")
PIVOT = dict(question="Does this implication hold?",if_false="Measure post-round values",refs=[1,2],claim=CLAIM)
FINAL = dict(report="private report",rca=[INTERVAL,HYPOTHESIS],pivots=[PIVOT])
VERDICT = dict(id=1,status="refute",refs=[1,2],reason="1.1 and 1.2 both round to 1")
ANSWER = dict(answer="not universal",verdicts=[VERDICT],followups=[])
TAKE = dict(id=1,decision="accept",reason="recomputed for both inputs",refs=[1,2])


def revision(ticket):
    return dict(ticket=ticket,report="revised private report",rca=[INTERVAL],decisions=[TAKE],
                gaps="need output samples",next_test="compare outputs across one rounding boundary")


class Assessment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "work"
        self.root.mkdir()
        (self.root / "run.txt").write_text("item in 1.1\nitem out 1.2\nitem implementation\nitem retest\n")
        self.b = Book(self.base / "book")
        self.b.register("p", self.root)
        self.issue = "R"
        self.start = flow.start(self.b, "p", self.issue, "Changed output?")
        self.key = self.start["investigation"]

    def submit(self, rev, data, ok=True):
        result = flow.advance(self.b, "p", self.issue, rev, data)
        self.assertEqual(result["accepted"], ok, result)
        return result

    def prepare(self, boundary=BOUNDARY):
        self.submit(0, OBS)
        self.submit(1, dict(TRACE, boundary=boundary))
        self.submit(2, CHALLENGE)

    def finish(self, answer=ANSWER):
        self.prepare()
        ticket = self.submit(3, FINAL)["ticket"]
        self.b.decide(ticket, "codex", 125)
        self.b.finish(ticket, json.dumps(answer))
        return ticket

    def test_inventory_and_boundary(self):
        self.assertIn("materials", self.start["next"])
        for rows in ([], MATERIALS * 2, [dict(MATERIALS[0],refs=[True])],
                     [dict(MATERIALS[0],access={"source":"present"})]):
            self.submit(0, dict(OBS,materials=rows), False)
        r = self.submit(0, OBS)
        self.assertEqual([m["visibility"] for m in r["observe"]["materials"]],
                         ["white","gray","black","unknown"])
        self.assertIn("boundary",r["next"])
        self.submit(1,dict(TRACE,boundary=dict(BOUNDARY,first_bad=[9])),False)
        self.submit(1,TRACE)
        self.assertIn("claim", self.submit(2,CHALLENGE)["next"])

    def test_levels_and_confidence(self):
        self.prepare()
        impl = dict(INTERVAL, level="L4", refs=[1,2,3,4], implementation=[3], validation=[4])
        for grade in (impl,dict(impl,component="client",validation=[3]),
                      dict(HYPOTHESIS,confidence="high"),dict(INTERVAL,refs=[2]),
                      dict(INTERVAL,level="L3"),dict(INTERVAL,level="L1",refs=[1]),
                      dict(INTERVAL,confidence="low",strength="insufficient",refs=[1,True])):
            self.submit(3,dict(FINAL,rca=[grade]),False)
        verified = dict(INTERVAL,level="L3",validation=[4],refs=[1,2,4])
        result = self.submit(3,dict(FINAL,rca=[verified,dict(impl, component="client")]))
        self.assertEqual(result["synthesis"]["rca"][0]["component"],"service")

    def test_mismatch_caps_localization(self):
        self.prepare(dict(BOUNDARY,alignment="mismatch"))
        self.submit(3,FINAL,False)
        self.submit(3,dict(FINAL,rca=[dict(INTERVAL,level="L1")]))

    def test_partial_is_conditional(self):
        self.prepare(dict(BOUNDARY,alignment="partial"))
        self.submit(3,FINAL,False)
        result = self.submit(3,dict(FINAL,rca=[HYPOTHESIS],local_only=True))
        self.assertNotIn("review_command",result)
        self.assertNotIn("caseweave_review",result["next"])
        self.assertEqual(self.b.detail(result["ticket"])["status"],"pending")

    def test_no_overclaim_before_first_anomaly(self):
        self.prepare(dict(BOUNDARY,last_good=[],first_bad=[],alignment="unknown"))
        self.submit(3,dict(FINAL,rca=[dict(INTERVAL,level="L1")]),False)
        self.submit(3,dict(FINAL,rca=[dict(INTERVAL,level="L0")]))

    def test_claim_only_packet(self):
        self.prepare()
        for claim in (None, dict(CLAIM, ranking="private"),dict(CLAIM,scope=""),dict(CLAIM,statement="x"*241)):
            self.submit(3,dict(FINAL,pivots=[dict(PIVOT,claim=claim)]),False)
        self.submit(3,dict(FINAL,no_claim="not applicable"),False)
        self.submit(3,dict(FINAL,pivots=[{k:v for k,v in PIVOT.items() if k!="claim"}]),False)
        ticket = self.submit(3,FINAL)["ticket"]
        raw = self.b.detail(ticket)["prompt"]
        self.assertNotIn("private",raw)
        self.assertLessEqual(len(raw),24000)
        pivot = json.loads(raw.split("\n\n")[3])["pivots"][0]
        self.assertEqual(pivot,dict(PIVOT,id=1))
        self.assertEqual(self.b.overview()["budget"]["held"],0)

    def test_bad_verdict_is_not_a_vote(self):
        ticket = self.finish(dict(ANSWER,verdicts=[dict(VERDICT,id=2)]))
        result = flow.start(self.b,"p",self.issue,"")
        self.assertFalse(result["review"]["structured"])
        self.assertTrue(result["review"]["reply"])
        self.submit(4,revision(ticket),False)
        self.submit(4,dict(revision(ticket),decisions=[dict(TAKE,decision="unresolved",refs=[])]))

    def test_per_question_decisions(self):
        self.prepare()
        second = dict(PIVOT,question="Is sampling adequate?",refs=[4])
        second.pop("claim")
        ticket = self.submit(3,dict(FINAL,pivots=[PIVOT,second]))["ticket"]
        self.b.decide(ticket,"claude",10)
        self.b.finish(ticket,json.dumps(dict(ANSWER,verdicts=[
            VERDICT,dict(id=2,status="unknown",refs=[],reason="sample size")],
            followups=[dict(task="sample",reason="test",stop="100")])))
        self.submit(4,revision(ticket),False)
        data = dict(revision(ticket),decisions=[TAKE,dict(TAKE,id=2,decision="unresolved",refs=[])])
        self.assertEqual(self.submit(4,data)["amendment"]["verdicts"][1]["status"],"unknown")

    def test_revision_requires_own_completed_ticket(self):
        self.prepare()
        ticket = self.submit(3,FINAL)["ticket"]
        self.submit(4,revision(ticket),False)
        self.b.decide(ticket,"claude",100)
        self.submit(4,revision(ticket),False)
        self.b.finish(ticket,"failed",error=True)
        self.assertNotIn("needs_revision",self.submit(4,revision(ticket),False))

    def test_revision_audit_and_replay(self):
        ticket = self.finish()
        before = self.b.detail(ticket)
        receipt = dsh.result(self.b,ticket)
        self.assertIn("start_investigation",receipt["action"])
        self.assertEqual(receipt["verdicts"][0]["local_refs"],[1,2])
        state = flow.start(self.b,"p",self.issue,"")
        self.assertTrue(state["needs_revision"])
        self.assertIn("decisions",state["next"])
        self.submit(4,revision("0"*32),False)
        self.submit(4,dict(revision(ticket),decisions=[dict(TAKE,refs=[5])]),False)
        bad = self.submit(4,dict(revision(ticket),gaps=""),False)
        self.assertTrue(bad["needs_revision"])
        fixed = self.submit(4,dict(reuse_draft=bad["draft"],gaps="not observed"))
        self.assertNotIn("needs_revision",fixed)
        self.assertEqual(fixed["revision"],5)
        self.assertEqual(self.b.detail(self.key)["reply"],FINAL["report"])
        self.assertEqual(self.b.detail(ticket)["prompt"],before["prompt"])
        self.assertEqual(self.b.detail(ticket)["reply"],before["reply"])
        self.assertEqual(self.b.overview()["budget"]["held"],125)
        self.assertEqual(len(self.b.overview()["rows"]),2)
        self.assertEqual(flow.start(self.b,"p",self.issue,"")["amendment"],fixed["amendment"])
        self.assertIn("已综合修订",dsh.result(self.b,ticket)["action"])
        self.submit(5,revision(ticket),False)
        clone = Book(self.base / "clone")
        _, fresh = replay(clone,self.root,load_source(self.b.home,self.key))
        self.assertEqual(clone.detail(fresh)["prompt"],before["prompt"])
        self.assertNotIn("amendment",clone.detail(clone.detail(fresh)["packet"]["investigation"])["packet"])

    def test_concurrent_amendment(self):
        ticket = self.finish()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _:flow.advance(self.b,"p","R",4,revision(ticket)),range(2)))
        self.assertEqual(sum(r["accepted"] for r in results),1)
        self.assertEqual(sum(e["action"]=="综合修订" for e in self.b.detail(self.key)["events"]),1)

    @patch("caseweave.dsh.shutil.which",return_value="/local/mock")
    def test_chat_roundtrip_without_extra_call(self,_):
        self.prepare()
        ticket = self.submit(3,FINAL)["ticket"]
        cfg = dict(project="p",root=str(self.root),reserve=10,models=dict(codex=None,claude=None))
        cards = []
        def choose():
            return dict(nonce=cards[0]["nonce"],choice="codex")
        def call():
            return dsh.handle(self.b,cfg,dict(ticket=ticket),choose,cards.append)
        with patch.object(dsh.agents,"execute",side_effect=lambda b,t:b.finish(t,json.dumps(ANSWER))) as run:
            self.assertIn("start_investigation",call()["action"])
            self.assertIn(CLAIM["statement"],cards[0]["questions"][0])
            self.assertNotIn("private",str(cards))
            self.submit(4,revision(ticket))
            self.assertIn("已综合修订",call()["action"])
            run.assert_called_once()
        self.assertEqual(len(cards),1)
