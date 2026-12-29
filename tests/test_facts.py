"""Facts retain their original identity across selection, review and delivery."""
import json
import unittest
from copy import deepcopy
from hashlib import sha256

from caseweave import delivery, facts, flow
import test_flow as fx
from test_selection import packet, snippet


class FactTests(unittest.TestCase):
    setUp = fx.FlowTests.setUp
    submit = fx.FlowTests.submit

    def test_frozen_v3_prompt_unchanged(self):
        state = packet([snippet("events",1,"start=100","end=155")],[1],dict(checks=[1]))
        state["selection_version"] = 3
        state["steps"]["trace"]["checks"] = [dict(op="sub", args=[[1,2,"155"],[1,1,"100"]], result=55)]
        prompt, _ = flow.select_packet("Latency?", state)
        # Original 0.4.4 tickets have no fact_prompt_version field.
        self.assertEqual(sha256(prompt.encode()).hexdigest(),
                         "333a1776e9d45c5b1bca79fb7bda37e0a0f7756b20ffcad5ee5b077e641a73d1")

    def test_quoted_integer_review_preserves_raw_and_audits_repair(self):
        (self.root/"trial.csv").write_text("time=155\ntime=100\n")
        self.submit(0, fx.OBS)
        self.submit(1, dict(fx.TRACE, checks=[dict(op="sub", args=[[1,1,"155"],[2,2,"100"]])]))
        self.submit(2, fx.CHALLENGE)
        ticket = self.submit(3, fx.FINAL)["ticket"]
        prompt = self.b.detail(ticket)["prompt"]
        self.assertIn("fact_refs.result 逐项照抄冻结值及 JSON 类型", prompt)
        self.assertNotIn("结果字符串为精确小数或分数", prompt)
        self.b.decide(ticket, "codex", 100)
        raw = json.dumps(dict(answer="verify units", followups=[
            dict(task=task, reason="compare", stop="available") for task in ("unit","clock")],
            verdicts=[dict(id=1, status="support", reason="delta", refs=[1,2],
                           fact_refs=[dict(id="F1", result="55")])]))
        self.b.finish(ticket, raw)
        saved = self.b.detail(ticket)
        self.assertEqual((saved["reply"], saved["prompt"]), (raw, prompt))
        self.assertEqual((len(saved["attempts"]), len(saved["followups"])), (1,2))
        self.assertEqual(saved["packet"]["verdicts"][0]["fact_refs"], [dict(id="F1", result=55)])
        repairs = saved["packet"]["fact_repairs"]
        self.assertEqual(repairs, [dict(pivot=1, index=0, id="F1", conversion="string_to_integer",
                                        original="55", result=55)])
        self.assertTrue(any(e["action"] == "复审引用格式修正" and json.loads(e["body"]) == repairs
                            for e in saved["events"]))

    def test_no_other_coercion_or_bypass(self):
        state = packet([snippet("events",1,"a=2","b=3")],[1])
        state["steps"]["trace"]["checks"] = [
            dict(op=op, args=[[1,1,"2"],[1,2,"3"]], result=value, unit="ticks")
            for op,value in (("sub",-1), ("lt",True), ("ratio","2/3"))]
        sel = dict(check_ids=[1,2,3], source_ids=[1])
        ref = dict(id="F1", result="-1", unit="ticks")
        with self.assertRaises(ValueError):
            facts.validate([ref], state, {1})  # A local revision must copy JSON types.
        self.assertEqual(facts.validate([ref], state, {1}, sel, repair_integer_text=True)[0]["result"], -1)
        for bad in [dict(ref,result=x) for x in ("-01","-1.0","-1e0","-1 ","1",-1.0,False)] + [
                dict(ref,unit="s"), dict(ref, id="F2", result="true"), dict(ref,id="F2",result=1),
                dict(ref,id="F3",result=2/3), dict(ref,id="F3",result="4/6")]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                facts.validate([bad],state,{1},sel,repair_integer_text=True)
        with self.assertRaisesRegex(ValueError,"全部输入证据"):
            facts.validate([ref],state,set(),sel,repair_integer_text=True)
        with self.assertRaisesRegex(ValueError,"未送审"):
            facts.validate([ref],state,{1},dict(sel,check_ids=[]),repair_integer_text=True)

    def test_fact_mismatch_explained_in_event(self):
        self.launch()
        parsed = self.review(dict(self.ref, result=15.5))
        self.assertNotIn("verdicts", parsed)
        self.assertNotIn("fact_repairs", parsed)
        error = parsed["fact_errors"][0]["reason"]
        self.assertIn('期望字符串 "15.5"，收到浮点数 15.5', error)
        self.assertTrue(any(e["action"] == "答复格式异常" and "Q1 " + error in e["body"]
                            for e in self.b.detail(self.ticket)["events"]))

    def test_integer_repair_never_promotes_sibling_mismatch(self):
        self.submit(0, fx.OBS)
        check = dict(op="mul", args=[[1,1,"0x10"],[2,2,"0.5"]])
        self.submit(1, dict(fx.TRACE, checks=[check]))
        self.submit(2, fx.CHALLENGE)
        ticket = self.submit(3, dict(fx.FINAL, pivots=fx.FINAL["pivots"] * 2))["ticket"]
        self.b.decide(ticket, "codex", 100)
        raw = json.dumps(dict(answer="delta", followups=[dict(task="unit", reason="r", stop="s")],
            verdicts=[dict(id=i, status="support", reason="test", refs=[1,2],
                           fact_refs=[dict(id="F1", result=value)])
                      for i,value in enumerate(["8", "untrusted text"],1)]))
        self.b.finish(ticket, raw)
        saved = self.b.detail(ticket)
        self.assertEqual(saved["reply"], raw)
        self.assertEqual(saved["followups"], [])
        self.assertNotIn("verdicts", saved["packet"])
        self.assertNotIn("fact_repairs", saved["packet"])
        problem, = saved["packet"]["fact_errors"]
        self.assertEqual(problem["pivot"], 2)
        self.assertNotIn("untrusted text", problem["reason"])

    def launch(self):
        self.submit(0, fx.OBS)
        checks = [dict(fx.TRACE["checks"][0], subject=f"batch-{n}", metric="delta", unit="s")
                  for n in range(1, 8)]
        trace = flow.compact(self.submit(1, dict(fx.TRACE, checks=checks)), "advance")
        self.assertTrue(trace["accepted"])
        self.ref = trace["fact_index"][-1]
        self.assertEqual(self.ref, dict(id="F7", subject="batch-7", metric="delta", unit="s", result="15.5"))
        self.submit(2, fx.CHALLENGE)
        pivot = dict(fx.FINAL["pivots"][0], dependencies=dict(checks=[7]))
        r = self.submit(3, dict(fx.FINAL, pivots=[pivot]))
        self.ticket, self.key = r["ticket"], r["investigation"]
        return self.b.detail(self.ticket)

    def review(self, citation):
        self.b.decide(self.ticket, "codex", 100)
        self.b.finish(self.ticket, json.dumps(dict(answer="see source", followups=[], verdicts=[
            dict(id=1, status="support", reason="confirmed delta", refs=[1, 2], fact_refs=[citation])])))
        return self.b.detail(self.ticket)["packet"]

    def test_renumbered_selection_and_amendment(self):
        ticket = self.launch()
        self.assertEqual(ticket["packet"]["selection"]["check_ids"], [1,2,3,4,5,7])
        packet = json.loads(ticket["prompt"].split("\n\n")[3])
        self.assertEqual(packet["pivots"][0]["dependencies"]["checks"], [6])
        self.assertEqual(packet["checks"][5]["id"], "F7")
        self.assertNotIn("batch-6", ticket["prompt"])
        self.assertIn("verdicts", self.review(self.ref))
        self.assertEqual(flow.start(self.b,"p","A","")["review"]["verdicts"][0]["fact_refs"], [self.ref])
        (self.root/"trial.csv").unlink()
        def amend(ref):
            decision = dict(id=1, decision="unresolved", reason="different clocks", refs=[1,2], fact_refs=[ref])
            return self.submit(4, dict(decisions=[decision], gaps="need sync", next_test="compare", changed_assessments=[]))
        for field, value in [("subject","batch-2"),("metric","sum"),("unit","ms"),("result",15.5)]:
            result = amend(dict(self.ref, **{field:value}))
            self.assertFalse(result["accepted"])
            self.assertIn(field, result["errors"][0]["expected"])
        self.assertTrue(amend(self.ref)["accepted"])
        saved = delivery.export(self.b.home, self.key)
        last = saved["facts"][-1]
        self.assertEqual(last["inputs"][1], dict(source_id=2, file="trial.csv", line=2, literal="0.5"))
        self.assertTrue(last["arithmetic_verified"])
        self.assertFalse(last["labels_verified"])
        self.assertEqual(saved["amendment"]["decisions"][0]["fact_refs"], [self.ref])
        self.assertEqual(len(saved["usage"]), 1)

    def test_bad_review_cannot_override_local_fact(self):
        self.launch()
        parsed = self.review(dict(self.ref, subject="batch-1"))
        self.assertNotIn("verdicts", parsed)
        self.assertIn("subject", parsed["fact_errors"][0]["reason"])
        saved = delivery.export(self.b.home, self.key)
        self.assertIn("batch-1", saved["review"])
        self.assertEqual(saved["facts"][-1]["subject"], "batch-7")
        self.assertEqual(saved["reconciliation"][0]["status"], "unstructured")
        self.assertTrue(saved["reconciliation"][0]["fact_errors"])

    def test_unsent_calculation_not_citable_by_reviewer(self):
        self.launch()
        parsed = self.review(dict(self.ref, id="F6", subject="batch-6"))
        self.assertNotIn("verdicts", parsed)
        self.assertIn("未送审", parsed["fact_errors"][0]["reason"])

    def test_legacy_unlabeled_boolean_and_aliases(self):
        self.prepare()
        state = deepcopy(self.b.detail(self.start["investigation"])["packet"])
        check = state["steps"]["trace"]["checks"][0]
        check.update(op="lt",result=False)
        row, = facts.catalog(state)
        self.assertNotIn("subject", row)
        ref = dict(id="F1",result=False)
        aliases = dict(source_ids=[3], covered_by={"1":3,"2":3}, check_ids=[1])
        facts.validate([ref],state,{1},aliases)
        for item in [dict(ref,result=0), dict(ref,unit="kg"),dict(ref,id="F2"),None]:
            with self.assertRaises(ValueError):
                facts.validate([item],state,{1,2})
        with self.assertRaises(ValueError):
            facts.validate([ref],state,{1})
        check["result"] = True
        self.assertFalse(facts.catalog(state)[0]["arithmetic_verified"])

    prepare = fx.FlowTests.prepare

    def test_no_model_provided_result_or_unbounded_labels(self):
        self.submit(0, fx.OBS)
        for extra in (dict(result="15.5"),dict(subject="x"*81),dict(unit="a\nb"),dict(metric=[])):
            trial = dict(fx.TRACE["checks"][0], **extra)
            self.assertFalse(self.submit(1,dict(fx.TRACE,checks=[trial]))["accepted"])
