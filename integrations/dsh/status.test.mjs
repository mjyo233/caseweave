import assert from 'node:assert/strict'
import test from 'node:test'
import { hostVersion, question, register } from './live.mjs'

function fixture(options = {}) {
  const tools = new Map()
  const writes = []
  const agent = { session: { id: 'chat' } }
  const ctx = {
    workingDirectory: { get: () => process.cwd(), host: () => null },
    tools: {
      get: name => tools.get(name),
      register: spec => tools.set(spec.name, spec),
      getAll: viewer => {
        assert.equal(viewer, agent)
        return [...tools.values(), ...(options.legacy || []).map(name => ({ name }))]
      },
    },
  }
  const config = { version: hostVersion, multi: true, ...options.config }
  register(ctx, config, () => ({
    send(data) { writes.push(data) },
    async read() {
      if (options.error) throw Error('private path or secret')
      return options.reply ?? { status: 'ok', version: hostVersion }
    },
    close() {},
  }))
  const run = async (name, args = {}) => JSON.parse(await tools.get('caseweave_' + name)
    .execute(args, { agent, signal: new AbortController().signal }))
  return { ctx, tools, writes, run }
}

test('native status asks the local bridge only with trusted scope', async () => {
  const { run, writes } = fixture()
  assert.equal((await run('status', { workspace: 'other' })).status, 'invalid_arguments')
  assert.deepEqual(await run('status'), {
    status: 'ok', version: hostVersion, host_version: hostVersion, tool_check: 'clear',
  })
  assert.deepEqual(writes, [{ op: 'status', args: {}, session: 'chat', workspace: process.cwd() }])
})

test('new investigation supports explicit paths; resume can request history', async () => {
  const { run, writes } = fixture()
  const start = args => run('start_investigation', args)
  for (const materials of [[], [''], ['   '], [12], 'ISSUE.md', Array(25).fill('p')]) {
    assert.equal((await start({ materials })).status, 'invalid_arguments')
  }
  assert.equal((await start({ detail: 'false' })).status, 'invalid_arguments')
  const args = { issue: 'T1', question: 'why', materials: ['ISSUE.md', 'log files/中文'] }
  await start(args)
  await start({ detail: true })
  assert.deepEqual(writes.map(m => m.args), [args, { detail: true }])
})

test('detect stale plugin or registry before writing to a bridge; no project names exposed', async () => {
  for (const name of ['mcp__cw_private__advance_investigation', 'caseweave_review_demo']) {
    const { run, writes } = fixture({ legacy: [name] })
    for (const tool of ['start_investigation', 'review', 'status']) {
      const reply = await run(tool)
      assert.equal(reply.status, 'tool_conflict')
      assert.ok(!reply.action.includes('private'))
    }
    assert.equal(writes.length, 0)
  }
  const { ctx, run } = fixture()
  assert.throws(() => register(ctx, { multi: true }), /重复/)
  ctx.tools.getAll = () => { throw Error('private') }
  assert.equal((await run('review')).status, 'registry_error')
  delete ctx.tools.getAll
  assert.equal((await run('status')).tool_check, 'unknown')
})

test('legacy single-project mode still permits its companion investigation MCP', async () => {
  const { run, writes } = fixture({ legacy: ['mcp__cw_project__start_investigation'],
    config: { multi: false, workspace: process.cwd() } })
  await run('review')
  assert.deepEqual(writes, [{}])
})

test('bridge mismatch and transport failures are actionable without emitting stderr', async () => {
  const stale = fixture({ config: { version: '0.4.1' } })
  assert.equal((await stale.run('status')).status, 'version_mismatch')
  assert.equal(stale.writes.length, 0)
  assert.equal((await fixture({ reply: { version: '0.4.1' } }).run('status')).status, 'version_mismatch')
  const offline = await fixture({ error: true }).run('status')
  assert.equal(offline.status, 'unavailable')
  assert.match(offline.action, /doctor/)
  assert.ok(!JSON.stringify(offline).includes('secret'))
})

test('approval separates accumulated hold from available funds and conveys no shell privileges', () => {
  const card = question({ offers: {}, digest: 'abc', nonce: 'one', questions: [],
    remaining: 775, unsettled_cents: 600 })
  assert.match(card.data.question, /累计未结算预留 \$6.00/)
  assert.match(card.data.question, /本月可预留 \$7.75/)
  assert.match(card.data.question, /不授权 Shell/)
})

test('a late-bound DSH tool registry still receives tool contributions', () => {
  const registered = []
  const tools = {
    get() { throw Object.assign(Error(), { code: 'TOOL_REGISTRY_UNAVAILABLE' }) },
    register(tool) { registered.push(tool.name) },
  }
  register({ tools }, { multi: true })
  assert.ok(registered.includes('caseweave_status'))
})

test('delivery can request a single local fact or pivot without selecting a ticket', async () => {
  const { run, writes } = fixture()
  for (const section of ['facts', 'reconciliation']) {
    await run('delivery', { section, number: 2 })
    assert.deepEqual(writes.at(-1).args, { section, number: 2 })
  }
  for (const args of [{ section: 'facts', number: true }, { section: 'review', number: 1 },
    { section: 'facts', ticket: 'a'.repeat(32) }, { section: 'reconciliation', number: 0 }]) {
    assert.equal((await run('delivery', args)).status, 'invalid_arguments')
  }
  assert.equal(writes.length, 2)
})
