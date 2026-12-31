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
const commands = new Map(), hooks = new Map()
let guard
const ctx = {
  inject: (deps, mount) => {
    assert.deepEqual(deps, ['commands'])
    mount({ commands:{register:c => commands.set(c.name,c)} })
  },
  on: (name, listener) => hooks.set(name, listener),
  workingDirectory: {get: () => cwd, host: () => null},
  tools: {
    guard: fn => { guard = fn },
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
const result = (rawInput = '', viewer = agent) => commands.get('cw-result').handler({
  agent:viewer, signal:new AbortController().signal, rawInput,
})
const prompt = async text => hooks.get('agent/pre-step')({
  agent, step:1, messages:[{source:{kind:'user'},content:[{type:'text', text}]}],
}, async () => ({kind:'enter'}))
assert.equal(tools.has('caseweave_cw-result'),false)
assert.equal((await result()).kind,'error')
await prompt('请使用 Caseweave 调查 ISSUE.md 和 absent-input.txt 中描述的问题。若指定材料不存在，请停止。')
assert.ok(guard({agent, name:'shell'}))
const failed = await start({issue,question:'Check?',materials:['ISSUE.md']})
assert.equal(failed.status,'missing_material')
assert.match(failed.action, /absent-input/)
assert.ok(guard({agent,name:'read_file'}))
assert.equal((await call('status')).binding,'unbound')
await prompt('普通对话')
assert.equal(guard({agent,name:'shell'}),undefined)
assert.equal((await call('status')).binding, 'unbound')
conflict = true
assert.equal((await start({issue, question: 'Test'})).status, 'tool_conflict')
conflict = false
cwd = resolve('lab')
assert.equal((await start({issue, question: 'Test'})).status, 'unregistered_workspace')
cwd = root
assert.equal((await start({issue, question:'Test', materials:['missing.txt']})).status, 'missing_material')
await prompt('请用 Caseweave 调查 ISSUE.md 中的问题。')
const initial = await start({issue, question:'Changed output?', materials:['ISSUE.md']})
assert.equal(initial.phase, 'observe')
assert.equal(guard({agent,name:'shell'}),undefined)
assert.equal((await result()).kind,'error')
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
  assert.match((await result()).text, /无已验收修订/)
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

const snapshot = () => readFileSync('state/cases.sqlite3')
const original = snapshot()
const view = await result()
assert.equal(view.kind,'success',view.text)
assert.match(view.text,/原调查已保存/)
if (expected === 'done') assert.match(view.text, mode === 'gaps' ? /未验收草稿/ : /原调查已保存 · 已验收修订/)
if (mode === 'volume') {
  assert.match(view.text,/下一页/)
  assert.match((await result(' - 2')).text,/第 2\//)
}
const other = {session:{id:'new-session'}}
assert.equal((await result('',other)).kind,'error')
assert.equal((await result(issue,other)).kind,'success')
assert.equal((await result('',other)).kind,'error')
assert.equal((await result('not-found',other)).kind,'error')
assert.equal((await result(' - 99999')).kind,'error')
cwd = resolve('lab')
assert.equal((await result(issue,other)).kind,'error')
assert.deepEqual(snapshot(),original)
