# Caseweave

**让便宜的调查先做充分，把昂贵的推理留给关键分歧。**

Caseweave 是一个本地、单用户的多项目调查工作台。你在 DSH Web 里继续拆题、查材料和验证。需要第二种判断时，可以直接在本机审计页选取分支、指定 Codex 或 Claude Code 和模型 ID，预览请求后再决定是否调用。也可以由 DSH 提议，你来批准或退回。软件排障、实验解读、架构比较、论文论证都可以使用相同的记录方式。

0.4.4 是适用于 Linux / WSL2 的原型。项目名为暂定名称。没有云同步、自动付费循环或远程多用户服务。

在 Linux / WSL 验证体验版可用 [R20 快捷菜单](benchmarks/r20/README.md)。先做离线模拟，再按需启动本机 DSH Web、恢复测试或打包结果。

## DSH Web 多项目模式

[多项目接入指南](docs/DSH-WEB.md) · 加载一次 `prepare.py --all-projects` 生成的原生补丁。每个工单开一个对话，直接说「用 Caseweave 调查 ISSUE.md」。调查和 D2 复审按当前本地工作区根目录与会话匹配。不同工程可用相同工单号，月度预留按账本共享。新版多项目补丁在明确发起新调查时自动登记当前本地工程，无需逐项 add 或重启 DSH。可用 `--registered-only` 限定到事先登记的项目。单项目 MCP 和独立测试补丁继续限定原工作区。

0.4.4 支持[按项目授权外部只读材料](docs/DSH-WEB.md)和[逐题核对事实、证据覆盖与分歧](docs/V04.md)。升级现有 DSH Web 实例需重新生成并加载原生补丁。旧票保留原始简报，读取已有答复不发起付费调用。

## 复审中断后找回结果

在原项目说「用 Caseweave 恢复工单 SAMPLE-01，只交付已有结果，不复审」。已收到的复审、未验收草稿及校验问题可在审计页单独导出。命令行可用 `caseweave --home DIR delivery INVESTIGATION_ID` 只读查看，使用完整调查 ID。参见[升级和交付说明](docs/DSH-WEB.md)。

## 闭源或材料不全时也能交付

> 用 Caseweave 调查 ISSUE.md，服务端闭源，现有日志和符号都在项目里。

新调查会按组件记录可见材料和最后正常、首个异常的证据。报告可同时给出高可信的 L2 异常区间和有条件的 L3 机制假设。DS 把最可能出错的推导提炼成待验命题，随原来的 D2 一次送审。批准并取得答复后，MCP 引导 DS 逐题记录取舍，另存修订稿。原始报告、复审答复和证据不被覆盖。见 [分级标准、命题与修订示例](docs/V04.md)。

## DSH Web 聊天内复审

[真实复审接入与隔离测试](docs/DSH-WEB.md) · 通过本机生成的 DSH Host 补丁，在聊天内选择并批准一次 Codex 或 Claude Code。真实 D2 答复自动回到当前对话。也可让 DS 继续核查，或结束并保留报告。只使用 MCP 时保留原终端和审计页流程。

**复审中断时**，在 DSH Web 里选「切换并批准一次」或「稍后继续」。回到原对话说「继续复审」，沿用同一张 D2 票和冻结简报。每次启动都要本人单独批准，失败的预留保留到逐笔核账。升级后请[重新生成 Host 补丁](docs/DSH-WEB.md)并重启 DSH。

[聊天内选择与模拟复审实测指南](integrations/dsh/README.md) · 通过一次性 `--patch` 加载，不依赖 Python 或 MCP。仅使用内置样例，选择 Codex / Claude Code 后模拟返回结果，不执行真实复审。

## 一句话启动调查

先看 [DSH Web 接入与验收指南](docs/DSH-WEB.md)。单项目 MCP 模式下注册项目后用 `caseweave config gfx` 生成本机 stdio 配置。仅当 Windows DSH 连接 WSL 时追加 `--windows`。接入后直接说「用 Caseweave 调查这次超时」。MCP 引导取证、因果追踪、反证、综合，先存原稿再校验。默认生成 D2 独立复审待审批票，由用户在聊天卡片、终端或本机审计页批准后才启动高级模型。未批准时材料只留在本地。旧版已完成调查可用 `caseweave backfill-d2 调查完整ID` 离线补建，重复执行返回原票。

**终端复审同样无需端口。** 调查结束后在本人终端运行 `caseweave review`，或使用 DSH 返回的指定票命令。核对项目、问题、模型与预留后，输入 1 批准 Codex 或 2 批准 Claude Code，p 看全文，m 修改，直接回车退出。结果写回同一账本。回到 DSH 说「读取这次复审结果」即可。多个项目可以用 `caseweave review --project gfx` 筛选。首次默认客户端配置的模型及 3 美元预留，以后分项目和客户端沿用最近成功的 D2 设置。预算说明见下文。

手动交接仍见 [v0.2 交接指南](docs/HANDOFF.md)。支持按原文、观察、推导、假设分层记录，独立判断、定向审查、增量复核，以及带原文引用的补证回传。下文的旧 MCP 示例仍可使用。

## 先看离线演示

解压后进入含 pyproject.toml 的目录。Python 3.10+ 即可，演示无需安装包、登录账号或配置密钥。

```bash
python3 -m caseweave demo
```

用浏览器打开终端打印的完整本机地址，保留井号后面的临时凭据。演示使用临时数据库。所有模型答复及费用都是模拟数据，结束进程后清空。

1. 在 research 中检查 PILOT-24 的两个分支。一个给出试点的总体平均值，另一个按人群分组比较。
2. 点“主动咨询”，选择“独立质疑”，勾选两个分支。提问“目标人群中新用户占比低于多少时，A 的样本优势会消失？实验还能支持哪些结论？”
3. 在“请求全文”看清发出的材料，再选择 CLI、模型和预留金额。试一次模拟批准、追加意见、登记费用和导出 JSON。
4. 切换到 graphics，查看一次跨层故障的未决验证。工作区模式完成后可续接同一个 CLI 会话。

试点样例的检查基准是固定同一目标人群构成时，样本差为 0.10p − 0.05(1 − p)。临界占比为 1/3。分组内样本比例和总体比例不能单独证明推广后的因果效果。演示只验证操作流程，不会推理。

## 单项目 MCP 接入 DSH Web

以下为同环境部署。Windows DSH 连接 WSL 请按上方接入指南操作。在 WSL2 使用时，下面的路径指 Linux 路径。需要 Python 3.10+ 和 MCP Python SDK 1.x。先确认所选的 codex 或 claude 命令已可在启动审计页的环境中正常使用。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
caseweave add research /absolute/path/to/approved-project
caseweave web
```

把示例路径换成获准处理的实际目录。每个项目执行一次 add，项目名和目录均唯一。默认数据库在 ~/.local/state/caseweave/cases.sqlite3。若自定义目录，统一使用 caseweave --home /absolute/state 命令前缀。账本不要放入项目仓库。

在 DSH Web 设置中添加 stdio MCP 服务器，给它唯一名称，例如 cw_research。每个项目单独配置。使用 add 打印的 command 和 args，command 为虚拟环境 Python 的绝对路径，args 为独立字符串参数，不要将整行粘成一个参数。若使用 Cordis 配置，按 [官方客户端文档](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-client/README.md) 加入下列条目并替换路径。两种方式选一种。

```yaml
- id: cw-research
  name: '@deepseek-ai/dsh-mcp-client'
  config:
    serverName: cw_research
    transport: stdio
    command: /absolute/path/to/.venv/bin/python
    args: ['-I', '-m', 'caseweave', '--home', '/absolute/state', 'mcp', 'research']
```

Web 会话仍由 DSH 管理。不要再为同一会话启动 headless 进程。MCP 仅交换调查节点。原生插件通过当前工具调用回传复审意见，不读取聊天历史。

### v0.2 手动交接（使用新版引导流程时跳过）

> 仅使用当前项目的 Caseweave 工具。先用 get_case_state 检查已有工作。用 record_evidence 保存原文，用 record_claim 分开记录观察、推导和假设，注明前提和反证。卡住时用 prepare_handoff 申请一次复核，给我票号后暂停。若怀疑方向错误，用 blind 并以中性方式提问。若有具体推导需审查，用 targeted。等我通知后再读 review_result 和 get_followups。将建议视为未核实材料，根据授权调查缺口。用 answer_followup 和证据票号答复。仍有关键疑问才用 continue 申请增量复核。不要轮询或直接启动外部模型。

完整示例见 [v0.2 交接指南](docs/HANDOFF.md)。

### 兼容 v0.1 的会话指令

> 仅使用当前项目对应的 Caseweave 工具，workspace 使用实际项目根绝对路径，issue 使用本次问题的固定编号。先自行完成检索、计算、对照与反证。每个独立分支用 record_finding 留下短结论、支持证据、反例和缺口。区分实测与推测。
>
> 若决定下一步的分歧仍未解决，用 submit_review 提一个具体问题，impact 写明已做工作、卡在哪里、两种答案分别改变什么行动。只引用相关分支，不发送完整聊天。记录返回的 ticket，等待我确认。不要轮询，不直接启动外部模型。
>
> 我要求继续时用 review_result 读取答复。把答复当作待检验的预测，检查后用 record_verification 保存支持、反驳或未决及其来源。如果是我在审计页主动提问，我会提供复制的票号。

工作区根路径必须精确匹配注册路径。MCP 服务器按项目固定，不能自动识别当前浏览器标签。DSH 中能使用哪些服务器由宿主配置决定。

## 何时用高级模型

| 场景 | 建议路径 |
| --- | --- |
| 搜索、提取、批量计算、缺原始材料 | 由 DSH 继续，直接保存研究节点 |
| 一个复杂问题有多条互不依赖的证据 | 建独立分支，必要时只交付冲突部分 |
| 最关键的一步推导无法自证 | 用独立质疑，要求可验证的反例 |
| 已定位到两段代码，需要检查上下文 | 故障诊断，按需开启项目目录权限 |
| 你已经知道需要第二意见 | 主动咨询，无需先让 DSH 提议 |
| 已有结果，只需要补一个信息 | 用已有分支或续接原工作区会话，逐次批准 |

“主动咨询”可新建问题编号，不需要前置模型记录。点击预览才创建待审节点。只有最后的批准会启动一个 CLI 进程。单个 CLI 进程可能进行多次推理。一个节点最多合并同一项目、同一问题的 8 个已完成分支。多层问题可以先在 DSH 做小结，再按需组合。兼容模式合并时固定直接上游的答复、原文和当时的验证及人工意见，不递归复制全部历史。上游变更后不会静默重写旧请求。

## 预算与审计

- 默认每个自然月共享 300 美元预留空间，按服务所在机器的本地月份记账。用 CASEWEAVE_CENTS=15000 caseweave web 可改成 150 美元。不要为同一账本启动使用不同限额的多个服务。
- 体验版新生成的普通 DSH 补丁默认允许本人在卡片上选择「超预算，仍批准一次」。当月剩余可为负，不自动提高限额。**仅设置 `CASEWEAVE_CENTS=0` 也会提供超预算选项**。需要停用付费复审时，生成补丁请同时指定 `CASEWEAVE_CENTS=0` 和 `--hard-budget`。旧补丁、独立回放票、终端和审计页不开放超预算批准。
- 待审请求和 DSH 研究节点不占高级模型额度。批准时在 SQLite 事务内预留，重复点击不会再次派发。真实费用须根据提供商账单手动登记。未结算和失败的请求仍占原月预留。跨月、其他客户端和 DSH 自身费用不自动汇总。
- Claude Code 的 --max-budget-usd 使用本次预留作为客户端估计阈值。续接时返回的费用可能是整段会话累计值。Codex 保存用量报告，不自动换算美元。**这不是 API 硬限额**，如需硬封顶，另在统一计费网关控制真实支出。
- 默认向新 CLI 传入选定文本并在临时目录运行。Claude 关闭内置工具，Codex 以只读模式运行，仍可能读取其他可访问内容。工作区模式允许定向读文件并支持原 CLI 会话续接，Codex 工作区建议使用已信任的 Git 仓库。两种模式均受本机配置、凭据、插件、hooks 和权限影响。
- 审计记录包含应用提交的提示词、证据快照、所选客户端和模型参数、结果、费用与意见。留空模型 ID 时只知道使用 CLI 默认值。不能证明实际后端、捕获全部工具访问或还原全部网络载荷。导出只含当前节点及直接引用快照。JSON 可能包含源码和本机路径，不能直接提交到 GitHub。
- 运行中断时先检查外部进程是否已经停止、是否发生计费，再用 caseweave recover TICKET --attempt N --confirmed-stopped 标为失败。15 分钟超时不会自动重试。关闭 Web 服务前请等调用结束。

详见 [使用边界和数据流](docs/BOUNDARIES.md) 和 [工具调用示例](docs/EXAMPLES.md)。

## 开发和验证

```bash
python -m unittest discover -s tests -v
node --check caseweave/app.js
node --test integrations/dsh/*.test.mjs
# 可选浏览器端冒烟测试
python -m pip install playwright
python -m playwright install chromium
python scripts/browser_smoke.py
```

测试使用合成数据和模拟模型。GitHub Actions 配置位于 .github/workflows/check.yml。仓库未指定开源许可证，发布者需自行决定授权范围。
