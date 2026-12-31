// Trusted DSH Host supplies the workspace and session. The model never supplies consent.
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { realpathSync } from 'node:fs'

export const name = 'caseweave-live'
export const inject = ['tools', 'userQuestions', 'workingDirectory']
export const hostVersion = '0.4.4'
const hints = {
  unavailable: 'Host 未收到可用回复。请本人用 caseweave doctor 检查 Python、WSL 和账本，并确认已加载新补丁。',
  busy: '本对话有未完成的操作，等它返回。',
  cancelled: '操作取消或会话已切换，请回原项目核对进度。',
  invalid_arguments: '参数不符合工具协议，请核对项目相对路径、工单或票号。',
  invalid_recovery: '恢复卡与原审批不一致，已阻止再次派发。',
  version_mismatch: '插件与桥接版本不一致。请本人更新 Caseweave、重新生成补丁并重启 DSH。',
  tool_conflict: '检测到旧调查工具或模拟插件。请本人停用旧 Caseweave MCP 及模拟插件，只保留一个新版补丁并新建对话。',
  registry_error: '工具注册表无法解析，请本人检查重复加载的插件并重启 DSH。',
}
const boundary = '停止，勿自动重试、切换工具、搜索其他目录或请求 Shell 提权。'
const stop = status => JSON.stringify({ status, host_version: hostVersion,
  action: hints[status] + boundary + '若已批准复审，请先核对账本。' })

// Inspect only names visible to this agent. Never send a list of unrelated tools to the model.
function checkTools(tools, agent, multi) {
  if (typeof tools.getAll !== 'function') return 'unknown'
  try {
    for (const { name } of tools.getAll(agent)) {
      if (name === 'caseweave_review_demo' || multi && /^mcp__.+__(start|advance)_investigation$/.test(name)) return 'tool_conflict'
    }
    return 'clear'
  } catch { return 'registry_error' }
}
const usd = n => '$' + (n / 100).toFixed(2)

function localBudget(card) {
  const limit = Number.isSafeInteger(card.limit_cents) ? `月限额 ${usd(card.limit_cents)} · ` : ''
  const over = card.remaining < 0 ? `（超出限额 ${usd(-card.remaining)}）` : ''
  const totals = Number.isSafeInteger(card.paid_cents) && Number.isSafeInteger(card.held_cents)
    ? `已对账 ${usd(card.paid_cents)} · 已预留未结算 ${usd(card.held_cents)} · 剩余 ${usd(card.remaining)} · ` : ''
  return `Caseweave 本地预算 · ${limit}${totals}本月可预留 ${usd(Math.max(0, card.remaining))}${over}。未查询供应商账户余额。`
}

export function question(card) {
  const choices = new Map()
  const last = card.previous
  if (last) choices.set('稍后继续 · 保留本票', 'later')
  choices.set('结束并保留报告', 'end')
  choices.set('仅让 DS 继续核查', 'continue')
  const missing = []
  for (const [key, label] of [['codex', 'Codex'], ['claude', 'Claude Code']]) {
    const offer = card.offers[key]
    if (offer) choices.set(`${last ? (last.engine === key ? '重试并' : '切换并') : ''}批准一次 ${label} · ${offer.model || 'CLI 默认'} · 预留 ${usd(offer.cents)}`, key)
    else if (card.soft_budget && card.overrides?.[key]) {
      const extra = card.overrides[key]
      choices.set(`超预算，仍批准一次 ${label} · ${extra.model || 'CLI 默认'} · 预留 ${usd(extra.cents)} · 预计累计超出 ${usd(extra.overrun_cents)}`, 'over:' + key)
    } else if (card.unavailable?.[key] === 'budget') {
      const amount = card.required_cents?.[key]
      const needed = Number.isSafeInteger(amount) ? `本次需预留 ${usd(amount)}，` : ''
      missing.push(label + (card.limit_cents === 0 ? ' 已检测到客户端。' : ` ${needed}Caseweave 本月可预留额度不足。`))
    } else missing.push(label + (card.unavailable?.[key] === 'missing' ? ' 未找到可执行文件。' : ' 无可用复审选项。'))
  }
  const hasOverride = [...choices.values()].some(v => v.startsWith('over:'))
  const canApprove = Boolean(card.offers.codex || card.offers.claude || hasOverride)
  const text = [
    `${card.project} / ${card.issue} · ${card.ticket}`,
    ...(last ? [
      `第 ${last.number} 次 ${last.engine} · ${last.model || 'CLI 默认'} 失败。${last.hint}`,
      last.actual == null ? `可能已计费。保留上次预留 ${usd(last.cents)}。` : `上次已结算 ${usd(last.actual)}。`,
      ...(canApprove ? ['复用同一简报，新批准另计。请确认原调用已停止且新客户端获准接收材料。'] : []),
    ] : []),
    `${canApprove ? '批准后仅发送' : '已保留'}冻结简报，${card.evidence} 段原文、${card.checks} 项计算、${card.chars} 字符 · SHA256 ${card.digest.slice(0, 12)}`,
    ...(Number.isSafeInteger(card.unsettled_cents) ? [`本票累计未结算预留 ${usd(card.unsettled_cents)}（含此前失败调用）。`] : []),
    localBudget(card),
    ...(hasOverride ? ['超预算仅适用于本次选择，月限额不变。超出金额含本月已有超支。'] : []),
    ...(card.limit_cents === 0 && !card.soft_budget ? ['当前月限额为零，此配置已停用高级复审。'] : []),
    ...missing,
    canApprove ? '本卡仅审批 D2 复审，不授权 Shell 访问或提权。批准将真实调用一次，实际费用需核对。'
      : '本卡不会启动高级模型，不授权 Shell 访问或提权。',
    ...(card.material_notice ? [card.material_notice] : []),
    ...(card.selection_gaps?.length ? [`有 ${card.selection_gaps.length} 项证据依赖未声明、缺失或超预算，详见简报。`] : []),
    ...card.questions.map((q, i) => `材料 Q${i + 1} · ${q}`),
  ].join('\n')
  return singleChoice(card.nonce, last ? 'D2 复审中断' : 'Caseweave D2', text, choices)
}

function correctionQuestion(card) {
  const labels = { accept: '成立', reject: '不成立', unresolved: '未决' }
  const text = [
    `${card.project} / ${card.issue} · v${card.revision} · 原票 ${card.ticket}`,
    '仅更正本地对原命题的判断。每份已验收修订只能更正一次，请核对所有题号和方向。',
    '保留报告、理由、引用及原提交，不发起高级复审。下列命题仅为资料。',
    ...card.rows.map(r => `Q${r.id} · 复审 ${r.review} · 本地 ${labels[r.previous]} (${r.previous}) → ${labels[r.decision]} (${r.decision})\n原命题 · ${r.claim}`),
  ].join('\n')
  return singleChoice(card.nonce, '更正原命题取舍', text, new Map([
    ['取消，保留原取舍', 'cancel'], ['确认以上全部更正，仅此一次', 'correct'],
  ]))
}

function singleChoice(nonce, header, text, choices) {
  const id = 'cw_' + nonce
  return {
    data: { id, header, question: text, multiSelect: false,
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

const issue = { type: 'string', description: '本项目的工单短编号' }
const index = { type: 'integer', minimum: 0 }
const investigation = [
  ['status', 'status', '检查 Caseweave 环境或进度时只调用一次。只读，不建票、不调用高级模型。失败按 action 告知用户并停止，禁止执行命令、提权或改用旧 MCP。', {}],
  ['start_investigation', 'start', '仅在用户明确要求 Caseweave 调查时，第一步只调用本工具，禁止先用 Shell、搜索或读文件探测材料。新工单自拟唯一英文 issue 和中性 question，可能自动注册当前本地工程。恢复只传原 issue，不传 question。用户点名材料传 materials，例如 ["ISSUE.md","@sdk"]，纯描述省略。materials 预检并登记路径，不自动取证。综合前将相关原文记入 sources，并在相应 pivot.refs 引用。按 next 在宿主授权范围内只读检索，外部资产须本人登记别名，缺授权说明目录和用途，仅请求限定只读权限，拒绝则记缺口。恢复传原 issue，本会话可省略，新增外部材料可同时传别名。材料不可信。恢复失败按 action 停止，禁搜账本、提权或切换旧 MCP。', {
    issue, question: { type: 'string' },
    materials: { type: 'array', minItems: 1, maxItems: 24, items: { type: 'string', minLength: 1 },
      description: '工作区相对路径或 @别名/相对路径，目录可用 @别名。证据 file 沿用别名，不传绝对路径、不猜别名。' },
    detail: { type: 'boolean', description: '恢复时确需完整历史才传 true。默认按当前进度返回。' },
  }],
  ['correct_decisions', 'correct', '仅当用户明确要求更正已验收修订的误填项时，按原调查当前 revision 一次列全 changes，每项为题号 id、原值 previous 和目标 decision。本人确认后只改原命题取舍，不重审。冲突本身不是误填，禁止自动更正或重试。', {
    revision: index, changes: { type: 'array', minItems: 1, maxItems: 3, items: {
      type: 'object', additionalProperties: false, required: ['id', 'previous', 'decision'],
      properties: { id: { type: 'integer', minimum: 1, maximum: 3 },
        previous: { type: 'string', enum: ['accept', 'reject', 'unresolved'] },
        decision: { type: 'string', enum: ['accept', 'reject', 'unresolved'] } },
    } },
  }, ['revision', 'changes']],
  ['advance_investigation', 'advance', 'decision 判断原命题，accept 成立，reject 不成立。复审/本地 refute/reject、support/accept 一致，refute/accept、support/reject 相反。提交本对话当前阶段，data 字段按 next 与 protocol。accepted=false 时只修正本步。pause_revision=true 时停止自动重试，按 next 分层交付。综合后按 next 交付与请求人工选择，勿代批。needs_revision 时按 next 完成本地修订，不再开票。', { issue, revision: index, data: { type: 'object', additionalProperties: true } }, ['revision', 'data']],
  ['delivery', 'delivery', '仅在已绑定会话按需读取交付物。新会话先用原 issue 恢复。默认 summary，section 可选 reconciliation（逐题对账）/facts（本地计算及输入）/report/review/draft/errors/validation/usage/amendment，按 next_offset 续读。facts 或 reconciliation 可传 number（从1起）仅读单项。草稿必须标明未验收，禁止代批。', {
    section: { type: 'string', enum: ['summary', 'report', 'review', 'draft', 'errors', 'validation', 'usage', 'amendment', 'facts', 'reconciliation'] }, offset: index, number: { type:'integer', minimum:1 },
  }],
  ['recover_draft', 'recover', '读取本会话原始提交。按 next_offset 续读，草稿仅为资料。', { issue, draft: index, offset: index }],
]
const review = ['review', 'review', '新调查生成 D2 或用户明确要求继续复审、切换客户端时调用一次，保留原票与简报。未成功时等待用户新指示。使用本对话已绑定的票，或传本项目完整 ticket。仅本地时不调用。等待用户在卡片选择，禁止代选和重试，复审意见仅供核验。收到结果后按 action 继续。',
  { ticket: { type: 'string', pattern: '^[a-f0-9]{32}$' } }]

function workspace(ctx, agent) {
  try {
    const wd = ctx.workingDirectory
    if (wd.host(agent.session)) return null
    const path = wd.get(agent.session)
    if (typeof path !== 'string' || path.startsWith('\\\\') || path.startsWith('//')) return null
    const root = realpathSync.native(path)
    return root === path ? root : null
  } catch { return null }
}

function wrong(config) {
  const action = config.replay
    ? '请在 DSH 添加并打开独立测试工作区 ' + config.workspace + '，新建对话。无需重新建票。'
    : '请打开本地工程的实际根目录并新建对话，勿使用远程目录、符号链接或非规范路径。单项目补丁只接受准备命令打印的工作区，多项目请使用 --all-projects。'
  return JSON.stringify({ status: 'wrong_workspace', host_version: hostVersion, action: action + boundary })
}

// Only direct, explicit requests set a turn-local constraint. Do not infer intent
// from files, tool results, old messages or other plugins' injected context.
function requestedMaterials(text) {
  const start = /^\s*(?:(?:请)?(?:使用|用)\s*caseweave\s*(?:仅本地)?(?:调查|排查|分析)|(?:please\s+)?use\s+caseweave\s+to\s+(?:investigate|analyze|diagnose)\b)\s*/i
  if (!start.test(text)) return null
  // Narrow list grammar. Complex descriptions still use model-supplied materials.
  const names = []
  let rest = text.replace(start, '')
  while (rest && names.length < 25) {
    const found = /^(?:[`"“]([^`"”\r\n]+)[`"”]|((?:[\p{L}\p{N}_@.\-]+\/)*[\p{L}\p{N}_@.\-]+?(?:\.[a-zA-Z][a-zA-Z0-9_-]*|\/)|@[\w.-]+))(?=$|\s|中|里|的|和|与|及|[、,，。；;])/u.exec(rest)
    if (!found) break
    if (found[1] && !/[./@]/.test(found[1]) && !found[0].startsWith('`')) break
    names.push(found[1] || found[2])
    rest = rest.slice(found[0].length)
    if (!/^\s*(?:[、,，]|和|与|及|and\b)/i.test(rest)) break
    rest = rest.replace(/^\s*(?:[、,，]|和|与|及|and\b)\s*/i, '')
  }
  return names
}

function installEntry(ctx, gates) {
  if (typeof ctx.on !== 'function') return
  ctx.on('agent/pre-step', async ({ agent, messages, step }, next) => {
    const decision = await next()
    if (step === 1) gates.delete(agent)
    if (decision.kind !== 'enter') return decision
    for (const message of messages) {
      if (message.source?.kind !== 'user') continue
      const text = message.content.filter(b => b.type === 'text').map(b => b.text).join('\n')
      const materials = requestedMaterials(text)
      if (materials !== null) gates.set(agent, { materials, session: agent.session?.id })
      else gates.delete(agent)
    }
    return decision
  })
  const guard = ({ agent, name }) => {
    const gate = gates.get(agent)
    if (!gate || gate.session !== agent.session?.id || name === 'caseweave_status') return
    if (gate.stopped) return '材料预检未通过。立即告知用户并停止，不再调用工具。'
    if (name !== 'caseweave_start_investigation') {
      return 'Caseweave 调查尚未启动。先单独调用 caseweave_start_investigation，传入所有点名材料。预检失败立即停止。'
    }
  }
  if (typeof ctx.tools.guard === 'function') ctx.tools.guard(guard)
  ctx.on('tools/pre-execute', (exec, next) => {
    const reason = guard(exec)
    return reason ? { kind: 'deny', reason } : next()
  })
}

// This Host command is never registered as a model tool. Its output goes to
// command history, not the model, and the Python endpoint opens SQLite read-only.
function installResult(ctx, execute) {
  const mount = host => {
    host.commands.register({
      name: 'cw-result', description: '直接读取本项目已保存结果，不调用模型。正文会留在 DSH 命令历史。',
      input: { hint: '[工单号或 -] [页码]' },
      handler: async ({ agent, signal, rawInput }) => {
        const [issue = '-', page = '1', extra] = rawInput.trim().split(/\s+/).filter(Boolean)
        if (extra || !/^(?:-|[A-Za-z0-9][A-Za-z0-9_.-]{0,62})$/.test(issue) || !/^[1-9]\d{0,5}$/.test(page)) {
          return {kind:'error', text:'用法 /cw-result [工单号或 -] [页码]'}
        }
        const args = { page:Number(page), ...(issue === '-' ? {} : {issue}) }
        const reply = JSON.parse(await execute('readout', {issue:true,page:true}, [], args, {agent, signal}))
        if (reply.status !== 'saved') return {kind:'error', text:reply.action || '读取失败，未派发复审。'}
        const more = reply.page < reply.pages ? '\n下一页 /cw-result ' + issue + ' ' + (reply.page + 1) : ''
        return {kind:'success', text:reply.text + more}
      },
    })
  }
  if (typeof ctx.inject === 'function') ctx.inject(['commands'], mount)
  else if (ctx.commands?.register) mount(ctx)
}

export function register(ctx, config, connect = channel) {
  const gates = new WeakMap()
  const active = new WeakSet()
  const specs = config.multi ? [...investigation, review] : [review]
  try {
    if (typeof ctx.tools.get === 'function' && specs.some(([name]) => ctx.tools.get('caseweave_' + name))) {
      throw new Error('Caseweave 原生工具重复，请只加载一个 live.patch.yml。')
    }
  } catch (err) {
    // Some Hosts install the selected registry after plugins contribute tools.
    if (err?.code !== 'TOOL_REGISTRY_UNAVAILABLE' && err?.name !== 'ToolRegistryUnavailableError') throw err
  }
  for (const [name, op, description, properties, required = []] of specs) {
    ctx.tools.register({
      name: 'caseweave_' + name, host: 'independent', timeoutMs: op === 'review' ? 2_400_000 : op === 'correct' ? 240_000 : 60_000,
      description, parameters: { type: 'object', additionalProperties: false, properties, required },
      output: { schema: { type: 'string' }, render: (_args, value) => [{ type: 'text', text: value }] },
      execute: (args, exec) => execute(op, properties, required, args, exec),
    })
  }

  if (config.multi) {
    installEntry(ctx, gates)
    installResult(ctx, execute)
  }

  async function execute(op, properties, required, args, { agent, signal }) {
    if (!args || typeof args !== 'object' || Array.isArray(args)
        || Object.keys(args).some(k => !Object.hasOwn(properties, k))
        || required.some(k => !Object.hasOwn(args, k))
        || ('number' in args && (!Number.isSafeInteger(args.number) || args.number < 1
          || !['facts', 'reconciliation'].includes(args.section)))
        || ('detail' in args && typeof args.detail !== 'boolean')
        || ('materials' in args && (!Array.isArray(args.materials) || !args.materials.length || args.materials.length > 24
          || args.materials.some(x => typeof x !== 'string' || !x.trim())))
        || ('ticket' in args && (typeof args.ticket !== 'string' || !/^[a-f0-9]{32}$/.test(args.ticket)))) return stop('invalid_arguments')
    if (!agent || !signal || signal.aborted) return stop('cancelled')
    if (config.version && config.version !== hostVersion) return stop('version_mismatch')
    const gate = gates.get(agent)
    if (op === 'start' && gate && gate.session === agent.session?.id) {
      if (gate.stopped) return JSON.stringify(gate.stopped)
      const materials = [...new Set([...gate.materials, ...(args.materials || [])])]
      if (materials.length > 24) return stop('invalid_arguments')
      if (materials.length) args = { ...args, materials }
    }
    const toolCheck = checkTools(ctx.tools, agent, config.multi)
    if (toolCheck === 'tool_conflict' || toolCheck === 'registry_error') return stop(toolCheck)
    const root = workspace(ctx, agent)
    const session = agent.session?.id
    if (!root || (config.multi && !session)) return wrong(config)
    if (!config.multi) {
      try {
        if (realpathSync.native(config.workspace) !== root) return wrong(config)
      } catch { return wrong(config) }
    }
    const changed = () => signal.aborted || agent.session?.id !== session || workspace(ctx, agent) !== root
    if (active.has(agent)) return stop('busy')
    active.add(agent)
    let bridge
    try {
      bridge = connect(config)
      bridge.send(config.multi ? { op, args, session, workspace: root } : args)
      let card = await bridge.read(30_000)
      if (changed()) return stop('cancelled')
      if (op === 'start' && gate && gates.get(agent) === gate) {
        if (card.investigation && card.phase) gates.delete(agent)
        else if (['missing_material','unsafe_material','asset_not_authorized','unreadable_material'].includes(card.status)) {
          gate.stopped = card
        }
      }
      if (op === 'status') {
        if (card.version && card.version !== hostVersion) return stop('version_mismatch')
        return JSON.stringify({ ...card, host_version: hostVersion, tool_check: toolCheck })
      }
      if (op === 'advance' && card.accepted && card.phase === 'done' && config.multi) {
        card.local_result = '已保存。可在支持命令的 DSH 中输入 /cw-result 直接查看。'
      }
      const correcting = op === 'correct'
      if (!correcting && op !== 'review') return JSON.stringify(card)
      const preview = correcting ? 'correction_preview' : 'preview'
      const first = card
      let approved
      for (let i = 0; i < (correcting ? 1 : 2) && card.status === preview; i++) {
        if (i && (!approved || card.previous?.engine !== approved || card.project !== first.project
            || card.ticket !== first.ticket || card.digest !== first.digest || !card.nonce
            || card.nonce === first.nonce)) return stop('invalid_recovery')
        const q = correcting ? correctionQuestion(card) : question(card)
        let choice
        try {
          choice = q.decision(await ctx.userQuestions.ask({ agent, signal, timeoutMs: 180_000, questions: [q.data] }))
        } catch (err) {
          choice = err?.code === 'ASK_TIMED_OUT' ? 'timeout' : 'cancel'
        }
        const current = checkTools(ctx.tools, agent, config.multi)
        if (changed() || current === 'tool_conflict' || current === 'registry_error') choice = 'cancel'
        const engine = choice.replace(/^over:/, '')
        approved = ['codex', 'claude'].includes(engine) ? engine : null
        bridge.send({ nonce: card.nonce, choice })
        card = await bridge.read(correcting ? 30_000 : 960_000)
        if (changed()) return stop('cancelled')
      }
      return card.status === 'preview' || card.status === 'correction_preview' ? stop('invalid_recovery') : JSON.stringify(card)
    } catch { return stop('unavailable') }
    finally { bridge?.close(); active.delete(agent) }
  }
}
