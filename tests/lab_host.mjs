// No DSH account. Only the host, user interactions and model responses are simulated.
import assert from 'node:assert/strict'
import { pathToFileURL } from 'node:url'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const { apply } = await import(pathToFileURL(resolve('host/start.mjs')))
const { steps, revision, mode } = JSON.parse(readFileSync(0, 'utf8'))
const root = resolve('lab/IVI-8421')
let cwd = root
let agent = {session: {id: 'initial'}}
const tools = new Map()
let conflict = false
const cards = []
const ctx = {
  workingDirectory: {get: () => cwd, host: () => null},
  tools: {
    register: tool => tools.set(tool.name, tool),
    get: key => tools.get(key),
    getAll: () => conflict ? [{name: 'caseweave_review_demo'}] : [...tools.values()],
  },
  userQuestions: {ask: async ({questions: [q]}) => {
    const labels = q.options.map(o => o.label)
    cards.push(q.id)
    if (mode === 'timeout') throw Object.assign(new Error(), {code: 'ASK_TIMED_OUT'})
    if (mode === 'switch-root') cwd = resolve('lab')
    if (mode === 'no-budget') {
      if (labels.some(x => /批准/.test(x))) cards.push('unexpected-offer')
      return {answers: []}
    }
    const pattern = mode === 'local' ? /仅让 DS/ : mode === 'end' ? /结束并/
      : ['quota','invalid'].includes(mode) && cards.length === 2 ? /稍后继续/
      : mode === 'claude' ? /批准一次 Claude Code/ : /批准一次 Codex/
    return {answers: [{id: mode === 'stale' ? 'expired' : q.id, selected: [labels.find(x => pattern.test(x))]}]}
  }},
}
apply(ctx)
const call = async (name, args = {}) => JSON.parse(await tools.get('caseweave_' + name)
  .execute(args, {agent, signal: new AbortController().signal}))
const start = args => call('start_investigation', args)
const advance = (revision, data) => call('advance_investigation', {revision, data})
const issue = 'lab-case'
assert.equal((await call('status')).binding, 'unbound')
conflict = true
assert.equal((await start({issue, question: 'Test'})).status, 'tool_conflict')
conflict = false
cwd = resolve('lab')
assert.equal((await start({issue, question: 'Test'})).status, 'unregistered_workspace')
cwd = root
assert.equal((await start({issue, question:'Test', materials:['missing.txt']})).status, 'missing_material')
const initial = await start({issue, question:'Changed output?', materials:['ISSUE.md']})
assert.equal(initial.phase, 'observe')
for (let i = 0; i < steps.length; i++) {
  // Lose a receipt at each stage, reconnect in another chat and recover only by explicit issue.
  agent = {session: {id: 'resume-' + i}}
  assert.equal((await start()).status, 'unbound_session')
  const restored = await start({issue})
  assert.equal(restored.investigation, initial.investigation)
  assert.equal(restored.revision, i)
  if (i === 0) {
    assert.equal((await advance(i, {report: 'orphan-draft'})).accepted, false)
    assert.match(JSON.stringify(await call('recover_draft')), /orphan-draft/)
  }
  const receipt = await advance(i, steps[i])
  assert.equal(receipt.accepted, true, JSON.stringify(receipt).slice(0, 450))
}
const frozen = await start()
assert.ok(frozen.ticket)
assert.equal((await call('review', {engine:'codex'})).status, 'invalid_arguments')
const review = await call('review')
const expected = {'no-budget':'skip', timeout:'timeout', stale:'skip', local:'continue',
  end:'end', 'switch-root':'cancelled', quota:'failed', invalid:'failed'}[mode] ?? 'done'
assert.equal(review.status, expected, JSON.stringify(review))
assert.equal(cards.length, ['quota','invalid'].includes(mode) ? 2 : 1)
assert.equal(new Set(cards).size, cards.length)
cwd = root
if (['quota','invalid'].includes(mode)) {
  assert.equal(review.decision, 'later')
  assert.equal(review.failure, mode === 'quota' ? 'quota' : 'invalid_output')
}
if (expected === 'done') {
  // Drop the result after the billable step. A new agent must see the same answer without re-dispatch.
  agent = {session: {id:'post-review'}}
  assert.equal((await start({issue})).ticket, frozen.ticket)
  assert.equal((await call('review')).answer, review.answer)
  assert.equal(cards.length, 1)
  if (mode === 'volume') {
    const first = await call('delivery', {section:'report'})
    assert.equal(first.next_offset, 8000)
    const next = await call('delivery', {section:'report', offset:first.next_offset})
    assert.equal(first.text + next.text, steps[3].report)
    assert.equal(next.next_offset, null)
    assert.equal((await call('delivery', {section:'facts', number:1})).number, 1)
    assert.equal((await call('delivery', {section:'reconciliation', number:3})).number, 3)
  }
  const data = {...revision, ticket:frozen.ticket}
  if (mode === 'gaps') {
    for (let i = 0; i < 2; i++) {
      assert.equal((await advance(4, {...data, rca:[]})).accepted, false)
    }
    assert.equal((await start()).pause_revision, true)
    assert.equal((await call('delivery')).status, 'reviewed_with_gaps')
  } else {
    const result = await advance(4, data)
    assert.equal(result.accepted, true, JSON.stringify(result))
    assert.equal((await call('delivery')).status, 'revised')
    assert.equal((await start()).revision, 5)
  }
}
