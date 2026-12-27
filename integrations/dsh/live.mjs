// Trusted DSH Host plugin. Only a ticket, never an engine or consent, comes from the model.
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { realpathSync } from 'node:fs'

export const name = 'caseweave-live'
export const inject = ['tools', 'userQuestions', 'workingDirectory']
const stop = status => JSON.stringify({ status, action: '停止，不重试。若已提交批准请先核对账本。' })
const usd = n => '$' + (n / 100).toFixed(2)

export function question(card) {
  const choices = new Map([['结束并保留报告', 'end'], ['仅让 DS 继续核查', 'continue']])
  const missing = []
  for (const [key, label] of [['codex', 'Codex'], ['claude', 'Claude Code']]) {
    const offer = card.offers[key]
    if (offer) choices.set(`批准一次 ${label} · ${offer.model || 'CLI 默认'} · 预留 ${usd(offer.cents)}`, key)
    else missing.push(label)
  }
  const text = [
    `${card.project} / ${card.issue} · ${card.ticket}`,
    `仅发送冻结简报，${card.evidence} 段原文、${card.checks} 项计算、${card.chars} 字符 · SHA256 ${card.digest.slice(0, 12)}`,
    `本月可预留 ${usd(card.remaining)}，实际费用需核对。批准将真实调用一次。`,
    ...(missing.length ? [missing.join(' / ') + ' 不可用或余额不足。'] : []),
    ...card.questions.map((q, i) => `材料 Q${i + 1} · ${q}`),
  ].join('\n')
  const id = 'cw_' + card.nonce
  return {
    data: { id, header: 'Caseweave D2', question: text, multiSelect: false,
      options: [...choices.keys()].map(label => ({ label })) },
    decision(response) {
      const rows = response?.answers
      const a = Array.isArray(rows) && rows.length === 1 && rows[0]
      if (a?.id !== id || a.custom != null || !Array.isArray(a.selected) || a.selected.length !== 1) return 'skip'
      return choices.get(a.selected[0]) ?? 'skip'
    },
  }
}

function channel(config) {
  const child = spawn(config.command, config.args, {
    shell: false, windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'],
  })
  const lines = createInterface({ input: child.stdout })
  const iterator = lines[Symbol.asyncIterator]()
  child.on('error', () => lines.close())
  child.stdin.on('error', () => lines.close())
  return {
    send(data) { child.stdin.write(JSON.stringify(data) + '\n') },
    async read(ms) {
      let timer
      try {
        const line = await Promise.race([iterator.next(), new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error('timeout')), ms)
        })])
        return JSON.parse(line.value)
      } finally { clearTimeout(timer) }
    },
    close() { child.stdin.end() }, // Never kill an approved CLI or release its reservation.
  }
}

export function register(ctx, config, connect = channel) {
  const active = new WeakSet()
  const matches = agent => {
    try {
      const wd = ctx.workingDirectory
      return !wd.host(agent.session) && realpathSync.native(wd.get(agent.session)) === realpathSync.native(config.workspace)
    } catch { return false }
  }
  ctx.tools.register({
    name: 'caseweave_review', host: 'independent', timeoutMs: 1_200_000,
    description: 'Caseweave 新调查生成 D2 时或用户要求复审时，传完整 ticket 调用一次，独立测试票可省略。'
      + '用户只要本地结论时不调用。必须等用户在卡片选择，不代选、不重试。按返回状态汇总，复审意见仅供核验。',
    parameters: { type: 'object', additionalProperties: false,
      properties: { ticket: { type: 'string', pattern: '^[a-f0-9]{32}$' } } },
    output: { schema: { type: 'string' }, render: (_args, value) => [{ type: 'text', text: value }] },
    async execute(args, { agent, signal }) {
      if (!args || typeof args !== 'object' || Array.isArray(args) || Object.keys(args).some(k => k !== 'ticket')
          || ('ticket' in args && (typeof args.ticket !== 'string' || !/^[a-f0-9]{32}$/.test(args.ticket)))) return stop('invalid_arguments')
      if (!agent || !signal || signal.aborted || !matches(agent)) return stop('wrong_workspace')
      if (active.has(agent)) return stop('busy')
      active.add(agent)
      let bridge
      try {
        bridge = connect(config)
        bridge.send(args)
        const card = await bridge.read(30_000)
        if (signal.aborted || !matches(agent)) return stop('cancelled')
        if (card.status !== 'preview') return JSON.stringify(card)
        const q = question(card)
        let choice
        try {
          choice = q.decision(await ctx.userQuestions.ask({ agent, signal, timeoutMs: 180_000, questions: [q.data] }))
        } catch (err) {
          choice = err?.code === 'ASK_TIMED_OUT' ? 'timeout' : 'cancel'
        }
        if (signal.aborted || !matches(agent)) choice = 'cancel'
        bridge.send({ nonce: card.nonce, choice })
        const receipt = await bridge.read(960_000)
        if (signal.aborted || !matches(agent)) return stop('cancelled')
        return JSON.stringify(receipt)
      } catch { return stop('unavailable') }
      finally { bridge?.close(); active.delete(agent) }
    },
  })
}
