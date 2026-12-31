import assert from 'node:assert/strict'
import test from 'node:test'
import { register } from './live.mjs'

function harness(fallback = false) {
  const events = {}, tools = new Map(), writes = []
  const agent = { session: { id:'test' } }
  let check
  const ctx = {
    workingDirectory: {get: () => process.cwd(), host: () => null},
    on: (event, fn) => { events[event] = fn },
    tools: {
      register: t => tools.set(t.name, t),
      guard: fallback ? undefined : fn => { check = fn },
    },
  }
  register(ctx, {multi:true}, () => ({
    send: data => writes.push(data),
    read: async () => ({investigation:'A', phase:'observe'}),
    close() {},
  }))
  const step = (text, source='user', step=1) => events['agent/pre-step']({
    agent, step, messages: text ? [{source:{kind:source},content:[{type:'text',text}]}] : [],
  }, async () => ({kind:'enter'}))
  const start = (args = {}) => tools.get('caseweave_start_investigation').execute(
    args, {agent,signal:new AbortController().signal})
  return { step, start, writes, events, agent, guard: (name, viewer=agent) => check({name,agent:viewer}) }
}

test('explicit multilingual requests gate tools until preflight and preserve omitted names', async () => {
  const h = harness()
  for (const [request, expected] of [
    ['请使用 Caseweave 调查 a.md 和 b.txt 中的问题。', ['a.md','b.txt']],
    ['请用 Caseweave 仅本地调查 a.log、b.log，找出异常。', ['a.log','b.log']],
    ['Use Caseweave to investigate "log files/current" and evidence/', ['log files/current','evidence/']],
    ['用 Caseweave 排查 `试验 日志.txt` 与 @sdk', ['试验 日志.txt','@sdk']],
    ['请用 Caseweave 调查日志里这次超时', []],
    ['请用 Caseweave 调查“黑屏”原因', []],
    ['用 Caseweave 调查 one.md和two.txt', ['one.md','two.txt']],
  ]) {
    await h.step(request)
    await h.step('', 'user', 2)
    assert.match(h.guard('shell'), /caseweave_start_investigation/)
    assert.ok(h.guard('read_file'))
    assert.ok(h.guard('caseweave_review'))
    assert.equal(h.guard('shell', {session:{id:'other'}}), undefined)
    assert.equal(h.guard('caseweave_start_investigation'), undefined)
    await h.start({materials:['more']})
    assert.deepEqual(h.writes.at(-1).args.materials, [...expected, 'more'])
    assert.equal(h.guard('shell'), undefined)
  }
})

test('ordinary tasks, negative prompts, injected text and a new turn are unaffected', async () => {
  const h = harness()
  for (const msg of ['不要用 Caseweave 调查 X', '解释 Caseweave 调查流程', '请查看文件', '恢复工单 A']) {
    await h.step(msg)
    assert.equal(h.guard('bash'), undefined)
  }
  await h.step('请用 Caseweave 调查 X', 'agent-instructions')
  assert.equal(h.guard('bash'), undefined)
  await h.step('请用 Caseweave 调查超时')
  assert.ok(h.guard('bash'))
  await h.step('正常请求')
  assert.equal(h.guard('bash'), undefined)
  assert.equal(h.writes.length, 0)
})

test('older host waterfall denies only gated calls and never grants permission', async () => {
  const h = harness(true)
  const check = () => h.events['tools/pre-execute']({agent:h.agent,name:'shell'}, () => ({kind:'ask'}))
  assert.equal((await check()).kind,'ask')
  await h.step('用 Caseweave 调查 X')
  assert.equal((await check()).kind,'deny')
  await h.start()
  assert.equal((await check()).kind,'ask')
})
