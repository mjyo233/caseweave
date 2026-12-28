"""Offline amendment checks using a queue between a client and a closed service."""
from copy import deepcopy
import json
import unittest

from caseweave import assessment as rules, flow
import test_assessment as fixtures


class RevisionValidation(unittest.TestCase):
    def setUp(self):
        inventory = rules.materials([
            dict(component="client", access={"source":"full"}, basis="source tree", refs=[3]),
            dict(component="worker", access={"source":"blocked"}, basis="hosted", refs=[2])
        ], 4)
        self.edge = dict(contract="echo sequence", identity="request and version",
                         last_good=[1], first_bad=[2], gap="worker internals")
        self.relation = dict(identity_alignment="matched", observed_relation="mismatch")
        self.state = dict(ticket="f"*32, sources=[{}, {}, {}, {}], steps=dict(
            observe=dict(materials=inventory),
            trace=dict(boundary=rules.boundary(dict(self.edge, **self.relation), 4))))
        self.meta = dict(pivot_count=1, verdicts=[dict(status="unknown")])
        self.grade = dict(component_ids=["C1", "C2"], level="L2", confidence="medium",
                          strength="inferred", finding="different response sequence",
                          reason="correlated by trace ID", refs=[1, 2])
        self.decision = dict(id=1, decision="unresolved", reason="need more tests", refs=[])
        self.data = dict(ticket=self.state["ticket"], report="report", decisions=[self.decision],
                         gaps="no queue trace", next_test="replay samples", rca=[self.grade])

    def review(self, **patch):
        return rules.validate_revision(dict(self.data, **patch), self.state, self.meta)

    def test_different_values_can_belong_to_one_object(self):
        self.assertEqual(rules.context(self.state)["component_ids"], {"C1":"client","C2":"worker"})
        result, errors, _ = self.review()
        self.assertEqual(errors, [])
        self.assertEqual(result["rca"][0]["component"], "client / worker")
        self.assertNotIn("component", self.grade)
        self.assertEqual(self.review(**result)[0], result)
        for change in (dict(alignment="matched"), dict(self.relation, alignment="mismatch"),
                       dict(identity_alignment="matched"), dict(self.relation, observed_relation="")):
            row = dict(self.edge, **change)
            if set(change) == {"alignment"}:
                self.assertEqual(rules.boundary(row, 4), row)
            else:
                with self.assertRaises(ValueError):
                    rules.boundary(row, 4)

    def test_legacy_mismatch_requires_explicit_explanation(self):
        self.state["steps"]["trace"]["boundary"] = dict(self.edge, alignment="mismatch")
        for row in self.state["steps"]["observe"]["materials"]:
            del row["component_id"]
        before = deepcopy(self.state)
        self.assertEqual(rules.context(self.state)["observed_relation"], "unknown")
        self.assertTrue(self.review()[1])
        change = dict(self.relation, refs=[1,2], reason="same send and receive trace ID")
        for invalid in (None, {}, dict(change, refs=[2]), dict(change, reason=""),
                        dict(change, identity_alignment="partial"), dict(change, first_bad=[1])):
            self.assertTrue(self.review(boundary_correction=invalid)[1])
        result, errors, _ = self.review(boundary_correction=change)
        self.assertFalse(errors)
        self.assertEqual(result["boundary_correction"], change)
        self.assertEqual(self.state, before)

    def test_component_registry_and_implementation_visibility(self):
        for keys in (["C1","C1"], ["C1","C3"], [], [["C2"]], "C1", [1]):
            with self.assertRaises(ValueError):
                rules.grades([dict(self.grade, component_ids=keys)], self.state)
        impl = dict(self.grade, level="L4", strength="confirmed", refs=[1,2,3,4],
                    validation=[4], implementation=[3])
        self.assertTrue(self.review(rca=[impl])[1])
        del impl["component_ids"]
        self.assertTrue(self.review(rca=[dict(impl, component_id="C1", component="worker")])[1])
        self.assertFalse(self.review(rca=[dict(impl, component_id="C1")])[1])
        self.assertTrue(self.review(rca=[dict(impl, component_id="C1", implementation=[4])])[1])

    def test_batch_paths_and_input_immutability(self):
        payload = dict(self.data, ticket="private", gaps=["first", "second"],
                       next_test=[{"task":"check", "when":["before release"], "refs":[2,4]}],
                       decisions=[dict(self.decision, id=True, refs=[99], reason="")],
                       rca=[dict(self.grade, component_ids=["fake"], refs=[1]),
                            dict(self.grade, level="L3", strength="confirmed", refs=[False])])
        before = deepcopy(payload)
        result, errors, repairs = self.review(**payload)
        self.assertEqual(payload, before)
        self.assertNotIn("private", str(errors))
        self.assertEqual({e["path"] for e in errors}, {
            "ticket", "decisions[0].id", "decisions[0].refs", "decisions[0].reason",
            "rca[0].component_ids", "rca[0].refs", "rca[1].refs", "rca[1].validation"})
        self.assertEqual({r["path"] for r in repairs}, {"gaps","next_test"})
        for key in ("gaps", "next_test"):
            self.assertEqual(json.loads(result[key]), payload[key])
        with self.assertRaises(ValueError):
            rules.decisions(payload, self.state, self.meta)

    def test_reject_ambiguous_or_oversize_edits_and_bad_types(self):
        for invalid in ([""], [], ["ok", None], [{"a":2}], [{"task":"verify","refs":[99]}],
                        [{"refs":[2]}], {"x":"y"}, "x"*4001, ["x"*4000]):
            result, errors, repairs = self.review(gaps=invalid)
            self.assertEqual(result["gaps"],invalid)
            self.assertEqual(errors[0]["path"], "gaps")
            self.assertEqual(repairs, [])
        for value in (None, {}, [], True, [{"refs":[{}]}]):
            self.assertTrue(self.review(rca=value, decisions=value, boundary_correction=value)[1])
        self.assertTrue(self.review(extra=True)[1])
        self.assertFalse(self.review(gaps="x"*4000)[1])


class LegacyRevision(unittest.TestCase):
    setUp = fixtures.Assessment.setUp
    submit = fixtures.Assessment.submit
    prepare = fixtures.Assessment.prepare

    def test_auditable_correction_through_native_receipts(self):
        self.prepare(dict(fixtures.BOUNDARY, alignment="mismatch"))
        original = dict(fixtures.INTERVAL, level="L1")
        ticket = self.submit(3, dict(fixtures.FINAL, rca=[original]))["ticket"]
        self.b.decide(ticket, "codex", 100)
        self.b.finish(ticket, json.dumps(fixtures.ANSWER))
        before = self.b.detail(ticket)
        revised = dict(fixtures.INTERVAL, component_ids=["C1","C3"])
        del revised["component"]
        data = dict(fixtures.revision(ticket), rca=[revised],
                    gaps=[{"task":"correlate versions","refs":[1,2]}])
        bad = flow.compact(self.submit(4, data, False), "advance")
        self.assertEqual(bad["assessment_context"]["identity_alignment"], "mismatch")
        self.assertEqual([e["path"] for e in bad["errors"]], ["rca[0].level"])
        correction = dict(identity_alignment="matched", observed_relation="mismatch",
                          reason="same client trace and build", refs=[1,2])
        ok = self.submit(4, dict(reuse_draft=bad["draft"], boundary_correction=correction))
        self.assertEqual(ok["repairs"][0]["path"], "gaps")
        packet = self.b.detail(self.key)["packet"]
        self.assertEqual(packet["steps"]["trace"]["boundary"]["alignment"], "mismatch")
        self.assertEqual(packet["amendment"]["boundary_correction"], correction)
        self.assertEqual(packet["amendment"]["rca"][0]["component"], "client / service")
        self.assertEqual(json.loads(packet["amendment"]["gaps"]), data["gaps"])
        self.assertEqual(self.b.detail(ticket)["prompt"], before["prompt"])


if __name__ == "__main__":
    unittest.main()
