// DSH Host plugin. No Caseweave database, model client, external process or network.
import { randomBytes } from 'node:crypto'
import { setTimeout as wait } from 'node:timers/promises'

export const name = 'caseweave-review-demo'
export const inject = ['tools', 'userQuestions']

const choices = [
  '批准模拟 Codex 复审',
  '批准模拟 Claude Code 复审',
  '跳过复审',
]
const questionId = 'caseweave_demo_engine'
const stop = status => JSON.stringify({
  simulation: true, status, engine: null, action: '本次未复审。告知用户并停止，勿重试。',
})

export function apply(ctx) {
  const active = new WeakSet()
  ctx.tools.register({
    name: 'caseweave_review_demo',
    host: 'independent',
    description: '仅当用户明确要求 Caseweave 模拟复审或调用 caseweave_review_demo 时调用一次。'
      + '由用户在聊天卡片选择。无需先提问，禁止代选或重试。不得用于真实案件。'
      + '返回后在当前对话报告模拟状态、所选客户端、原样回执码和建议。无回执时不要编造。',
    parameters: {
      type: 'object', additionalProperties: false,
      properties: {
        slow: { type: 'boolean', description: '仅当用户要求超过60秒的慢速测试时设为 true（模拟等待65秒）。' },
      },
    },
    timeoutMs: 240_000,
    output: {
      schema: { type: 'string' },
      render: (_args, value) => [{ type: 'text', text: value }],
    },
    async execute(args, { agent, signal }) {
      if (!agent || !signal || signal.aborted) return stop('unavailable')
      if (!args || typeof args !== 'object' || Array.isArray(args)
        || Object.keys(args).some(k => k !== 'slow')
        || ('slow' in args && typeof args.slow !== 'boolean')) return stop('invalid_arguments')
      if (active.has(agent)) return stop('busy')
      active.add(agent)
      const delay = args.slow ? 65_000 : 1500
      try {
        const response = await ctx.userQuestions.ask({
          agent, signal, timeoutMs: 120_000,
          questions: [{
            id: questionId, header: 'Caseweave 模拟',
            question: '仅模拟复审，不调用外部模型。样例：两个事件时间相近，能否认定为同一请求？'
              + ' 选择后等待 ' + delay / 1000 + ' 秒。',
            multiSelect: false,
            options: choices.map(label => ({ label })),
          }],
        })
        if (signal.aborted) return stop('cancelled')
        const answers = response?.answers
        if (!Array.isArray(answers) || answers.length !== 1) return stop('skipped')
        const a = answers[0]
        if (a?.id !== questionId || a.custom != null ||
            !Array.isArray(a.selected) || a.selected.length !== 1) return stop('skipped')
        const index = choices.indexOf(a.selected[0])
        if (index !== 0 && index !== 1) return stop('skipped')
        await wait(delay, undefined, { signal })
        if (signal.aborted) return stop('cancelled')
        return JSON.stringify({
          simulation: true, status: 'completed',
          engine: index === 0 ? 'Codex' : 'Claude Code',
          receipt: 'CW-' + randomBytes(5).toString('hex'),
          answer: '仅凭时间接近不能认定为同一请求。',
          followup: index === 0 ? '请核对两端请求 ID。' : '请核对时钟偏移和请求序号是否回绕。',
        })
      } catch (error) {
        if (signal.aborted || error?.code === 'ASK_ABORTED') return stop('cancelled')
        return stop(error?.code === 'ASK_TIMED_OUT' ? 'timeout' : 'unavailable')
      } finally {
        active.delete(agent)
      }
    },
  })
}
