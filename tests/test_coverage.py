"""D2 v3 coverage is local provenance, not an endorsement of the claim."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from caseweave import flow, selection
from test_selection import packet, render, snippet


def trial(sources, refs, *declarations):
    state = packet(sources, refs)
    state["selection_version"] = 3
    pivots = state["steps"]["synthesis"]["pivots"]
    for i, deps in enumerate(declarations):
        if i:
            pivots.append(dict(question=f"Alternative {i}?", if_false="Reconsider", refs=[1]))
        if deps is not None:
            pivots[i]["dependencies"] = deps
    return state


class Coverage(unittest.TestCase):
    def test_legacy_bytes_and_missing_selection(self):
        # Frozen on pre-v3 main. Do not silently regenerate a different paid prompt.
        for version, digest in [
            (1, "1595b886bdd8e140cd479e85967b04034dd32d232a5688a0e197a8733436e9c1"),
            (2, "66386d12fd4b99e00ea243b61a6e45cb929ebe9ee3c74ebfbf51cc53f3e9ec26"),
        ]:
            state = packet([snippet("fee", 1, "base=2"), snippet("rate", 1, "peak=4")], [1])
            if version == 1:
                del state["selection_version"]
            else:
                state["steps"]["synthesis"]["pivots"][0]["dependencies"] = dict(
                    normal=[1], checks=[1], counter=[])
            state["steps"]["trace"]["checks"] = [dict(op="sub", args=[[2,1,"4"],[1,1,"2"]], result=2)]
            prompt, meta = flow.select_packet("How much?", state)
            self.assertEqual(sha256(prompt.encode()).hexdigest(), digest)
            self.assertNotIn("coverage", meta)
            self.assertEqual(selection.coverage(state, meta)[0]["status"],
                             "undeclared" if version == 1 else "partial")
            self.assertEqual(selection.coverage(state, {})[0]["status"], "unavailable")
            self.assertEqual(selection.coverage({}, None), [])

    def test_undeclared_is_not_missing_or_a_proof(self):
        state = trial([snippet("orders", 1, "queued")], [1], None, {}, dict(counter=[]))
        body, sel = render(state)
        self.assertEqual(sel["version"], 3)
        self.assertNotIn("coverage", body)
        self.assertEqual([row["status"] for row in sel["coverage"]], ["undeclared", "undeclared", "partial"])
        self.assertEqual(body["gaps"], sel["gaps"])
        self.assertEqual([g["reason"] for g in body["gaps"]], ["undeclared", "undeclared", "missing"])
        self.assertTrue(all(row["next"] for row in sel["coverage"]))

    def test_maximize_whole_questions_before_filling_the_first(self):
        # Two slots left. Question 1 consumes both, but questions 2 and 3
        # each need just one. A round-robin would leave two questions partial.
        state = trial([snippet("stock", i, f"count={i}") for i in range(1, 27)],
                      list(range(1, 23)), dict(identity=[23, 24]), dict(normal=[25]), dict(checks=[1]))
        state["steps"]["trace"]["checks"] = [dict(op="sub", args=[[26,26,"26"],[1,1,"1"]], result=25)]
        original = deepcopy(state)
        body, sel = render(state)
        self.assertEqual(sel["source_ids"], [*range(1,23), 25, 26])
        self.assertEqual(body["checks"][0]["args"], [[24,26,"26"], [1,1,"1"]])
        self.assertEqual(body["gaps"], [dict(pivot=1, role="identity", reason="budget")])
        self.assertEqual([row["status"] for row in sel["coverage"]],
                         ["partial", "declared_covered", "declared_covered"])
        self.assertTrue(all(e["packet_id"] is None
                            for e in sel["coverage"][0]["dependencies"]["identity"]))
        self.assertEqual(sel["coverage"], selection.coverage(state, json.loads(json.dumps(sel))))
        self.assertEqual(state, original)

    def test_operand_identity_survives_larger_containing_excerpt(self):
        state = trial([snippet("ledger", 2, "due=4"), snippet("fee", 1, "base=2"),
                       snippet("ledger", 1, "invoice=87", "due=4")],
                      [1], dict(identity=[3], checks=[1]))
        state["steps"]["trace"]["checks"] = [dict(op="sub", args=[[1,2,"4"],[2,1,"2"]], result=2)]
        body, sel = render(state)
        self.assertEqual(sel["source_ids"], [2,3])
        self.assertEqual(sel["covered_by"], {"1":3})
        self.assertEqual(body["pivots"][0]["refs"], [2])
        check, = sel["coverage"][0]["dependencies"]["checks"]
        self.assertEqual(check, dict(check_id=1, packet_id=1, inputs=[
            dict(source_id=1, packet_id=2, covered_by=3),
            dict(source_id=2, packet_id=1, covered_by=None)]))

    def test_omitted_calculations_show_which_inputs_were_sent(self):
        state = trial([snippet("ledger", 1, "base=1"+" "*9000),
                       snippet("peak", 1, "peak=3"+" "*8000)], [1], dict(checks=[1], normal=[]))
        state["steps"]["trace"]["checks"] = [dict(op="sub", args=[[2,1,"3"],[1,1,"1"]], result=2)]
        body, sel = render(state)
        self.assertEqual(body["checks"], [])
        row, = sel["coverage"]
        self.assertEqual(row["gaps"], body["gaps"])
        self.assertEqual([g["reason"] for g in row["gaps"]], ["budget", "missing"])
        check, = row["dependencies"]["checks"]
        self.assertIsNone(check["packet_id"])
        self.assertEqual([a["packet_id"] for a in check["inputs"]], [None, 1])

    def test_calculation_budget_even_if_all_inputs_fit(self):
        state = trial([snippet("metrics", 1, "base=1", "new=2")], [1],
                      dict(checks=list(range(1,8))), dict(checks=[7]))
        state["steps"]["trace"]["checks"] = [
            dict(op="sub", args=[[1,2,"2"],[1,1,"1"]], result=1) for _ in range(7)]
        body, sel = render(state)
        self.assertEqual(sel["check_ids"], [1,2,3,4,5,7])
        self.assertEqual(len(body["checks"]), 6)
        first, second = sel["coverage"]
        self.assertEqual(first["status"], "partial")
        self.assertIsNone(first["dependencies"]["checks"][5]["packet_id"])
        self.assertEqual(second["dependencies"]["checks"][0]["packet_id"], 6)
        self.assertEqual(second["status"], "declared_covered")
