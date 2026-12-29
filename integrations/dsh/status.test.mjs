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

test('zero local limit disables review without claiming either provider is out of funds', () => {
  const card = question({ offers: {}, digest: 'abc', nonce: 'zero', questions: [],
    remaining: 0, limit_cents: 0, unavailable: { codex: 'budget', claude: 'budget' },
    required_cents: { codex: 300, claude: 300 } })
  assert.match(card.data.question, /Caseweave 本地预算 · 月限额 \$0\.00 · 本月可预留 \$0\.00/)
  assert.match(card.data.question, /已停用高级复审/)
  assert.match(card.data.question, /未查询供应商账户余额/)
  assert.match(card.data.question, /Codex 已检测到客户端/)
  assert.match(card.data.question, /Claude Code 已检测到客户端/)
  assert.doesNotMatch(card.data.question, /余额不足|批准将真实调用|未找到可执行文件/)
  assert.deepEqual(card.data.options.map(x => x.label), ['结束并保留报告', '仅让 DS 继续核查'])
})

test('positive limit distinguishes local reservation shortfall, missing CLI and active offers', () => {
  const input = { digest: 'abc', nonce: 'one', questions: [], limit_cents: 800,
    remaining: 100, required_cents: { codex: 200 }, unavailable: { codex: 'budget', claude: 'missing' } }
  const blocked = question({ ...input, offers: {} }).data
  assert.match(blocked.question, /Codex 本次需预留 \$2\.00，Caseweave 本月可预留额度不足/)
  assert.match(blocked.question, /Claude Code 未找到可执行文件/)
  assert.doesNotMatch(blocked.question, /已停用|批准将真实调用|余额不足/)
  const mixed = question({ ...input, offers: { claude: { cents: 100 } }, unavailable: { codex: 'budget' },
    material_notice: '有 1 项点名材料未送审。' }).data
  assert.match(mixed.question, /有 1 项点名材料未送审。/)
  assert.match(mixed.question, /批准将真实调用一次/)
  assert.deepEqual(mixed.options.filter(x => x.label.includes('批准')).map(x => x.label),
    ['批准一次 Claude Code · CLI 默认 · 预留 $1.00'])
  const over = question({ ...input, offers: {}, remaining: -75 }).data.question
  assert.match(over, /本月可预留 \$0\.00（超出限额 \$0\.75）/)
  assert.doesNotMatch(over, /已停用/)
})

test('recovery with exhausted monthly funds preserves the prior hold but offers no retry', () => {
  const { data } = question({ digest: 'abc', nonce: 'two', questions: [], offers: {},
    previous: { engine: 'codex', number: 1, cents: 300, hint: '请求超时' },
    unavailable: { codex: 'budget', claude: 'budget' }, limit_cents: 300, remaining: 0 })
  assert.match(data.question, /保留上次预留 \$3\.00/)
  assert.match(data.question, /已保留冻结简报/)
  assert.match(data.question, /月限额 \$3\.00 · 本月可预留 \$0\.00/)
  assert.doesNotMatch(data.question, /已停用|新批准|批准将真实调用|余额不足/)
  assert.ok(data.options.every(opt => !opt.label.includes('批准')))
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

test('only the explicit over-budget option can cross a soft limit', () => {
  for (const remaining of [0, 125, -100]) {
    const card = question({ offers: {}, overrides: {
      codex: { model: 'test', cents: 300, overrun_cents: 300 - remaining },
      claude: { cents: 300, overrun_cents: 300 - remaining },
    }, soft_budget: true, remaining, limit_cents: 500, paid_cents: 200, held_cents: 300 - remaining,
    questions: [], digest: 'abc', nonce: 'nonce' })
    const { options, question: text, id } = card.data
    const decide = label => card.decision({ answers: [{ id, selected: [label] }] })
    assert.equal(decide(options[0].label), 'end')
    assert.match(text, /已对账 \$2.00 · 已预留未结算/)
    assert.match(text, /未查询供应商账户余额/)
    assert.doesNotMatch(text, /已停用|余额不足/)
    assert.equal(decide('codex'), 'skip')
    for (const [i, engine] of ['codex', 'claude'].entries()) {
      const label = options[i+2].label
      assert.match(label, /^超预算，仍批准一次/)
      assert.ok(label.includes('预计累计超出 $' + ((300 - remaining) / 100).toFixed(2)))
      assert.equal(decide(label), 'over:' + engine)
    }
  }
})

test('mixed budget offers keep regular consent and override distinct', () => {
  const { data, decision } = question({ offers: { codex: { cents: 100 } },
    overrides: { claude: { cents: 300, overrun_cents: 200 } }, soft_budget: true,
    nonce: 'n', digest: 'abc', questions: [], limit_cents: 100, remaining: 100 })
  const choose = i => decision({ answers: [{ id: data.id, selected: [data.options[i].label] }] })
  assert.equal(choose(2), 'codex')
  assert.equal(choose(3), 'over:claude')
})
