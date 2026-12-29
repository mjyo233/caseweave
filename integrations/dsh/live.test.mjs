import test from 'node:test'
import assert from 'node:assert/strict'
import { register } from './live.mjs'

const ticket = 'a'.repeat(32)
function setup(answer, config = { workspace: process.cwd() }) {
  const writes = []
  const agent = { session: {} }
  const ctl = new AbortController()
  const state = { agent, cwd: process.cwd(), remote: false, ctl, writes }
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
  register(ctx, config, () => ({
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

test('one plugin routes the native investigation tools by trusted session and current directory', async () => {
  const tools = new Map()
  const writes = []
  const wd = { get: s => s.cwd, host: () => null }
  const ctx = { tools: { register: spec => tools.set(spec.name, spec) }, workingDirectory: wd }
  register(ctx, { multi: true }, () => ({
    send(data) { writes.push(data) },
    async read() { return { phase: 'observe' } },
    close() {},
  }))
  assert.equal(tools.size, 7)
  const run = async (name, args, cwd = process.cwd(), id = 'alpha') => JSON.parse(
    await tools.get('caseweave_' + name).execute(args, {
      agent: { session: { id, cwd } }, signal: new AbortController().signal,
    }))
  await run('start_investigation', { issue: 'A', question: 'why?' })
  await run('advance_investigation', { revision: 0, data: { note: 'observed' } })
  await run('delivery', { section: 'draft' })
  await run('recover_draft', {}, '/', 'beta')
  await run('review', {}, '/', 'beta')
  assert.deepEqual(writes.map(w => [w.op, w.session, w.workspace]), [
    ['start', 'alpha', process.cwd()], ['advance', 'alpha', process.cwd()],
    ['delivery', 'alpha', process.cwd()], ['recover', 'beta', '/'], ['review', 'beta', '/'],
  ])
  for (const key of ['session', 'workspace', 'project', 'engine', 'approved', '__proto__']) {
    assert.equal((await run('start_investigation', { [key]: 'other' })).status, 'invalid_arguments')
  }
  assert.equal(writes.length, 5)
})

test('a session switch during approval cancels even at the same root', async () => {
  const s = setup((select, state) => { state.agent.session.id = 'different'; return [select(2)] })
  assert.equal((await s.run()).status, 'cancelled')
  assert.equal(s.writes[1].choice, 'cancel')
})

test('pinned replay explains which folder to open without touching the bridge', async () => {
  const s = setup(assert.fail, { replay: true, workspace: process.cwd() })
  s.cwd = '/'
  const result = await s.run()
  assert.equal(result.status, 'wrong_workspace')
  assert.ok(result.action.includes(process.cwd()))
  assert.equal(s.writes.length, 0)
})

test('multi-project start rejects remote and linked workspaces before dispatch', async t => {
  const fs = await import('node:fs')
  const base = fs.mkdtempSync(process.cwd() + '/.test-host-')
  t.after(() => fs.rmSync(base, { recursive: true, force: true }))
  const alias = base + '/alias'
  fs.symlinkSync(process.cwd(), alias, 'dir')
  let start
  const session = { id: 'chat' }
  let remote = false
  let path = alias
  register({ workingDirectory: { get: () => path, host: () => remote },
    tools: { register: tool => { if (tool.name === 'caseweave_start_investigation') start = tool } },
  }, { multi: true }, assert.fail)
  const run = async () => JSON.parse(await start.execute({ issue: 'A', question: 'check' },
    { agent: { session }, signal: new AbortController().signal }))
  assert.equal((await run()).status, 'wrong_workspace')
  remote = true
  path = process.cwd()
  assert.equal((await run()).status, 'wrong_workspace')
})

test('decision corrections require a separate, current native answer', async () => {
  const args = { revision: 5, changes: [{ id: 1, previous: 'accept', decision: 'reject' }] }
  for (const mode of ['correct', 'cancel', 'custom', 'stale', 'moved', 'timeout']) {
    const agent = { session: { id: 'one' } }
    let tool, question
    const writes = []
    register({
      workingDirectory: { get: () => process.cwd(), host: () => null },
      tools: { register(t) { if (t.name === 'caseweave_correct_decisions') tool = t } },
      userQuestions: { async ask({ questions: [q] }) {
        question = q
        if (mode === 'moved') agent.session.id = 'two'
        if (mode === 'timeout') throw Object.assign(Error(), { code: 'ASK_TIMED_OUT' })
        return { answers: [{ id: mode === 'stale' ? 'old' : q.id, selected: [q.options[mode === 'cancel' ? 0 : 1].label],
          ...(mode === 'custom' ? { custom: 'correct' } : {}) }] }
      } },
    }, { multi: true }, () => ({
      send(x) { writes.push(x) },
      async read() {
        return writes.length === 1 ? { status: 'correction_preview', nonce: 'fresh', project: 'a', issue: 'A',
          revision: 5, ticket, rows: [{ ...args.changes[0], claim: 'original proposition', review: 'refute' }] }
          : { status: 'finished' }
      },
      close() {},
    }))
    const run = async data => JSON.parse(await tool.execute(data, { agent, signal: new AbortController().signal }))
    assert.equal((await run({ ...args, approved: true })).status, 'invalid_arguments')
    assert.equal((await run(args)).status, mode === 'moved' ? 'cancelled' : 'finished')
    assert.match(question.question, /成立 \(accept\) → 不成立 \(reject\)/)
    assert.match(question.question, /original proposition/)
    assert.match(question.options[0].label, /取消/)
    assert.equal(writes.length, 2)
    assert.equal(writes[0].op, 'correct')
    assert.equal(writes[1].choice === 'correct', mode === 'correct')
    assert.equal(writes[1].nonce, 'fresh')
  }
})
