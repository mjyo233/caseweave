"""Per-proposition audit. No model execution or access to another project."""
import json
import unittest

from caseweave import delivery, reconciliation
import test_assessment as fx
import test_routing


class Reconciliation(unittest.TestCase):
    setUp = fx.Assessment.setUp
    prepare = fx.Assessment.prepare
    submit = fx.Assessment.submit
    finish = fx.Assessment.finish

    def read(self):
        return delivery.export(self.b.home, self.key, "p")

    def test_disagreement_and_unknown_are_not_votes(self):
        self.prepare()
        second = dict(fx.PIVOT, question="Does the rule hold across clients?",
                      claim=dict(fx.CLAIM, statement="Rounding is identical across clients."),
                      dependencies={"normal": [1], "counter": []})
        third = dict(fx.PIVOT, question="Is the original claim supported by the example?")
        ticket = self.submit(3, dict(fx.FINAL, pivots=[fx.PIVOT, second, third]))["ticket"]
        self.assertEqual(self.read()["reconciliation"][0]["status"], "awaiting_review")
        self.b.decide(ticket, "codex", 100)
        answer = dict(fx.ANSWER, verdicts=[
            fx.VERDICT, dict(id=2, status="unknown", reason="Missing clients", refs=[]),
            dict(fx.VERDICT, id=3, status="support")],
            followups=[dict(task="compare clients", reason="different rounding modes", stop="find mismatch")])
        self.b.finish(ticket, json.dumps(answer))
        self.submit(4, dict(fx.revision(ticket), decisions=[
            fx.TAKE, dict(fx.TAKE, id=2), dict(fx.TAKE, id=3)]))
        before = self.b.db.read_bytes()
        result = self.read()
        conflict, undecided, aligned = result["reconciliation"]
        self.assertEqual([x["pivot"] for x in result["reconciliation"]], [1, 2, 3])
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["review"]["local_refs"], [1, 2])
        self.assertEqual(conflict["review"]["reason"], fx.VERDICT["reason"])
        self.assertEqual(conflict["decision"]["reason"], fx.TAKE["reason"])
        self.assertIsNone(conflict["candidate"])
        self.assertEqual(undecided["review"]["status"], "unknown")
        self.assertEqual(undecided["decision"]["decision"], "accept")
        self.assertEqual(undecided["status"], "unresolved")
        self.assertEqual(undecided["coverage"]["status"], "partial")
        self.assertIn("未决", undecided["next"])
        self.assertEqual(aligned["status"], "agreement")
        self.assertEqual(result["report"], fx.FINAL["report"])
        self.assertEqual(result["amendment"]["report"], fx.revision(ticket)["report"])
        self.assertEqual(len(result["usage"]), 1)
        self.assertEqual(before, self.b.db.read_bytes())

    def test_rejected_draft_cannot_settle_or_override(self):
        ticket = self.finish()
        rejected = self.submit(4, dict(fx.revision(ticket), gaps=""), False)
        row, = self.read()["reconciliation"]
        self.assertEqual(row["status"], "review_only")
        self.assertIsNone(row["decision"])
        self.assertEqual(row["candidate"]["draft_id"], rejected["draft"])
        self.assertFalse(row["candidate"]["accepted"])
        self.assertEqual(row["candidate"]["comparison"], "conflict")
        self.assertEqual(row["candidate"]["decision"], "accept")
        self.submit(4, dict(fx.revision(ticket), decisions=[dict(fx.TAKE, refs=[0])]), False)
        row, = self.read()["reconciliation"]
        self.assertIsNone(row["candidate"])
        self.assertIsNone(row["decision"])

    def test_unstructured_cannot_decide(self):
        self.finish(dict(fx.ANSWER, verdicts=[]))
        row, = self.read()["reconciliation"]
        self.assertEqual(row["status"], "unstructured")
        self.assertIsNone(row["review"])

    def test_legacy_unmapped_refs_and_partial_packet(self):
        state = {"steps": {"synthesis": {"pivots": [fx.PIVOT]}}, "sources": [{}]*5}
        meta = {"verdicts": [{"refs": [1], "status": "refute"}]}
        saved = dict(review_status="done", draft=None, draft_id=None,
                     amendment=dict(decisions=[dict(fx.TAKE, refs=[2, 5])]))
        row, = reconciliation.compare(state, meta, saved)
        self.assertEqual(row["coverage"]["status"], "unavailable")
        self.assertIsNone(row["review"]["local_refs"])
        self.assertIsNone(row["decision"]["unsent_refs"])
        meta["selection"] = dict(source_ids=[3,4], covered_by={"2":3})
        row, = reconciliation.compare(state, meta, saved)
        self.assertEqual(row["review"]["local_refs"], [3])
        self.assertEqual(row["decision"]["unsent_refs"], [5])
        self.assertIn("未送审", row["next"])
        meta["fact_errors"] = [dict(pivot=1, reason="citation mismatch")]
        row, = reconciliation.compare(state, meta, saved)
        self.assertEqual(row["status"], "unstructured")
        self.assertEqual(row["fact_errors"], meta["fact_errors"])
        self.assertIsNone(row["review"])


class DeliveryBridge(unittest.TestCase):
    setUp = test_routing.MultiProject.setUp
    prepare = test_routing.MultiProject.prepare
    open = test_routing.MultiProject.open
    close = staticmethod(test_routing.MultiProject.close)
    call = test_routing.MultiProject.call
    finish = test_routing.MultiProject.finish

    def test_scoped_reconciliation(self):
        t = self.finish(self.a, "one")
        self.book.decide(t, "codex", 100)
        self.book.finish(t, json.dumps(fx.ANSWER))
        key = self.book.detail(t)["packet"]["investigation"]
        exported = delivery.export(self.book.home, key, "alpha")
        with self.assertRaises(ValueError):
            delivery.export(self.book.home, key, "beta")
        before = self.book.db.read_bytes()
        def read(root, chat):
            return self.call(root, chat, "delivery", section="reconciliation")
        self.assertEqual(read(self.b, "one")["status"], "session_mismatch")
        self.assertEqual(read(self.a, "two")["status"], "unbound_session")
        rows = json.loads(read(self.a, "one")["text"])
        self.assertEqual(rows, exported["reconciliation"])
        self.assertEqual(rows[0]["status"], "no_claim")
        for field in ("facts", "reconciliation"):
            item = self.call(self.a, "one", "delivery", section=field, number=1)
            self.assertEqual(json.loads(item["text"]), exported[field][0])
            for bad in [True, 0, 2]:
                self.assertEqual(self.call(self.a, "one", "delivery", section=field, number=bad)["status"], "blocked")
        self.assertEqual(before, self.book.db.read_bytes())
