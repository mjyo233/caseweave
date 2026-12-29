"""Named inputs are independent of the dependencies a model chose to declare."""
from copy import deepcopy
import json
import unittest

from caseweave import delivery, dsh, flow, routing
from test_flow import OBS, TRACE, CHALLENGE, FINAL
import test_materials as fixtures
from test_selection import packet, render, snippet


class NamedMaterials(unittest.TestCase):
    setUp = fixtures.Materials.setUp
    start = fixtures.Materials.start

    def complete(self, initial):
        (self.workspace/"trial.csv").write_text("time=0x10\ntime=0.5\n")
        pivot = dict(FINAL["pivots"][0], dependencies=dict(identity=[1], checks=[1]))
        for i, data in enumerate((OBS, TRACE, CHALLENGE, dict(FINAL, pivots=[pivot]))):
            cfg = routing.context(self.book, self.cfg, dict(session="chat", workspace=str(self.workspace),
                                                            op="advance", args={}))
            result = routing.investigation(self.book, cfg, "advance", dict(revision=i, data=data))
            self.assertTrue(result["accepted"], result)
            self.assertEqual(result["investigation"], initial["investigation"])
            if i == 2:
                self.assertIn("未全部记录为证据", result["next"])
                self.assertIn("pivots[].refs", result["next"])
        return flow.compact(result, "advance")

    def test_named_request_survives_full_pivot_coverage_and_replay(self):
        name = "ISSUE.md"
        path = self.workspace/name
        path.write_text("never automatically send this")
        first = self.start("请调查 ISSUE.md 中的问题")
        rows = [dict(path=name, status="unrecorded")]
        self.assertEqual(flow.compact(first, "start")["material_coverage"], rows)
        self.assertEqual(first["evidence"], [])
        path.unlink()
        self.assertEqual(self.start("")["material_coverage"], rows)
        receipt = self.complete(first)
        self.assertEqual(receipt["material_coverage"], rows)
        self.assertIn("未取证", receipt["next"])
        ticket = receipt["ticket"]
        review = self.book.detail(ticket)
        selection = review["packet"]["selection"]
        self.assertEqual(selection["coverage"][0]["status"], "declared_covered")
        self.assertNotIn("never automatically", review["prompt"])
        self.assertIn('"material_gaps"', review["prompt"])
        self.assertEqual(selection["material_coverage"], rows)
        self.assertEqual(self.start("", materials=["trial.csv"])["material_coverage"], rows)
        self.assertEqual(delivery.export(self.book.home, first["investigation"])["material_coverage"], rows)
        with self.book.tx() as c:
            card = dsh.inspect(self.book, c, self.book.get(c,ticket),
                               dict(project="alpha",root=str(self.workspace)))
        self.assertIn("1 项未取证", card["material_notice"])
        self.assertFalse(self.book.detail(ticket)["attempts"])

    def test_active_additions_are_deduplicated_and_no_directory_enumeration(self):
        (self.workspace/"spec").mkdir()
        (self.workspace/"spec-old").mkdir()
        for name in ["spec/a.txt", "spec-old/a.txt", "notes.md"]:
            (self.workspace/name).write_text("sample text")
        initial = self.start(materials=["spec", "spec/", "spec/a.txt"])
        added = self.start("", materials=["notes.md", "spec/a.txt"])
        self.assertEqual(initial["revision"], added["revision"])
        self.assertEqual([r["path"] for r in added["material_coverage"]], ["spec/", "spec/a.txt", "notes.md"])
        for i, name in enumerate(("spec-old/a.txt", "spec/a.txt")):
            ack = flow.advance(self.book, "alpha", "test", i, dict(
                sources=[dict(file=name, start=1, end=1, anchor="sample")]))
            self.assertTrue(ack["accepted"])
            expected = "recorded" if i else "unrecorded"
            self.assertEqual([r["status"] for r in ack["material_coverage"]],
                             [expected, expected, "unrecorded"])

    def test_receipts_distinguish_not_selected_from_never_collected(self):
        state = packet([snippet("spec/a",1,"required"),
                        snippet("hidden",1,"do not send")], [1], {"normal":[1]})
        state.update(selection_version=3, requested_materials=["spec/", "hidden", "absent"])
        original = deepcopy(state)
        payload, meta = render(state)
        self.assertEqual([r["status"] for r in meta["material_coverage"]], ["sent","unsent","unrecorded"])
        self.assertEqual(payload["material_gaps"], dict(unrecorded=1, unsent=1))
        self.assertNotIn("hidden", json.dumps(payload))
        self.assertNotIn("absent", json.dumps(payload))
        self.assertEqual(original, state)
        state["steps"]["synthesis"]["pivots"][0]["refs"].append(2)
        state["requested_materials"].remove("absent")
        payload, meta = render(state)
        self.assertNotIn("material_gaps", payload)
        self.assertTrue(all(row["status"] == "sent" for row in meta["material_coverage"]))

    def test_legacy_resume_survives_removed_local_input(self):
        old = flow.start(self.book, "alpha", "test", "Older investigation")
        resumed = self.start("", materials=["removed.txt"])
        self.assertEqual(old["investigation"], resumed["investigation"])
        self.assertNotIn("material_coverage", resumed)

    def test_cap_across_repeated_preflight_is_atomic(self):
        self.start()
        names = [f"part{i}" for i in range(25)]
        for name in names:
            (self.workspace/name).write_text("text")
        registered = self.start("", materials=names[:24])
        with self.assertRaisesRegex(ValueError, "24"):
            self.start("", materials=names[-1:])
        self.assertEqual(self.start("")["material_coverage"], registered["material_coverage"])
