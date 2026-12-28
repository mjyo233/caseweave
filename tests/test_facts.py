"""Facts retain their original identity across selection, review and delivery."""
import json
import unittest
from copy import deepcopy

from caseweave import delivery, facts, flow
import test_flow as fx


class FactTests(unittest.TestCase):
    setUp = fx.FlowTests.setUp
    submit = fx.FlowTests.submit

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
