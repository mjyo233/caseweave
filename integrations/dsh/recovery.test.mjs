import test from 'node:test'
import assert from 'node:assert/strict'
import { register } from './live.mjs'

async function run({ pick = '切换并批准一次 Codex', patch = {}, over = false, stale, moved, third } = {}) {
  const agent = { session: { id: 'original' } }
  const writes = [], questions = []
  const offer = { model: 'test', cents: 300 }
  const preview = { status: 'preview', ticket: 'a'.repeat(32), digest: '1234', nonce: 'one',
    project: 'a', issue: 'X', evidence: 3, chars: 456, checks: 1, questions: ['Q1'],
    remaining: 600, offers: { claude: offer, codex: offer } }
  if (over) Object.assign(preview, { remaining: 0, limit_cents: 0, soft_budget: true,
    offers: {}, overrides: { claude: { ...offer, overrun_cents: 300 } } })
  const recovery = { ...preview, nonce: 'two', remaining: 300,
    previous: { engine: 'claude', number: 1, cents: 300, hint: '额度不足' }, ...patch }
  const messages = [preview, recovery, third ? recovery : { status: 'done', answer: 'OK' }]
  let tool
  register({
    workingDirectory: { get: () => process.cwd(), host: () => false },
    tools: { register: spec => { if (spec.name === 'caseweave_review') tool = spec } },
    userQuestions: { ask: async ({ questions: [q] }) => {
      questions.push(q)
      const second = questions.length === 2
      const label = q.options.find(x => x.label.startsWith(second ? pick : over ? '超预算，仍批准一次 Claude Code' : '批准一次 Claude Code')).label
      if (second && moved) agent.session.id = 'other'
      return { answers: [{ id: second && stale ? questions[0].id : q.id, selected: [label] }] }
    } },
  }, { multi: true }, () => ({
    send(x) { writes.push(x) }, async read() { return messages.shift() }, close() {},
  }))
  const output = await tool.execute({}, { agent, signal: new AbortController().signal })
  return { questions, writes, result: JSON.parse(output) }
}

test('a second native approval switches clients and returns the same-turn response', async () => {
  const { questions, writes, result } = await run()
  assert.deepEqual(writes.slice(1), [{ choice: 'claude', nonce: 'one' }, { choice: 'codex', nonce: 'two' }])
  assert.equal(result.answer, 'OK')
  assert.match(questions[1].question, /额度不足/)
  assert.match(questions[1].question, /保留上次预留 \$3.00/)
  assert.match(questions[1].options[0].label, /稍后继续/)
})

test('defer, retry, DS only and finish are distinct actions', async () => {
  for (const [pick, choice] of [['稍后继续', 'later'], ['重试并批准一次 Claude', 'claude'],
    ['仅让 DS', 'continue'], ['结束', 'end']]) {
    assert.deepEqual((await run({ pick })).writes[2], { choice, nonce: 'two' })
  }
})

test('stale answer and session change never approve the fallback', async () => {
  assert.equal((await run({ stale: true })).writes[2].choice, 'skip')
  assert.equal((await run({ moved: true })).writes[2].choice, 'cancel')
})

test('a recovery preview must match this ticket and must have its own nonce', async () => {
  for (const patch of [{ ticket: 'b'.repeat(32) }, { digest: 'other' }, { nonce: 'one' },
    { previous: null }, { project: 'b' }]) {
    const r = await run({ patch })
    assert.equal(r.result.status, 'invalid_recovery')
    assert.equal(r.questions.length, 1)
  }
  const r = await run({ third: true })
  assert.equal(r.result.status, 'invalid_recovery')
  assert.equal(r.questions.length, 2)
})

test('an override never carries over to the next attempt', async () => {
  const patch = { remaining: -300, overrides: { codex: { cents: 300, overrun_cents: 600 } } }
  const pick = '超预算，仍批准一次 Codex'
  for (const [stale, expected] of [[false, 'over:codex'], [true, 'skip']]) {
    const { writes } = await run({ over: true, pick, patch, stale })
    assert.deepEqual(writes.slice(1), [{ choice: 'over:claude', nonce: 'one' }, { choice: expected, nonce: 'two' }])
  }
})
