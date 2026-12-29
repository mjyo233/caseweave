"""Replay the five rejection shapes with a synthetic non-GPU case and no CLI."""
import json
import unittest

from caseweave import delivery, flow
import test_assessment as fx
import test_routing


class RevisionChain(unittest.TestCase):
    setUp = fx.Assessment.setUp
    prepare = fx.Assessment.prepare
    submit = fx.Assessment.submit
    finish = fx.Assessment.finish

    def test_repeated_patches_do_not_lose_the_original_report(self):
        ticket = self.finish()
        original = self.b.detail(ticket)
        full = dict(fx.revision(ticket), report="fairly long" * 1600,
                    gaps=[dict(gap="no comparison")], next_test=["contrast"],
                    rca=[dict(fx.INTERVAL, component="service (new label)", refs=[1])])
        first = self.submit(4, full, False)
        self.assertEqual({e["path"] for e in first["errors"]}, {"rca[0].component", "rca[0].refs"})
        self.assertEqual({e["path"] for e in first["repairs"]}, {"gaps","next_test"})
        second = self.submit(4, dict(reuse_draft=first["draft"], gaps=["uncertain"]), False)
        third = self.submit(4, dict(reuse_draft=second["draft"], decisions=[fx.TAKE]), False)
        self.assertTrue(third["pause_revision"])
        self.assertNotIn("只能复用",third["error"])
        self.submit(4, dict(reuse_draft=first["draft"], next_test=["hold fixed"]), False)
        last = self.submit(4, dict(reuse_draft=first["draft"], gaps="no result", next_test="wait"), False)
        before = self.b.db.read_bytes()
        saved = delivery.export(self.b.home, self.key)
        self.assertEqual(self.b.db.read_bytes(), before)
        self.assertEqual(len(saved["errors"]),5)
        self.assertEqual(saved["draft_id"],last["draft"])
        self.assertEqual(saved["draft"]["report"], full["report"])
        self.assertEqual(saved["validation"]["errors"],last["errors"])
        self.assertEqual(saved["status"],"reviewed_with_gaps")
        self.assertFalse(saved["draft_accepted"])
        resume = flow.compact(flow.start(self.b,"p","R",""),"start")
        self.assertEqual(resume["delivery_preview"]["draft_id"],last["draft"])
        self.assertTrue(resume["pause_revision"])
        self.assertEqual(resume["delivery_preview"]["accepted"],False)
        self.assertNotIn("evidence",resume)
        self.assertEqual(self.b.detail(ticket)["attempts"], original["attempts"])
        fixed = self.submit(4, dict(reuse_draft=last["draft"],
                                     changed_assessments=[dict(index=1,value=fx.INTERVAL)]))
        self.assertEqual(fixed["delivery_status"], "revised")
        self.assertEqual(self.b.detail(self.key)["packet"]["amendment"]["report"],full["report"])
        self.assertEqual(json.loads(flow.recover(self.b,"p","R",last["draft"],0)["raw"])["data"]["gaps"],"no result")
        self.assertEqual(self.b.detail(ticket)["prompt"],original["prompt"])
        self.assertEqual(len(self.b.detail(ticket)["attempts"]),1)

    def test_minimal_revision_and_repair_audit(self):
        self.finish()
        saved = self.submit(4, dict(gaps=["gap"], next_test="probe",decisions=[fx.TAKE],
                                    changed_assessments=[dict(index=2,value=fx.INTERVAL)]))
        amendment = saved["amendment"]
        self.assertEqual(amendment["report"],fx.FINAL["report"])
        self.assertEqual(amendment["rca"],[fx.INTERVAL,fx.INTERVAL])
        self.assertEqual(amendment["repairs"][0]["path"],"gaps")
        self.assertEqual(json.loads(amendment["gaps"]),["gap"])

    def test_empty_changes_preserve_full_replacement_and_raw_submission(self):
        ticket = self.finish()
        original = self.b.detail(ticket)
        data = dict(fx.revision(ticket), changed_assessments=[])
        self.assertNotEqual(data["rca"], fx.FINAL["rca"])
        invalid = self.submit(4, dict(data, rca=[]), False)
        self.assertEqual([e["path"] for e in invalid["errors"]], ["rca"])
        receipt = self.submit(4, data)
        self.assertEqual(receipt["delivery_status"], "revised")
        self.assertEqual(receipt["amendment"]["rca"], data["rca"])
        self.assertNotIn("changed_assessments", receipt["amendment"])
        raw = flow.recover(self.b, "p", "R", receipt["draft"], 0)["raw"]
        self.assertEqual(json.loads(raw)["data"]["changed_assessments"], [])
        self.assertEqual(self.b.detail(ticket)["prompt"], original["prompt"])
        self.assertEqual(self.b.detail(ticket)["attempts"], original["attempts"])

    def test_historical_empty_patch_rechecked_but_never_auto_accepted(self):
        ticket = self.finish()
        data = dict(fx.revision(ticket), changed_assessments=[])
        with self.b.tx() as c:
            self.b.event(c, self.key, "DSH", "原始提交", json.dumps(dict(revision=4, data=data)))
            draft = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            self.b.event(c, self.key, "Caseweave", "未验收", f"提交 {draft} · legacy conflict")
        saved = delivery.export(self.b.home, self.key)
        self.assertEqual(saved["status"], "reviewed_with_gaps")
        self.assertEqual(saved["errors"], [dict(draft_id=draft, reason="legacy conflict")])
        self.assertFalse(saved["draft_accepted"])
        self.assertEqual(saved["validation"]["errors"], [])
        self.assertIsNone(saved["amendment"])
        accepted = self.submit(4, dict(reuse_draft=draft))
        self.assertEqual(accepted["amendment"]["rca"], data["rca"])

    def test_frozen_source_error_and_independent_revision(self):
        ticket = self.finish()
        before = self.b.detail(self.key)["packet"]["sources"]
        receipt = flow.compact(self.submit(4, dict(sources=fx.OBS["sources"]), False), "advance")
        self.assertEqual({e["path"] for e in receipt["errors"]}, {"sources","gaps","next_test","decisions"})
        self.assertIn("证据已冻结", receipt["error"])
        self.assertIn("勿用 reuse_draft", receipt["recovery"])
        self.assertIn("gaps、next_test、decisions", receipt["recovery"])
        self.assertIn("sources 已冻结", receipt["next"])
        self.assertIn("整体替换只传 rca", receipt["next"])
        self.assertEqual(self.submit(4, fx.revision(ticket))["delivery_status"], "revised")
        self.assertEqual(self.b.detail(self.key)["packet"]["sources"], before)

    def test_ambiguous_edits_and_invalid_empty_types_still_rejected(self):
        data = fx.revision(self.finish())
        changes = [dict(index=1, value=fx.INTERVAL)]
        conflict = self.submit(4, dict(data, changed_assessments=changes), False)
        self.assertIn("局部替换只传 changed_assessments", conflict["error"])
        self.assertIn("勿用 reuse_draft", conflict["recovery"])
        for value in (None, False, 0, "", {}):
            bad = self.submit(4, dict(data, changed_assessments=value), False)
            self.assertIn("必须是数组", bad["error"])
            self.assertTrue(bad["pause_revision"])
            self.assertIn("停止自动提交", bad["recovery"])
        self.assertNotIn("amendment", self.b.detail(self.key)["packet"])

    def test_invalid_chains_and_forged_future_revision(self):
        future = self.submit(4,dict(gaps="early"),False)
        self.finish()
        for prior in [future["draft"],True,-1,0,2**80,self.start["investigation"]]:
            bad = self.submit(4,dict(reuse_draft=prior, next_test="test",decisions=[fx.TAKE]),False)
            self.assertFalse(bad["accepted"])
        for item in [[dict(index=0,value=fx.INTERVAL)], [dict(index=1,value=fx.INTERVAL)]*2]:
            invalid = self.submit(4,dict(changed_assessments=item),False)
            self.assertIn("不重复的原判断序号", invalid["error"])
        self.assertNotIn("amendment", self.b.detail(self.key)["packet"])

    def test_cross_issue_and_revision(self):
        draft = self.submit(0,dict(observation="report A"),False)["draft"]
        flow.start(self.b,"p","OTHER","Other?")
        wrong = flow.advance(self.b,"p","OTHER",0,dict(reuse_draft=draft,note="bad"))
        self.assertFalse(wrong["accepted"])
        self.submit(0,fx.OBS)
        self.submit(1,dict(reuse_draft=draft),False)


class DeliveryBridge(unittest.TestCase):
    setUp = test_routing.MultiProject.setUp
    prepare = test_routing.MultiProject.prepare
    open = test_routing.MultiProject.open
    close = staticmethod(test_routing.MultiProject.close)
    call = test_routing.MultiProject.call
    finish = test_routing.MultiProject.finish

    def test_scoped_read_and_pagination(self):
        ticket = self.finish(self.a,"session")
        self.book.decide(ticket,"codex",100)
        self.book.finish(ticket,"response")
        report = "x"*8000+"public tail"
        self.call(self.a,"session","advance",revision=4,data=dict(report=report))
        before = self.book.db.read_bytes()
        first = self.call(self.a,"session","delivery",section="draft")
        self.assertFalse(first["draft_accepted"])
        self.assertEqual(first["next_offset"],8000)
        end = self.call(self.a,"session","delivery",section="draft",offset=8000)
        self.assertEqual(json.loads(first["text"]+end["text"])["report"],report)
        self.assertEqual(self.call(self.a,"session","status")["delivery_status"],"reviewed_with_gaps")
        self.assertIn("validation",self.call(self.a,"session","delivery")["available"])
        self.assertEqual(self.call(self.b,"session","delivery")["status"],"session_mismatch")
        self.assertEqual(self.call(self.a,"other","delivery")["status"],"unbound_session")
        self.assertEqual(self.book.db.read_bytes(),before)
