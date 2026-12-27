# Nova · 本地盲测

## Relay10 多题入口

仓库已包含 Relay10-blind.zip。默认 R7 是原 Nova。R01 到 R10 是新题，R07 与 R7 不同。每次只提取所选题的原始文件。生成器、真值和评分工具不随题包分发。请在仓库根目录运行，正式调查需要 WSL 的 Windows 互操作、Windows DSH 和已登录的 WSL Codex。

离线检查单题或全部新题，无需客户端，不启动模型。

```bash
.nova-venv/bin/python benchmarks/nova --case R01 --check-case
for n in {01..10}; do .nova-venv/bin/python benchmarks/nova --case "R$n" --check-case || break; done
```

以下命令每行独立授权一次实验，逐步检查输出后再执行下一行。换题时每行都要改题号。省略 --order 的新题正式运行会被拒绝。

```bash
# 1. Windows DSH 调查并同时生成 pivots，Astra 初审一次，不跑 A/B/C/D
.nova-venv/bin/python benchmarks/nova --case R01 --order D2 --model gpt-6-astra --run
# 2. D3 主动补证和一次封闭复审
.nova-venv/bin/python benchmarks/nova --case R01 --order D3 --from-ds latest-D2 --run
# 3. E3 用同一 D2 初审任务定向补证和一次复审
.nova-venv/bin/python benchmarks/nova --case R01 --order E3 --from-ds latest-D2 --run
# 4. E4 独立审核、按需定向补证和一次终审
.nova-venv/bin/python benchmarks/nova --case R01 --order E4 --from-ds latest-E3 --run
```

四步全部成功会发起四次 Codex CLI 调用。各阶段可能包含多轮请求。D2 不产生可调度任务时 E3 停止，不伪造任务。E4 仍要求成功的 E3，自动尝试导入相容的 D3、E 的证据。原 R7 的 D2 仍从已有 D 恢复。

latest-D2、latest-E、latest-E3 按题号和固定包摘要筛选。多次重复实验建议显式传入结果目录，避免同题的其他批次被选中。可用 --validate-only DIR 替换 --from-ds DIR --run 离线验证。新题冷启动 D2 已冻结输入后，若仅初审失败，可用 --case R01 --order D2 --from-ds DIR --run 复用调查。DS 输入摘要异常时停止。

run.json 和新题 comparison.json 记录 case 和 archive_sha256。分开统计从头准备成本与复用后的新增成本，按实际调用计费，同一 D2 不重复累计。E4 导入了其他组的补证，不能把 E4 终审用量单独当作冷启动成本。答卷用独立评审包离线打分。

## Nova R7 旧入口

在 Caseweave 仓库根目录、已安装项目依赖的 WSL Python 环境中执行以下命令。

```bash
python3 benchmarks/nova --run
```

这条命令授权 **一次 Windows DSH 调查和三次 WSL Codex 调用**。每个客户端都可能在内部发起多轮请求并计费。仅用于随附的合成工程。无自动重跑，不写正式账本，不走 Web 审批，也不受正式版月度预算控制。不要将它用于日常项目。

## v0.3 可选 D 组

[设计与审计口径](../../docs/V03.md)。D 仅凭冻结材料做一次封闭复核。默认命令仍为 A/B/C。DIR 为完整旧结果目录，包含 testbed、job.txt 和用量元数据。

```bash
# 仅离线验证 D，未调用模型
python3 benchmarks/nova --validate-only "$DIR" --order D
# 付费，只增加一次 Codex D，跳过 DS 和 A/B/C
python3 benchmarks/nova --from-ds "$DIR" --order D --run
# 付费，新调查生成问题清单，按指定顺序运行四组
python3 benchmarks/nova --order BCDA --run
```

### D2 · 固定问题，开放所有已验证引用

D_DIR 指向已完成的 pivots-v1 D 组完整目录。保留 testbed 和原始交接文件。模型 ID 必须与 D 相同，示例沿用默认模型。仅支持单独 D2，不接受 --supplement-review。

```bash
# 仅离线校验
python3 benchmarks/nova --validate-only "$D_DIR" --order D2
# 只启动一次 Codex D2
python3 benchmarks/nova --from-ds "$D_DIR" --order D2 --run
```

程序重建 D 提示词并核对 review.json 中的 SHA-256。仅扩展 sources 到原调查全部有效引用（最多 24 段），不改 pivots、每题原引用列表、计算或输出要求。保持 medium 和封闭复核，不读取 D 的答案，不调用 Windows DSH，不重跑 A/B/C/D。D2 按最终序列化的复核材料计字符，包括行号、路径、问题和核算结果。最多 8000 字符正常通过，8001–24000 字符告警并保留全文，超过 24000 字符保留原件并停止复审，不截断、不重试。这是材料字符数，完整提示词还包括工单和指令，不能换算为固定 token 上限。D 组仍限 8000 字符。下游重建 D2 基线时使用同一规则，各组补证和终审预算独立生效。

每次运行的 validation.json 保留原有报告、引用检查和后续预算错误。packet_budget 记录复核材料字符数、软硬限制及状态，warnings 和 errors 分别记录告警和拒绝原因。离线校验或恢复被拒绝时，终端打印单独保存的 validation.json 路径，原调查不变。失败的新题冷启动 D2 可使用以下命令重新校验检查点，追加 --run 才会发起一次 Codex 复审。超硬限制的材料仍须先解决超限问题。

```bash
.nova-venv/bin/python benchmarks/nova/recover.py ~/.local/state/caseweave-bench/nova-XXXXXXXX
```

在新目录查看 D2.prompt.txt、D2.answer.txt 和 review.json。baseline_selected 和 selected 分别记录 D 与 D2 的引用编号。usage.json 继承历史 DS 和已有的 DS_review 统计。comparison.json 的 incremental_tokens 只统计新增 D2，不把历史 D 计入，也不计算跨批次差值。测试前可自行核对两次使用的 Codex CLI 版本和账户是否相同。

### D3 · DS 自主补证，再由高级模型封闭复核

只在显式指定 D3 时启用。latest-D2 选择本机状态目录下同题包、D2 状态为 ok 且 usage.json 修改时间最新的一次。终端打印具体路径。也可改为显式目录。默认 gpt-6-astra / medium，必须与 D2 配置一致。

```bash
# 仅核对旧文件与 D2 提示词，不调用模型，不能预判尚未生成的补证是否合格
python3 benchmarks/nova --validate-only latest-D2 --order D3
# 授权一次 Windows DSH 定向补证，校验通过后一次 WSL Codex D3
python3 benchmarks/nova --from-ds latest-D2 --order D3 --run
```

首次运行要求 WSL 可调用 Windows PowerShell 和原来的 DSH。Windows PATH 不导入也能探测标准安装路径。不要加 --supplement-review。重复使用 latest-D2 会重新授权 DS 补证。

1. 复核 D2 的原始输入哈希、题包、问题、完整引用和 Prompt 摘要。在 Windows 临时工作区提供题包原工程、旧 DS 报告、引用和问题清单，不复制历史答案、评分或复核建议。Windows DSH 自行找缺口，写 ds-chain.json。通用提示词见 [chain.py](chain.py)。模型仍可能受旧报告影响。临时工作区不能替代操作系统隔离。
2. 原引用保持原编号。DS 新增 1–12 段，每段至少一行新增原文，逐段标注问题编号。每个问题要么有关联证据，要么列入 unresolved，可以两者兼有。关联表示需要审核，不保证证据链完整。程序仅从固定清单重取原文，检查锚点与行号，拒绝文件修改、替换问题和多余输出。links-v1 扩展包上限 14000 字符（不含公共题干与指令），避免挤掉 D2 原文；超限停止。
3. 至少 1 项、最多 8 项本地核算。DS 提供表达式，不能填写结果。叶节点指定引用号、文件行号及原始数字串。支持十进制、0x 十六进制、最多四层算术、位运算和比较。约分后的分子和分母各限 128 位，不模拟自动溢出。非数值材料可核算全清单包含指定原文字串的行数，大小写敏感。核算不能证明字段语义、单位、动态执行或没有其他路径。禁止执行模型生成的代码。
4. Astra 仅收到原始问题、冻结的 D2 证据和关键问题、补充原文、关联编号、未决标记与核算结果。不挂工程检索，不发送 DS 报告或已有答案。核算失败不启动 Astra，不自动重试。DS 补证质量与闭卷判断质量应分开审核。D3 同时改变证据、计算和输入上限，不能只凭其与 D2 的差异归因于某一项。

看新目录中的 chain-job.txt、ds-chain.json、review.json、D3.prompt.txt、D3.answer.txt、usage.json 和 comparison.json。DS_chain 与 D3 分开计量，incremental_tokens 仅合计本次新增调用，数据不全时仍为 null。历史 D2 不进入合计。若 DS 补证通过后 Codex 失败，可将 latest-D2 换成新 D3 结果目录，复用已存的 ds-chain.json，仅重试 Codex。可先用 --validate-only 指向该目录做完整离线校验。不要编辑原件。

### E · 复用 Astra 初审任务，DS 补证后增量复审

E 单独运行，要求与 D2 相同的模型和 medium 强度。首次运行需要 WSL 互操作及 Windows DSH，可保留 appendWindowsPath=false。latest-D2 也可换成指定的完整 D2 目录。

```bash
# 仅检查 D2 基线与调度任务
python3 benchmarks/nova --validate-only latest-D2 --order E --model gpt-6-astra
# 付费，最多一次 Windows DSH 和一次 WSL Codex，无自动重试
python3 benchmarks/nova --from-ds latest-D2 --order E --model gpt-6-astra --run
```

1. 重建并核对 D2 提示词摘要，复用 D2.answer.txt 的 followups。新版 D2 另存答案摘要，旧版首次导入时才记录摘要，使用可信的本地目录。空任务、重复任务或无效引用会在调度前停止。无需再次调用 Astra 做计划。
2. 将 1–3 项任务的目标、理由和停止条件写入 dispatch.json。任务 ID 与原问题编号独立。Windows 临时工程仅附加任务和旧引用清单。chain-job.txt 要求 DS 查找最短关联与反例，只写 ds-chain.json。改代码或做实验的建议仅做静态核查，保留实测缺口。请求是数据，禁止当命令执行。提示约束和事后文件校验不能替代系统隔离。
3. 逐段校验原文件、行号和锚点，剔除已引用行，最多 12 段。逐任务提供关联或明确列入 unresolved。可选 0–8 项确定性计算，同 D3。无新增证据、任务遗漏、校验失败均停止。引用真实不代表推理成立。
4. E.prompt.txt 只带题面、原问题、初审意见、任务、旧判断与核算需要的引用和校验后的增量。复审禁止工程检索，按原问题更新判断。E.answer.txt 的后续建议不触发递归。review.json 记录送审编号、任务关联、核算及未决项。

默认 DS 调查目标为 80 次工具调用和 1,000,000 个已观测 token，达到任务停止条件就提前结束。超过默认目标只警告，继续校验补证。显式传入 --ds-tool-limit 或 --ds-token-limit 才会把对应项设为 **DS 返回后** 的复审门槛，不能实时截断 DSH 或限制美元费用。没有任何总量样本时停止，部分缺失按已观测值检查并警告，可加 --strict-usage 要求本次 DS 总量完整。--delta-chars 默认 6000，复审提示词总上限 12000 字符，超限不截断。客户端内部请求、系统提示和推理另计。

如已有完整的 E 补证，可将上述命令中的 latest-D2 换成该 E 目录，先离线校验再按需调整门槛。复用时查验摘要，不再调用 DSH，--run 仍会启动一次新的 Codex 复审。直接重新指定 D2 会重新补证。

usage.json 分列 D2_initial、DS_dispatch 和 E。comparison.json 中 codex_total 仅计本次复审，review_total 合计 D2 初审和 E 复审，incremental_tokens 只计本次新调用。完整流程合计包含历史调查、已有的补生成、初审、补证和复审，用量缺失保留 null。E 接触过初审答案，应与 D2 比较判断变化及新增成本，不能作为独立盲测样本。

### E2 · 用相同补证复审全部原始引用

E2 仅接受成功完成的 E 目录。latest-E 按 usage.json 修改时间选取本机同题包最新的成功 E，跳过预算暂停的目录。也可直接指定完整 E 目录。模型和推理强度必须与来源一致。

```bash
# 离线重建并验证 E2 输入，无模型调用
python3 benchmarks/nova --validate-only latest-E --order E2 --model gpt-6-astra
# 仅一次 WSL Codex 封闭复审，无需 Windows 互操作
python3 benchmarks/nova --from-ds latest-E --order E2 --model gpt-6-astra --run
```

先校验 D2 初审、任务、补证和原始材料，重建并核对 D2 和 E 的提示词摘要。仅替换 E 提示词的 prior_sources，恢复 D2 的全部引用（最多 24 段），保持原题、初审意见、调度任务、增量原文、核算和未决项不变。不会读取 E.answer.txt，不会调用 DSH。提示词超过 12000 字符或校验失败时停止，不截断、不自动重试。

对照 E2.prompt.txt、E2.answer.txt 和 review.json。comparison.json 的 incremental_tokens 只计 E2，review_total 合计 D2 初审和 E2 复审，旧 E 复审不重复计费或纳入该分支。E 与 E2 共享初审和补证，适合比较旧证据覆盖范围对复审的影响。

### E3 · 拆解初审任务，验收证据链后复审

仅供实验分支使用。沿用 E2 的完整原始引用，重新调查 D2 的 followups。使用已完成的 D2 目录或 latest-D2，模型与推理强度必须与 D2 相同。不读 E/E2 的答案或补证。新调查需 WSL 互操作和 Windows DSH，appendWindowsPath 可为 false。

```bash
# 只校验 D2 基线和任务，不发起调查
python3 benchmarks/nova --validate-only latest-D2 --order E3 --model gpt-6-astra
# 授权一轮 Windows DSH，验收通过后一次 WSL Codex 封闭复审
python3 benchmarks/nova --from-ds latest-D2 --order E3 --model gpt-6-astra --run
```

1. 核对 D2 提示词摘要。旧版没有答案摘要时，从可信目录导入并冻结初审答案。把 1–3 项原有目标、理由与停止条件按原顺序写入 dispatch.json。DS 只拿到任务、旧引用索引和干净的工程，按 chain-job.txt 在同一轮拆解、检索和自查。
2. ds-chain.json 的 paths 按任务编号组织，每项用 2–8 个有序子问题说明来源、变换、适用条件和使用关系。每步关联原文，至少两段不同依据。counter 记录反例或替代解释的核查结果。无缺口的任务必须含新增路径证据和反证引用。每个新增引用都要能追溯到任务。
3. 未决项用 gap 区分。search 表示仍可从现有材料查证，暂停复审。external 表示还需采样、外部资料或实际实验，保留为未决后可以送审。禁止在补证中执行实验。DS 必须说明仍缺什么及最小验证办法。无新增路径证据时停止。
4. paths-v1 支持 1–12 段新增原文、0–8 项二元表达式。每项计算需给出公式依据和字段含义，操作数和公式引用必须属于对应任务。程序核对原文、行号、数值与计算，并从路径推导引用关系。关联是否成立、数字语义是否正确、缺口分类是否可信仍由复审者判断。
5. 验收记录见 acceptance.json，输入或格式失败查 chain-error.json。E3.prompt.txt 包含 D2 原始引用、初审意见、关键问题、调度任务、补证路径和计算。E3.answer.txt 给出本轮判断。无自动重试或递归。只比较相同来源的结果，E3 同时改变调查预算、材料上限及调查方法。

DS 默认目标为 120 次工具调用、150 万已观测 token，提前满足停止条件即可结束。默认超出仅警告，显式 --ds-tool-limit 和 --ds-token-limit 分别设置补证结束后的复审门槛，无法实时中断 DSH。没有总量样本时停止，--strict-usage 要求总量完整。--delta-chars 默认 7000，完整提示词上限 16000 字符，超限不截断。

已有完整补证时，可把命令中的 latest-D2 换为该 E3 结果目录。先 --validate-only 校验，再按需 --run 仅复审。未修复的 search 缺口仍会阻止复审。重新指定 D2 会发起新调查。comparison.json 的 incremental_tokens 只计本次新增调用，review_total 合计 D2 初审和 E3 复审。用量不完整时对应合计保留 null。

### E4 · 持久化证据库、独立审核、定向补证与分级 RCA

从成功完成的 E3 目录开始。latest-E3 选择同题包最新成功 E3；本机须保留原始结果目录和 testbed。Windows DSH 需要 WSL 互操作，可保留 appendWindowsPath=false。新调查最多两次独立 Windows DSH 进程和一次 WSL Codex 封闭终审。客户端内部可能发起多个计费请求。

```bash
# 离线核对历史材料并试建证据库，不调用模型
python3 benchmarks/nova --validate-only latest-E3 --order E4 --model gpt-6-astra
# 单独运行 E4
python3 benchmarks/nova --from-ds latest-E3 --order E4 --model gpt-6-astra --run
```

**证据库**　重新验证 E3，另查本机最新成功 D3 和 E。可选组不存在，或其模型、D2 提示词摘要、调查报告摘要与 E3 不匹配时跳过；已选组的原文、清单或提示词校验失败则停止。E2 沿用 E 的补证，不重复导入。按题包、文件摘要和行号去重，保留原文、位置与各批次编号映射，例如 E:E25 和 D3:E25 可指向不同材料。重叠区间在 aliases 中可对应多个编号。E3 原始编号优先。不同任务编号和问题序号独立。

每次在本机新结果目录保存 bank-seed.json、evidence-bank.json 和 run.json。前者保存重建输入，中间文件为包括定向补证的证据快照，后者记录来源、摘要和本轮付费阶段。快照可按目录复用，无共享数据库，不改正式账本。bank.json 是两轮 DS 使用的补证前视图。只从可信本地目录导入，摘要用于发现变化。

**独立审核**　新进程和临时工作区内只附加 bank.json，保留问题、DS 路径、计算与任务，不提供旧 Astra 答案或 DS 全文。ds-audit.json 每个问题只报一项，包含引用、发现、状态和缺口。ready 表示依据足够，external 表示缺外部观测或实验，只有 search 会汇总进 requests.json。

**定向补证**　有 search 时用另一临时工作区和独立进程核对缺口。ds-target.json 每项可用旧依据或提交新原文（共至多 12 段，逐段校验位置和锚点）。未解决的外部缺口保留。仍有 search、无效引用或输入被改动均停止，不递归，不自动重试。核验原文不能证明其语义或推断成立。

**终审**　E4.prompt.txt 只发送题面、问题、去重原文、核算和审核/补证意见，不挂工程工具。E4.answer.txt 保留完整答复。rca.json 单列候选、位置、等级、依据、缺口、竞争解释与可证伪验证。demonstrated 要求无关键缺口和未知判决；strong_inference 为强推断，conditional 为有前提的候选，insufficient 表示证据不足以排序。后三档均须给出缺失材料。等级由模型判断，本地只校验结构、引用与一致性。

默认每次 DS 目标 120 次工具调用和 150 万已观测 token。显式 --ds-tool-limit、--ds-token-limit 对每次 DS 返回后的复审分别设门槛，不实时截断。--strict-usage 拒绝总量缺失。新增证据和说明默认 --delta-chars 5000，终审完整提示词上限 18000 字符，超限停止。usage.json 单列历史和本轮阶段。comparison.json 的 incremental_tokens 只计本轮新调用，codex_total 仅计 E4 终审，review_total 另含历史 D2 初审，工作流统计包括用到的历史 DS 阶段，不含 D3/E/E3 的最终答案成本。缺失保留 null。E4 共享既有证据，不能视为独立盲样。

**恢复**　把命令中的 latest-E3 换成已有 E4 目录，先用 --validate-only 检查。--run 会重建快照，复用已保存并通过校验的审核与补证，只运行缺少的必要阶段及一次新终审。若只有审核且仍需补证，会调用 DSH。若补证后仍为 search，重复使用同一目录不会消除缺口。重新指定 E3 将发起新审核。

### 用旧调查补生成关键问题

如果原目录还没有 ds-review.json，可明确授权一次 Windows DSH 补生成和一次 WSL Codex D。需要 Windows 互操作和原来的 DSH 登录配置。已有合格清单时请使用上方单独 D 的命令。

```bash
python3 benchmarks/nova --from-ds "$DIR" --order D --supplement-review --run
```

程序先验证原工程和引用，再在临时工作区提供题干、旧报告、引用清单、带行号的引用原文。DSH 只补写 ds-review.json。不会复制完整工程和历史答案给 DSH。工作区隔离不等于安全沙箱。缺失、篡改、校验错误均会停止，不自动重试。只有 pivots-v1 校验成功才启动 D。旧结果不改动。若 D 失败但清单已通过，改用新结果目录和普通 --order D 恢复，无需再次补生成。

旧版若已保存 ds-review.json 且 DS_review 标记为 invalid-evidence，可用该次补生成目录作为 DIR。先执行 `--validate-only "$DIR" --order D`，通过后执行 `--from-ds "$DIR" --order D --run`，不要再加 --supplement-review。程序核对保存时的文件哈希，重新检查所有引用、计算和总长度。question 和 if_false 的 150 字符限制改为警告，完整保留原文。空值、类型不符、复核材料超过 8000 字符仍会停止。review.json 记录字段长度及警告。

usage.json 分开记录历史 DS、补生成 DS_review 和 D。comparison.json 中 incremental_tokens 统计本次新增用量，包括当次补生成和 D，缺失则为 null。codex_total 仅计高级模型。review.json 中 origin=supplement 表示旧调查后补，protocol=pivots-v1。它和同轮生成问题的四组试验使用相同的复核逻辑，但调查环境和调用次数不同，应分开报告。

完整四组允许任意排列。单独 D 必须复用已有调查。带 D 的旧结果再次恢复时显式指定顺序。新调查需要第三个文件 ds-review.json。旧调查缺少此文件时使用固定问题。review.json 标注协议。D 单跑不会混入旧 A/B/C 费用或计算跨批次差值。usage.json 含各组 prompt_chars 和 retrieval 统计。四组同跑可查看 D_vs_A、D_vs_B、D_vs_C。D 不会自动补证或重跑。以下三组说明指默认模式。

## 复用已完成的 DS 调查

从仓库根目录执行，DIR 指向同一版本题包生成的旧结果目录。两个入口均跳过 Windows 和 DSH。

```bash
# 仅离线检查，不调用任何模型或 CLI，临时目录自动清除
python3 benchmarks/nova --validate-only "$DIR"

# 包含同样的校验，通过后付费运行三次全新 Codex 会话
python3 benchmarks/nova --from-ds "$DIR" --run
```

恢复时核对 run.json 的题包摘要和 testbed 内清单文件的哈希，从固定题包重建独立副本。保留原来的 job.txt、报告和引用，使用 usage.json 的 DS 步骤重算统计。新结果目录的 run.json 记录来源、原状态、顺序和交接文件摘要。旧目录保持不变。默认沿用原计划顺序，可用 --order 覆盖。即使已有某组答案，也会重新运行全部三组。每执行一次恢复命令都会重新授权三组，切勿把普通 --run 当成恢复。

新任务建议报告控制在 5000 字符以内。去除首尾空白后，英文、标点、Markdown 和内部换行均计数。6001–8000 字符告警并完整保留，空报告或超过 8000 字符会阻止三组调用。旧协议限制为 6000，跨版本比较请核对 validation.json 的实际长度和告警。引用须为 1–24 段，每段 1–50 行，合计最多 16000 字符，路径使用 /。程序汇总逐条引用错误并核对原文锚点。通过仅表示引用与材料匹配，推断仍需复核。

## 选择模型与排查失败

默认请求 gpt-6-astra。可在 --run 后加 --model MODEL_ID 指定当前账户可用的模型，三组统一使用该 ID 和 medium 推理强度。run.json 记录请求值，无法保证账户权限或后端实际路由。--check 不验证模型权限。切换模型时用同一份 DS 结果重新运行全部三组，程序不会在失败后自动重试或切换模型。

```bash
# 离线读取指定的本地 Codex 会话文件，不调用模型
python3 benchmarks/nova --diagnose "$LOG"
```

该命令仅按错误事件中的关键词分类，不显示会话正文。unknown 表示证据不足。后续运行失败时，usage.json 会记录 Codex 退出码和 failure_category（同时参考标准错误），不保存原始错误流。模型不可用时可换模型，限额、登录、网络或 MCP 问题应先单独排查。

## 首次准备

- WSL 需要 Python 3.10+ 和仓库依赖（在虚拟环境运行 `python3 -m pip install .`）。要求 WSL 本地的 codex 已经登录、支持所选模型、JSON 事件、MCP 和 `--ignore-user-config`。该选项沿用基准 C 的设置，依赖自定义 Codex 配置的路由可能不可用。
- Windows 用户需在 PATH 或 npm 默认目录安装 dsh，支持 headless、--patch、--permission-mode、--approval-policy、--json。Windows PowerShell 需要能从 WSL 调用，Windows 临时目录可双向读写。建议先执行 `python3 benchmarks/nova --check`，只做预检，不发起模型任务。
- 通过 Windows DSH 的临时配置启用已保存凭据，不把 API Key 传给 Python。沿用 Windows headless 的默认模型和路由，**先确认该默认路由使用 DeepSeek**。Web 某个会话的模型选择未必是 headless 默认值。预检不验证余额、实际模型身份或凭据有效性。配置依据见 [DSH headless](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/bundle/headless/README.md#credentials)。
- 无需手工下载、解压或传递材料。nova.zip 是原始 Nova R7 合成题包，内有 238 个 C 文件（其中 216 个板级配置）、两份合计 73,852 行的运行日志和任务说明。使用固定摘要检查一致性。脚本不运行压缩包中的程序。

## 实验设计

1. Windows DSH 以 workspace-write 和 never 在独立临时副本工作。需要额外审批的工具会被拒绝。回收两个输出，校验原工程哈希、原文锚点、引用范围和数量。
2. A 获得问题和 DS 报告。B 通过源码树中的 Caseweave Book 生成 Blind 包，只用 DS 引用在干净副本中提取原文。C 仅获得原始问题和共用的任务与输出要求，自行检索，无 DS 报告或选材。三组分别启动全新会话（默认 gpt-6-astra / medium），均可通过同一套只读 MCP 工具检索干净副本。报告和 DS 工作目录不在检索范围内。不同输入格式和选材也会影响比较。临时工作目录不是强安全隔离。
3. 每次重新运行 A、B、C，不读取历史 C 组结果。新调查先运行一次 DS，随后随机排列三组，用 run.json 记录实际计划顺序。可用 `--run --order CAB` 指定顺序。重复实验可轮换 ABC、BCA、CAB，降低固定先后次序造成的偏差。缓存预热和客户端附加上下文仍可能影响结果。CLI 提示最多 16 次工具调用，非硬性计费上限。请人工核对首选组件、函数、数值链与验证方案，程序不会把成功返回等同于答对。

## 结果和失败处理

每次独立结果位于 `~/.local/state/caseweave-bench/nova-*/`。run.json 是客户端版本与请求配置，ds-report.md 和 ds-refs.json 是原始交接材料，A/B/C 的 prompt.txt 和 answer.txt 供复核。usage.csv 为逐组汇总，usage.json 保留各步数字。只提取 CLI 报告的用量，不保存原始推理流。客户端本身可能另存会话。

- comparison.json 的 codex_delta_pct 分别给出 A 对 C、B 对 C、B 对 A 的 Codex 总 token 变化，负值代表减少。standalone_workflow_tokens 按独立运行的口径列出 DS+A、DS+B、C。不要将这三项相加，experiment_total 才是实际整轮 DS+A+B+C。不同模型的分词和定价不同，不能按合计直接推算费用。
- usage.json 每组的 audit.usage_complete 只描述总量。fields 按指标提供 observed（可见样本之和）、samples 和 missing_steps（结束事件序号，从 1 开始）。empty_steps 表示没有识别到任何有效数值的步骤，unmatched_starts 表示缺少的结束事件数。reasons 记录可观察到的缺失原因。程序无法恢复客户端未提供的数字。部分和仅供审计，不参与比较。复用时 experiment_total 包含历史 DS 一次，本次新增用量看 codex_total。
- Codex 的 uncached_input 为本轮输入减去缓存命中。DSH 路由的缓存统计口径不统一，此列留空。
- DSH 按 step_end.usage 逐步累加，直接使用提供方 totalTokens。inputTokens 和缓存口径按路由而异，不能盲目相加。DS 调查只计一次。
- Codex 读取 turn.completed.usage，通常总量为输入加输出。缓存命中和推理分别为子项，不重复计入。缺失或不完整的指标显示 NA、空格或 null，和实际零值分开。该实验不估算美元费用。
- 调用失败、中途退出、事件丢失或超时时，结果可能不完整，仍可能已经计费。脚本停止，检查终端打印的目录和服务端账单后再决定是否重跑。成功后清理 Windows 临时副本。超时时检查 Windows 子进程是否仍在运行。
- 离线测试使用 `python3 benchmarks/nova/test_nova.py -v`，模拟 PowerShell 和模型 CLI，另用真实 MCP 客户端检查检索边界。不会发起付费任务。

## 测试数据与批处理（仅 experiment/e）

Delta 的 R11、R12、R13 是相关的配对样本。每题有两班次、两节点、轮转的入口日志、分段采样、配置与发布记录。只给客户端单题材料，禁止跨题共享会话。属于合成摘录，不能当作三个独立的生产事故。评审时检查是否对齐了同一请求、是否量化了影响、是否区分观测与推断，比较不同观测下结论是否合理变化。不要将同一案例家族的命中数当作独立泛化率。

在仓库根目录使用已有 WSL 虚拟环境。以下命令不调用模型。

```bash
.nova-venv/bin/python benchmarks/nova/lab.py repair R07 --open
.nova-venv/bin/python benchmarks/nova/lab.py pack R01 D3 --open
.nova-venv/bin/python benchmarks/nova/batch.py R11 R12 R13
```

repair 默认查找最近的同题、未启动初审且 DS 为 invalid-evidence 的 D2 冷启动目录。可用 --source DIR 指定。先校验冻结的交接材料与题包，只允许在原范围附近最多三行扩展至文件内唯一字面锚点，或在原范围内按唯一整行恢复空白。没有猜测数字、模糊替换、删引用或重排。新目录包含 repair.json，原始失败保留。修复后离线重建 D2 输入，打印单独调用一次 Codex 的命令，核对变更后再执行。修复过的样本要单列，不能算首次成功。修复不成时导出诊断包。pack 默认选择最近成功记录，可加 --compact 省略原始题包。--open 通过 /mnt/c/Windows/explorer.exe 打开导出目录。上传前检查路径与模型输出。

正式批量运行需明确指定批次名和 --run。以下命令会按顺序发起最多三次 DSH 调查和三次 Codex D2 初审，不执行其他组，不设美元上限。

```bash
.nova-venv/bin/python benchmarks/nova/batch.py R11 R12 R13 --name delta01 --run --open
```

批次记录在 ~/caseweave-exports/delta01，results.zip 汇总各题精简包和 batch.json，后者记录运行秒数、DS 已观测量、完整总量（缺失为 null）与高级模型输入、缓存、输出、推理。批次首次失败即停，重发同名同参数命令只运行从未启动项，不会自动重试失败或中断项。任何失败项仍使批次返回非零，单独恢复不会覆写批次历史。新批次名代表全新付费运行。建议比较首次完成比例、恢复次数、人工时间和端到端耗时，并单列顺序与缓存影响。

## 数据集目录与 Mosaic R14–R16

在仓库根目录运行。以下命令只读数据，不需要模型、编译器或本机安装 Pillow。

```bash
.nova-venv/bin/python benchmarks/nova/corpus.py R14 R15 R16
.nova-venv/bin/python benchmarks/nova/batch.py R14 R15 R16
```

corpus.py 不带参数会核验所有登记的新题。输出含文件数、源码总行数、依赖源码行数、.log 行数和单题清单摘要。源码含 .py、.c、.h、.cpp、.rs，vendor_lines 是其中 vendor 目录的子集。.log 不包含其他扩展名的采集文件。R7 仍走历史路径。

Mosaic 采用自建跨语言图像服务和真实 Pillow 13.0.0 的 97 个 Python 模块。源码是已安装发行版的原样快照，详情见 [Pillow](https://github.com/python-pillow/Pillow)。单题内附 vendor/LICENSE.pillow.txt 及 vendor/NOTICE.txt。Pillow 原生扩展仅出题时使用。题中故障是业务接入层的合成情景，不是对上游缺陷的认定。时间是逻辑顺序，不能推断真实性能。三题共用应用，必须每题独立会话，按同一案例家族报告。生成器和干预结果单独保管。

单题试跑可将下方的三个题号缩减为一个，并使用新的批次名。正式运行至多每题启动一个 DSH 和一个 Codex。沿用 D2 原协议。

```bash
.nova-venv/bin/python benchmarks/nova/batch.py R14 R15 R16 --name mosaic01 --run --open
.nova-venv/bin/python benchmarks/nova/coverage_audit.py ~/caseweave-exports/mosaic01/results.zip
```

coverage_audit.py 接受一个或多个成功的单题 D2 zip、批次 results.zip。批次缺少答卷的项单列，单独恢复的结果需另传入。每条输出单独保留，不混算恢复成本。只对 Delta 和 Mosaic 有关联规则。先校验材料摘要和原始选段，再按 D2 所选原文行计算。Delta 在 w21 以节点、token、trace 后缀配对入口灰格和分段记录，Mosaic 在 b17 以 port、job 配对复核异常和采集记录。两侧同键均须唯一。anomaly_keys 为异常键数，joinable 为现场可配对数，cited_pairs 为交接引用中完整保留的可配对数。fraction 无分母返回 null。它不计自然语言推断、汇总计数或单边样本的价值，不作为正确率。

### 登记新题

corpus.PACKS 绑定家族名、固定 zip 的 SHA256、存储方式和题号。paths 按题号/路径存放，objects 按 objects/文件摘要去重。manifest.json 映射题号至相对文件名和 SHA256，提取时只写入目标题目。每题必须有 ISSUE.md。压缩包仅包含可分发的 UTF-8 文本、源码及许可证。生成器、答案、补丁、编译产物、模型历史和任何敏感材料不得混入。先手工审核内容，路径校验无法识别正文中的答案。给同一题换数据时更新摘要，历史运行与新材料不能直接混用。

## 长调查保全与冷启动 D2 恢复

Windows DSH 的调查、清单补生成、补证和审核默认每次最长 10800 秒。可在 WSL 设 `export NOVA_DSH_TIMEOUT=7200` 改成两小时，或设为 0 取消本地调查超时。预检和 Codex 使用独立超时。长任务可能增加费用。不会自动重跑模型。WSL 超时不保证 Windows 子进程已经结束，请先核对再决定是否恢复。

- 每次正式 DSH 调用在结果目录创建 checkpoints/阶段名。每 5 秒检查约定输出文件，结束或异常时再保存一次。非空内容按 SHA256 去重，本地保留多个版本，index.json 列最新摘要、字节数、进程状态和耗时，versions.jsonl 列历史。文件名为原文件名加点和摘要。仅在本地另存可识别的 final.text 最终答复。没有保存原始工具流、思考流和 stderr。初始调查提示要求尽早写阶段性报告。对尚未写出、轮询间被覆盖、磁盘满或主机断电时尚未落盘的内容无法保证恢复。
- 存档独立于格式、字符数和交接限制。检查点是未经审核的原件，可能尚未写完或含有敏感内容。仅本机查看。导出时只选约定文件，执行大小、疑似密钥和编码检查，拒绝的文件保留在本机。单个报告交接和单文件导出上限 8000000 字节。JSON 交接文件仍执行各自大小和结构限制。
- 单独的 D/D2/D3 等封闭复审不将 DS 报告全文发给 Codex，报告超过 8000 字符告警保留。A 等涉及报告全文的对照流程仍有 8000 字符上限。引用、计算和终审提示预算照常校验，超限不自动付费。下游 DS 补证可能再次读取原报告。
- 对初审前停止的非 R7 冷启动 D2，可从 WSL 原结果目录或可信的单次 ZIP 导入。ZIP 需有根目录 run.json、usage.json、job.txt，和同一目录内完整的 ds-report.md、ds-refs.json、ds-review.json。不要传整个批次 results.zip。恢复会从固定题包重建材料、重验引用和完整 D2 提示。旧故障包如无原始摘要，只能证明当前材料通过校验，无法证明当时进程正常退出。保留原失败记录，恢复副本和续跑元数据中记录 recovery。恢复单独统计，不计作首次成功。

```bash
# 仅离线验证，打印可单独续跑的命令
.nova-venv/bin/python benchmarks/nova/recover.py ~/caseweave-exports/R14-recovery.zip
# 或直接核验，通过后授权一次 Codex D2，永不重跑 DSH
.nova-venv/bin/python benchmarks/nova/recover.py ~/caseweave-exports/R14-recovery.zip --run
```

## Harbor · R17–R19

这三题共用同一工单、产品树和对照窗口。分别在独立工作区做冷启动，不把前一题的报告或其他题的日志给下一题。它们是同一工程内的配对测试，统计时请单列该系列。

每题含 6,144 条多路记录、轮转日志和抽样回读。根据 Mesa、libdrm 和 Weston 历史源码改编，保留文件内的授权声明。缩减的 CPU 后端只编译选定路径，使用合成输入和模拟设备接口。未验证真机表现。补丁、真值及生成器不进入盲测目录。

在仓库根目录离线校验，第二行仅在准备好发起三个独立 D2 任务时运行。

```bash
.nova-venv/bin/python benchmarks/nova/batch.py R17 R18 R19
.nova-venv/bin/python benchmarks/nova/batch.py R17 R18 R19 --name harbor01 --model gpt-6-astra --run --open
```

同名批次跳过已启动题目。coverage_audit.py 只统计异常屏端键与桥接记录的唯一配对，不能据此判断根因正确。按题记录证据、定位和未观测环节，并单独记录模型用量。

## 长调查与断点续查（实验，D2）

普通单次调查与分阶段调查均在 checkpoints/阶段 下记录 events.jsonl 和 index.json。前者是逐行操作摘要，后者附 diagnostics，包含步骤、失败工具数、最近 16 次失败的类别、错误分类和上下文预警。只识别支持的 DSH 事件，未知类别保留 unknown。诊断不记录原始 stderr、参数、思考、模型文本或工具返回正文。导出包包含去掉工作路径的索引。原始交付物、final.txt 与本机检查点仍可能含敏感信息。trail.jsonl 只在工具请求有可匹配题包的相对路径时产生，路径并不证明读取成功。

默认用单步 inputTokens、cacheReadTokens 和 cacheWriteTokens 的和估算压力，缺少这些数据时才参考 totalTokens。NOVA_CONTEXT_WARN 默认 150000，按客户端计数口径调整。估算可能与服务端上下文不同，累计用量不代表窗口大小。首次越线立即保存已有文件并告警，阶段调查另提示客户端尽快交付。该提示需要客户端配合，事件被缓冲或没有 usage 时可能延迟或缺失。不会因预警强杀 DSH，也不会把它记为已证实的溢出。

独立入口 staged.py 适用于 R01 起的题包，不改变 batch.py 的单次基线。只预览请去掉 --run。以下命令仅调查，最多四次 DSH，不调用 Codex。

```bash
.nova-venv/bin/python benchmarks/nova/staged.py --case R17 --run
```

1. observe 记录异常与对照。trace 查实际路径。challenge 查反例和缺口。每轮新建工作区和客户端进程，交付 milestone.json，核验题包、路径、行号和锚点。每轮 1–8 段，合计最多 5000 字符。完整笔记保存在本地，下一轮每份笔记带前 2400 字及省略字数，传递全部核验摘录。未证明引用与结论语义一致。
2. synthesis 只读工单、汇总材料和冻结引用，不复制工程。输出报告与复核问题。Nova 离线重建 D2 输入。默认打印后续单次复审命令。在首次或恢复命令上显式追加 --review 可在通过后自动发起一次 gpt-6-astra medium 复审。复审失败可对调查目录使用 --from-ds，不需要重复调查。
3. 阶段按产物独立验收。验收失败时停止。使用下面的命令指定失败目录，新目录重新核验已完成阶段并跳过。当前未完成阶段重新开始，尽量带入经原文核验的失败草稿和最近尝试访问的文件名。无已写文件时无法恢复模型内部状态。旧单次任务没有 progress.json，无法直接转换。原目录保留。不要并发续跑同一来源。

```bash
.nova-venv/bin/python benchmarks/nova/staged.py --case R17 --resume ~/.local/state/caseweave-bench/nova-XXXXXXXX --run
```

progress.json 保存按阶段的用量和成功里程碑摘要。合计包括本次及继承的已记录失败尝试，未完成采样时查看 observed。系统突然关机可能缺少最后一次用量。每次 DSH 调用独立应用 NOVA_DSH_TIMEOUT。run.json 的 investigation 为 staged-v1，应与单次冷启动分开统计。


## 确定性核算和交付验收

D 系列与 E 系列的数字核算共用解析器。每个操作数都要有引用号、原文件行号和逐字匹配的数字。支持正负十进制整数、0x 十六进制、有限小数和 p/q。十进制每部分最多 20 位，十六进制最多 16 位。保留 div 向下整除，使用 ratio 做精确除法。算术不经二进制浮点，整数和布尔值沿用原 JSON 类型，非整数用精确十进制字符串或最简分数字符串。位运算、取模和整除仅接受整数值。核算不验证量纲、字段身份或因果关系。

单项核算失败时在原有位置标为 skipped，记录编号和原因，不转发无效操作数，也不填入伪造结果。原始请求保留在 DS 文件中。复审时查看 review.json 的 checks 和 validation.json 的 warnings。即使全部核算都跳过，也只能依据通过验证的原文复审。题包摘要、原文锚点、关键问题引用、任务归属、补证覆盖及硬预算仍须通过。

分阶段流程保留 progress.json 中每次调用的 exit 和 delivery。即使 DSH 非零退出，仍检查原始输入、交付物和检查点内容，验收通过即可继续。accepted 仅表示交付符合格式和来源要求，不保证结论正确。缺件、被篡改或格式错误会拒收。旧版存在 draft 的未完成目录可在 staged.py --resume 时显式加 --accept-draft，重验摘要、原始检查点和引用。普通 D2 及定向补证非零退出也要经过原有验收。其他组的首次调查及普通调用超时仍保留原有停止行为。

如果旧的冷启动 D2 在本地校验时中止，且已保留 testbed、三个 DS 文件和输入摘要，直接用 --from-ds 指向原目录。无需重新调用 staged.py。--validate-only 仅做离线检查，--run 才发起指定复审。重复执行 --run 会新建复审，未自动去重。
