"""Offline decision-label correction. No external service or user ledger."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
import shutil
import subprocess
import sys
from threading import Barrier
import unittest
from unittest.mock import patch

import test_assessment as fx
from caseweave import corrections, delivery, flow, routing
from caseweave.core import Book
from integrations.dsh.prepare import load_source


def change(i=1, previous="accept", decision="reject"):
    return dict(id=i, previous=previous, decision=decision)


class Corrections(unittest.TestCase):
    prepare = fx.Assessment.prepare
    submit = fx.Assessment.submit
    finish = fx.Assessment.finish

    def setUp(self):
        fx.Assessment.setUp(self)
        self.cfg = dict(project="p", root=str(self.root), session="chat")
        with self.b.tx() as c:
            routing.binding(c, self.cfg, self.key)

    def revised(self, directions=("refute",), choices=("accept",)):
        self.prepare()
        pivots = [dict(fx.PIVOT, claim=dict(fx.CLAIM, statement=f"Claim {i}"))
                  for i in range(1,len(directions)+1)]
        ticket = self.submit(3, dict(fx.FINAL, pivots=pivots))["ticket"]
        self.b.decide(ticket, "claude", 100)
        verdicts = [dict(fx.VERDICT, id=i, status=s) for i,s in enumerate(directions,1)]
        self.b.finish(ticket, json.dumps(dict(fx.ANSWER, verdicts=verdicts)))
        decisions = [dict(fx.TAKE, id=i, decision=s, reason="I agree with the reviewer")
                     for i,s in enumerate(choices,1)]
        return self.submit(4, dict(fx.revision(ticket), decisions=decisions))

    def correct(self, changes=None, revision=5, action="correct", cfg=None, wait=lambda: None):
        cards = []
        def respond():
            wait()
            return dict(nonce=cards[0]["nonce"], choice=action)
        return corrections.handle(self.b, cfg or self.cfg,
                                  dict(revision=revision, changes=[change()] if changes is None else changes),
                                  respond, cards.append)

    def test_all_four_directions_and_intentional_disagreement(self):
        receipt = self.revised(["refute","support","support"], ["accept","reject","accept"])
        rows = receipt["reconciliation_summary"]
        self.assertEqual([r["status"] for r in rows], ["conflict","conflict","agreement"])
        self.assertIn("接受原命题", rows[0]["next"])
        self.assertIn("否定原命题", rows[1]["next"])
        self.assertIn("caseweave_correct_decisions", flow.compact(receipt,"advance")["next"])
        result = self.correct()
        self.assertEqual([r["status"] for r in result["reconciliation_summary"]],
                         ["agreement","conflict","agreement"])
        current = flow.compact(flow.start(self.b,"p",self.issue,""), "start")
        self.assertEqual(current["decision_correction"]["changes"], [change()])
        self.assertIn("已用过一次", current["reconciliation_summary"][1]["next"])
        self.assertNotIn("caseweave_correct_decisions", current["next"])
        self.assertEqual(current["revision"], 6)
        self.assertNotIn("needs_revision", current)

    @patch("caseweave.agents.execute")
    def test_correct_existing_three_rejections_once(self, execute):
        receipt = self.revised(["refute"]*3, ["accept"]*3)
        key = receipt["ticket"]
        original = self.b.detail(self.key)
        review = self.b.detail(key)
        budget = self.b.overview()["budget"]
        self.assertNotIn("decision_correction", original["packet"]["amendment"])
        self.b = Book(self.b.home)  # already accepted, reopened by a new bridge
        changes = [change(i) for i in (1,2,3)]
        result = self.correct(changes)
        self.assertEqual(result["status"], "corrected", result)
        self.assertEqual(self.correct([change(1,"reject","accept")],6)["status"], "correction_blocked")
        saved = delivery.export(self.b.home, self.key, "p")
        self.assertEqual([r["status"] for r in saved["reconciliation"]], ["agreement"]*3)
        self.assertEqual(saved["amendment"]["decision_correction"]["changes"], changes)
        after = self.b.detail(self.key)
        expected = deepcopy(original["packet"])
        expected["revision"] += 1
        expected["amendment"]["decision_correction"] = result["decision_correction"]
        for d in expected["amendment"]["decisions"]:
            d["decision"] = "reject"
        self.assertEqual(after["packet"], expected)
        self.assertEqual(after["events"][:-1], original["events"])
        self.assertEqual(after["events"][-1]["action"], "更正原命题取舍")
        self.assertEqual(json.loads(after["events"][-1]["body"]), result["decision_correction"])
        raw = next(e for e in after["events"] if e["n"] == receipt["draft"])
        self.assertEqual(json.loads(raw["body"])["data"]["decisions"][0]["decision"], "accept")
        self.assertEqual(self.b.detail(key), review)
        self.assertEqual(self.b.overview()["budget"], budget)
        self.assertEqual(len(self.b.overview()["rows"]), 2)
        replay = load_source(self.b.home, self.key)
        self.assertNotIn("amendment", replay[1])
        self.assertEqual(replay[-1], review["prompt"])
        execute.assert_not_called()

    def test_cancel_invalid_or_stale_never_consumes_correction(self):
        self.revised()
        before = self.b.detail(self.key)
        for batch in ([], [change(0)], [change(True)], [change(2)], [change(),change()],
                      [change(previous="unresolved")], [change(decision="accept")],
                      [change(decision="agree")], [dict(change(), reason="edited")],
                      [dict(change(), refs=[1])]):
            self.assertEqual(self.correct(batch)["status"], "correction_blocked")
        self.assertEqual(self.correct(revision=4)["status"], "correction_blocked")
        for choice in ("cancel", "skip", "codex", "timeout"):
            self.assertEqual(self.correct(action=choice)["status"], "cancelled")
        cards = []
        stale = corrections.handle(self.b,self.cfg,dict(revision=5,changes=[change()]),
                                   lambda: dict(nonce="old",choice="correct"), cards.append)
        self.assertEqual(stale["status"], "cancelled")
        self.assertEqual(cards[0]["rows"], [dict(change(), claim="Claim 1", review="refute")])
        with self.assertRaises(routing.RouteError):
            self.correct(cfg=dict(self.cfg, session="other"))
        self.assertEqual(before, self.b.detail(self.key))
        self.assertEqual(self.correct()["status"], "corrected")

    def test_no_invented_evidence_and_no_free_text_reinterpretation(self):
        ticket = self.finish()
        self.assertEqual(self.correct(revision=4)["status"], "correction_blocked")
        self.submit(4, dict(fx.revision(ticket), decisions=[
            dict(fx.TAKE,decision="unresolved",refs=[],reason="I agree the claim is false")]))
        self.assertEqual(self.correct([change(previous="unresolved")])["status"], "correction_blocked")
        self.assertEqual(delivery.export(self.b.home,self.key)["reconciliation"][0]["status"], "unresolved")

    def test_concurrent_confirmations_commit_only_once(self):
        self.revised()
        barrier = Barrier(2, timeout=5)
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(lambda _:self.correct(wait=barrier.wait),range(2)))
        self.assertCountEqual([r["status"] for r in replies], ["corrected","correction_blocked"])
        self.assertEqual(sum(e["action"]=="更正原命题取舍" for e in self.b.detail(self.key)["events"]),1)

    @unittest.skipUnless(shutil.which("node"), "Native DSH plugin requires Node")
    def test_generated_patch_end_to_end(self):
        from test_dsh import PREPARE
        ticket = self.revised()["ticket"]
        host = self.base / "host"
        env = dict(os.environ, CASEWEAVE_CENTS="0", PATH=str(self.base))
        subprocess.run([sys.executable, "-I", str(PREPARE), "--all-projects", "--hard-budget",
                        "--home",str(self.b.home),"--output",str(host)], env=env,
                       capture_output=True, check=True)
        script = """
import assert from 'node:assert/strict'
import { apply } from './host/start.mjs'
const agent = { session: { id: 'new-conversation' } }
const tools = new Map()
let confirmations = 0
apply({ workingDirectory: { get: () => process.cwd() + '/work', host: () => null },
  tools: { register: tool => tools.set(tool.name, tool) },
  userQuestions: { ask: async ({questions: [q]}) => {
    confirmations++
    assert.match(q.question, /Claim 1/)
    assert.match(q.options[1].label, /确认以上全部更正/)
    return {answers:[{id:q.id,selected:[q.options[1].label]}]}
  } },
})
const run = async (op, args) => JSON.parse(await tools.get('caseweave_' + op)
  .execute(args, { agent, signal: new AbortController().signal }))
const before = await run('start_investigation', {issue:'R'})
assert.equal(before.reconciliation_summary[0].status, 'conflict')
const args = {revision:before.revision, changes:[{id:1,previous:'accept',decision:'reject'}]}
assert.equal((await run('correct_decisions',args)).status,'corrected')
assert.equal((await run('correct_decisions',args)).status,'correction_blocked')
assert.equal(confirmations,1)
const after = await run('start_investigation',{})
assert.equal(after.reconciliation_summary[0].status,'agreement')
assert.equal(after.decision_correction.changes[0].previous,'accept')
assert.equal(JSON.parse((await run('delivery',{section:'amendment'})).text).decisions[0].decision,'reject')
"""
        subprocess.run([shutil.which("node"), "--input-type=module", "-e", script],
                       cwd=self.base, env=env, check=True, timeout=30)
        self.assertEqual(len(self.b.detail(ticket)["attempts"]),1)
