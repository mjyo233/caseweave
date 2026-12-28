"""Exercise DSH delta receipts without a running Host or model credentials."""
import json
import unittest

from caseweave import flow
from caseweave.core import Book
import test_flow as fixtures
from test_flow import OBS, TRACE, CHALLENGE, FINAL


class CompactReceipts(unittest.TestCase):
    setUp = fixtures.FlowTests.setUp
    submit = fixtures.FlowTests.submit

    def resume(self):
        return flow.compact(flow.start(Book(self.b.home), "p", "A", ""), "start")

    def test_delta_ids_and_math(self):
        first = flow.compact(self.submit(0, OBS), "advance")
        self.assertEqual([r["id"] for r in first["evidence"]], [1, 2])
        self.assertNotIn("observe", first)
        self.assertIn("assumptions", first["next"])
        self.assertIn("字符串", first["next"])
        duplicate = flow.compact(self.submit(1, dict(sources=OBS["sources"])), "advance")
        self.assertNotIn("evidence", duplicate)
        self.assertEqual(duplicate["evidence_count"], 2)
        submitted = self.submit(2, dict(TRACE, derivation="long" * 2000))
        trace = flow.compact(submitted, "advance")
        self.assertEqual(trace["check_results"], ["15.5"])
        self.assertNotIn("trace", trace)
        restored = self.resume()
        self.assertEqual(restored["phase"], "challenge")
        self.assertEqual(restored["trace"]["check_results"], trace["check_results"])
        self.assertEqual(restored["drafts"]["trace"], trace["draft"])

    def test_resume_after_rejected_draft(self):
        self.submit(0, OBS)
        bad = flow.compact(self.submit(1, dict(TRACE, assumptions=["wrong"])), "advance")
        self.assertFalse(bad["accepted"])
        self.assertIn("assumptions", bad["error"])
        self.assertNotIn("observe", bad)
        recovered = self.resume()
        self.assertEqual(recovered["revision"], 1)
        self.assertEqual(recovered["pending_draft"], bad["draft"])
        self.assertIn("caseweave_recover_draft", recovered["next"])
        ok = self.submit(1, dict(reuse_draft=bad["draft"], assumptions="fixed"))
        self.assertTrue(ok["accepted"])
        self.assertNotIn("pending_draft", self.resume())
        self.submit(1, dict(note="stale"))
        self.assertNotIn("pending_draft", self.resume())

    def test_review_resume_and_final_delivery(self):
        for i, data in enumerate((OBS, TRACE, CHALLENGE)):
            self.submit(i, data)
        full = self.submit(3, dict(FINAL, report="long investigation " * 400))
        receipt = flow.compact(full, "advance")
        self.assertNotIn("synthesis", receipt)
        self.assertLess(len(flow.dump(receipt)), len(flow.dump(full)) // 2)
        ticket = receipt["ticket"]
        self.b.decide(ticket, "codex", 300)
        self.assertEqual(self.resume()["review"]["status"], "running")
        response = dict(answer="incomplete", followups=[], verdicts=[
            dict(id=1, status="refute", refs=[1], reason="see output")])
        self.b.finish(ticket, "```json\n" + json.dumps(response) + "\n```")
        restored = self.resume()
        self.assertEqual(restored["review"]["answer"], "incomplete")
        self.assertNotIn("reply", restored["review"])
        self.assertEqual(restored["questions"], FINAL["pivots"])
        self.assertEqual(restored["synthesis"]["rca"], FINAL["rca"])
        self.assertEqual(restored["review"]["verdicts"][0]["local_refs"], [1])
        self.assertTrue(restored["needs_revision"])
        self.assertEqual(restored["ticket"], ticket)
        self.assertNotIn("trace", restored)
        revised = "revised " * 900
        data = dict(ticket=ticket, report=revised, rca=FINAL["rca"], gaps="need clock",
                    next_test="compare", decisions=[
                        dict(id=1, decision="accept", refs=[1], reason="checked")])
        ack = flow.compact(self.submit(4, data), "advance")
        self.assertTrue(ack["accepted"])
        self.assertNotIn("review", ack)
        self.assertTrue(ack["amendment"]["truncated"])
        self.assertIn("简报", ack["next"])
        self.assertEqual(self.b.detail(ack["investigation"])["packet"]["amendment"]["report"], revised)
        self.assertNotIn("needs_revision", self.resume())
        self.assertEqual(self.b.overview()["budget"]["held"], 300)

    def test_stop_and_recover_are_not_lost(self):
        ack = flow.compact(self.submit(0, {"stop": "data missing"}), "advance")
        self.assertIsNone(ack["ticket"])
        self.assertEqual(self.resume()["stop"], "data missing")
        saved = flow.recover(self.b, "p", "A", ack["draft"], 0)
        self.assertEqual(flow.compact(saved, "recover"), saved)
