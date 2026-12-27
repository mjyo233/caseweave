import test from 'node:test'
import assert from 'node:assert/strict'
import { apply, inject } from './index.mjs'

function setup(answer) {
  let tool
  const agent = {}
  const controller = new AbortController()
  const exec = { agent, signal: controller.signal }
  apply({
    tools: { register(definition) { tool = definition } },
    userQuestions: { ask: async request => {
      assert.equal(request.agent, agent)
      assert.equal(request.signal, exec.signal)
      assert.equal(request.timeoutMs, 120000)
      const q = request.questions[0]
      assert.equal(q.multiSelect, false)
      return { answers: await answer(q) }
    } },
  })
  assert.deepEqual(inject, ['tools', 'userQuestions'])
  assert.equal(tool.name, 'caseweave_review_demo')
  const call = async (args = {}, context = exec) => {
    const value = await tool.execute(args, context)
    const blocks = tool.output.render(args, value)
    assert.deepEqual(blocks, [{type: 'text', text: value}])
    return JSON.parse(blocks[0].text)
  }
  return { controller, call, tool, exec }
}

const select = (q, i) => ({ id: q.id, selected: [q.options[i].label] })

test('both choices render independent model-visible receipts', async () => {
  const results = await Promise.all([0, 1].map(i => setup(q => [select(q,i)]).call()))
  assert.notEqual(results[0].receipt, results[1].receipt)
  for (const [i,r] of results.entries()) {
    assert.equal(r.engine, ['Codex','Claude Code'][i])
    assert.equal(r.simulation, true)
    assert.equal(r.status, 'completed')
    assert.match(r.receipt, /^CW-[a-f0-9]{10}$/)
    assert.ok(r.answer && r.followup)
  }
})

test('skip, free text, unknown, duplicate, empty and mismatched answers fail closed', async () => {
  for (const answer of [
    q => [select(q,2)], () => [], q => [{id:q.id,selected:[]}],
    q => [{...select(q,0),custom:'confirm'}],
    q => [{...select(q,0),id:'wrong'}],
    q => [select(q,0),select(q,1)],
    q => [{id:q.id,selected:['other']}],
    q => [{id:q.id,selected:q.options.map(o=>o.label)}],
  ]) {
    const r = await setup(answer).call()
    assert.equal(r.status,'skipped')
    assert.equal(r.engine,null)
    assert.ok(!r.receipt)
  }
})

test('no model-controlled approval, no agentless interaction', async () => {
  let count = 0
  const {call,exec} = setup(() => { count++; return [] })
  for (const args of [{engine:'codex'}, {approved:true}, {slow:1}, null]) {
    assert.equal((await call(args)).status, 'invalid_arguments')
  }
  assert.equal((await call({}, { signal:exec.signal })).status,'unavailable')
  assert.equal(count,0)
})

test('timeout and missing answerer never produce an approval', async () => {
  for (const code of ['NO_PROVIDER','ASK_TIMED_OUT','ASK_ABORTED']) {
    const r = await setup(() => { throw {code} }).call()
    assert.equal(r.status, {NO_PROVIDER:'unavailable',ASK_TIMED_OUT:'timeout',ASK_ABORTED:'cancelled'}[code])
    assert.ok(!r.receipt)
  }
})

test('same agent cannot open two simultaneous dialogs; lock releases', async () => {
  let release
  const {call} = setup(() => new Promise(resolve => {release = resolve}))
  const first = call()
  assert.equal((await call()).status,'busy')
  release([])
  assert.equal((await first).status,'skipped')
  const next = call()
  release([])
  assert.equal((await next).status,'skipped')
})

test('slow path propagates cancellation after approval', async () => {
  const {call,controller,tool} = setup(q => {
    assert.match(q.question,/65 秒/)
    return [select(q,1)]
  })
  assert.ok(tool.timeoutMs > 120000+65000)
  const pending = call({slow:true})
  await new Promise(resolve => setImmediate(resolve))
  controller.abort()
  assert.equal((await pending).status,'cancelled')
})
