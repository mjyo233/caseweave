import test from 'node:test'
import assert from 'node:assert/strict'
import { register } from './live.mjs'

const ticket = 'a'.repeat(32)
function setup(answer) {
  const writes = []
  const agent = { session: {} }
  const ctl = new AbortController()
  const state = { cwd: process.cwd(), remote: false, ctl, writes }
  const ctx = {
    workingDirectory: { get: () => state.cwd, host: () => state.remote },
    tools: { register: spec => { state.tool = spec } },
    userQuestions: { ask: async ({ questions: [q] }) => {
      const selected = index => ({ id: q.id, selected: [q.options[index].label] })
      return { answers: await answer(selected, state, q) }
    } },
  }
  const offer = { model: 'test', cents: 125 }
  const preview = { status: 'preview', nonce: 'test', ticket, digest: 'abc', offers: { codex: offer, claude: offer },
    project: 'project', issue: 'issue', evidence: 4, checks: 2, chars: 777, questions: ['Why?'], remaining: 225 }
  register(ctx, { workspace: process.cwd() }, () => ({
    send(data) { writes.push(data) },
    async read() { return writes.length === 1 ? preview : { status: writes[1].choice, answer: 'response' } },
    close() { state.closed = true },
  }))
  state.run = async (args = {}) => JSON.parse(await state.tool.execute(args, { agent, signal: ctl.signal }))
  return state
}

test('single native selection returns same-turn result and receipt', async () => {
  for (const [i, engine] of ['end', 'continue', 'codex', 'claude'].entries()) {
    const state = setup((select, _, q) => {
      assert.ok(q.question.includes(ticket))
      assert.ok(q.options[2].label.includes('$1.25'))
      assert.ok(q.options[3].label.includes('Claude Code'))
      return [select(i)]
    })
    const result = await state.run({ ticket })
    assert.deepEqual(state.writes, [{ ticket }, { nonce: 'test', choice: engine }])
    assert.equal(result.answer, 'response')
    assert.ok(state.closed)
  }
})

test('model cannot choose or override Host configuration', async () => {
  const s = setup(assert.fail)
  for (const arg of [{ approved: true }, { engine: 'claude' }, { ticket: '../' }, { command: 'sh' }, { ticket: [ticket] }]) {
    assert.equal((await s.run(arg)).status, 'invalid_arguments')
  }
  s.remote = true
  assert.equal((await s.run()).status, 'wrong_workspace')
  assert.equal(s.writes.length, 0)
})

test('unknown, custom, stale, multiple or missing answers never authorize', async () => {
  for (const answer of [() => [], x => [x(2), x(3)], x => [{ ...x(2), custom: 'yes' }],
    x => [{ ...x(2), id: 'old' }], x => [{ ...x(2), selected: ['Codex'] }],
    x => [{ ...x(3), selected: [...x(2).selected, ...x(3).selected] }]]) {
    assert.equal((await setup(answer).run()).status, 'skip')
  }
})

test('abort, project change, timeout, or missing question UI fail closed', async () => {
  for (const answer of [
    (x, s) => { s.ctl.abort(); return [x(2)] },
    (x, s) => { s.cwd = '/'; return [x(3)] },
    () => { throw Error('unavailable') },
    () => { throw Object.assign(Error(), { code: 'ASK_TIMED_OUT' }) },
  ]) {
    const s = setup(answer)
    await s.run()
    assert.ok(['timeout', 'cancel'].includes(s.writes[1].choice))
  }
})

test('only one open card per agent', async () => {
  const s = setup(async (select, state) => {
    assert.equal((await state.run()).status, 'busy')
    return [select(2)]
  })
  assert.equal((await s.run()).status, 'codex')
  assert.equal(s.writes.length, 2)
})
