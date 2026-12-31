# Caseweave 0.4.4 · DSH Web 接入指南（Linux 与 Windows + WSL）

日常只需说「用 Caseweave 调查日志里这次超时」。DSH 负责读项目，Caseweave 管理阶段、校验、存档与审批。只会创建 D2 待审批请求，批准前不启动 Codex 或 Claude。DSH 自身仍会使用你的 DeepSeek 额度。

## 1. 安装到 Linux 或 WSL

在运行 DSH 服务的 Linux 主机上，用同一用户安装。Windows DSH 用户在目标 WSL 发行版中执行。首次使用可先运行 `git clone https://github.com/mjyo233/caseweave.git ~/dev/caseweave`。升级前停止旧 Web 与 MCP，备份已有账本。下例使用默认账本，独立虚拟环境不会改 Nova。

```bash
cd ~/dev/caseweave &&
git switch feat/evidence-reconciliation &&
git pull --ff-only origin feat/evidence-reconciliation &&
python3 -m venv .cw-venv &&
.cw-venv/bin/python -m pip install . &&
.cw-venv/bin/python -I -c 'from caseweave import flow; from importlib.metadata import version; print(version("caseweave"))'
```

应打印 0.4.4。需要 Python 3.10+、venv 和 pip。若目录在 ~/Dev，请按实际大小写替换。已注册项目沿用原账本，无需重复 add。默认账本在 ~/.local/state/caseweave，必须放在项目之外。若原来使用 --home，下面每次都在子命令前指定同一路径。

从 0.3.x 或 0.4.0 升级时保留原项目和账本。同一账本的所有服务要一起升级，旧版无法统计一张票的多次预留。已复制到 Host 目录的 live.mjs 不会随 git pull 更新，多项目请按下节、单项目按第 5 节生成新目录并用新补丁重启 DSH Web。用新工单号验证 0.4。旧工单继续遵守原协议，重放旧票也不会自动生成新命题。

## 多项目日常使用

适合在一个 DSH Web 中来回切换多个本地工程。完成第 1 节后，一次性加载原生补丁。第 2、3 节的逐项目 MCP 配置用于旧模式，在新模式下请停用旧 Caseweave MCP 和模拟插件，避免模型选到固定项目的工具。原生工具直接复用 Python 调查、证据校验和 D2 账本逻辑，不接管其他 MCP 服务。

### Linux

在可信的仓库副本中执行，保留仓库和输出目录。新多项目补丁允许从空账本开始。自定义账本时 prepare 和管理命令都指定同一 `--home`。同一账本的项目共享每月预留和已登记支出，默认 300 美元。不同账本互不合并。

```bash
cd ~/dev/caseweave &&
dst="$(mktemp -d "$HOME/cw-host-XXXXXXXX")" &&
.cw-venv/bin/python -I integrations/dsh/prepare.py --all-projects \
  --output "$dst/host" --codex-model gpt-6-astra --usd 3 &&
dsh web --patch "$dst/host/live.patch.yml"
```

首次启用或升级时先关闭旧 DSH 服务。日后沿用打印的启动命令。以后在 DSH 打开另一授权工程并新建对话，无需手动 add、重建补丁或重启。旧版生成的补丁含插件副本，单独更新仓库不会升级已经加载的插件。

### Windows DSH 与 WSL

使用 WSL 内的 Python 和 CLI，确认 Windows 工作区能映射到实际路径，如 `/mnt/d/work/graphics`。准备命令将 `dst` 设为 Windows 用户目录下的独立目录（例如 `mktemp -d /mnt/c/Users/你的用户名/cw-host-XXXXXXXX`），并加 `--windows`。在 Windows 运行打印的 `dsh web --patch`。只接受当前发行版能往返转换的实际路径，尽量使用盘符路径。此操作无需把 Windows PATH 注入 Linux。

### 在聊天里使用

- 打开授权工程的本地实际根目录，新建对话说「用 Caseweave 调查 ISSUE.md」。原生工具依次为 `caseweave_start_investigation`、`caseweave_advance_investigation`，可用 `caseweave_recover_draft` 恢复草稿。调查完成后用 `caseweave_review` 请求人工选择。高级客户端只接收冻结 D2 简报，审批与费用边界见第 5 节。
- v0.4 新工单在复审成功后会引导 DS 以无参数的 caseweave_start_investigation 恢复，再用 caseweave_advance_investigation 完成本地修订。沿用本对话绑定，无需第二次审批。详见 [分级与修订](V04.md)。
- 同一对话恢复时说「继续 Caseweave 调查」或「复审这次调查」。首次成功启动或显式打开本项目 D2 时，账本将 DSH 会话 ID 的摘要绑定到项目与调查。无参数复审使用该调查的票，已完成只读回传，绝不按最近一张票猜测。若只想本地调查，明确说明「仅本地」。
- 一个对话对应一个工单。切项目或换工单时打开对应根目录并新建对话。新对话可说「用 Caseweave 恢复工单 ABC-123」或指定完整 D2 票号。同一项目内工单号必须能唯一识别目标。绑定防止误路由，不能替代本机账号权限隔离。
- 原生多项目模式提供上述四个工具、只读的 `caseweave_status` 和 `caseweave_delivery`，以及需要本人确认的 `caseweave_correct_decisions`。其他 MCP 接口如分支合并、手动验证仍按第 2、3 节单项目方式接入。原生模式不支持 SSH 远程工作区，不能在工作区之间搬运聊天记录。

### 明确请求调查与离线交付

需要在新补丁加载后新开对话。支持相应事件的 DSH 原生多项目 Host 会识别直接用户请求，例如「请使用 Caseweave 调查 `incident notes.md` 和 trace.log」或「Use Caseweave to investigate data/」。模型尝试先运行 Shell 或读文件时，Host 会要求它先启动调查。预检缺失时在本轮停止工具操作，补齐材料后重新发起。普通对话、工具输出和插件注入文本不触发这项检查。

这是针对明确句式的调用顺序约束。它不保证模型一定调用工具，也不替代 DSH 权限控制。建议用反引号括起含空格或无扩展名的路径，目录可带末尾斜线。入口只补齐紧随动词的简单路径列表，复杂描述仍需核对工具参数和材料覆盖。旧 Host 缺失事件时仍依赖模型选择。

模型回复中断时，在支持原生命令的 DSH Web 输入框键入 `/cw-result`，确认命令出现在列表中再执行。它直接读取当前项目的账本，不要求模型生成回答，不绑定会话，不审批、不提交。新对话使用 `/cw-result SAMPLE-01` 指明工单。长报告按底部提示翻页，例如 `/cw-result - 2` 在已绑定对话读取第 2 页。绑定其他工单的对话不能借此切换。

正文可能包含敏感信息，命令结果会进入 DSH 会话记录。页面显示本地保存状态，工具无法判断先前的聊天答复是否送达。若 Host 不支持命令或整个 Web 无法访问，使用下文的本地 delivery 导出。R20 测试菜单还可按 `r` 直接查看。请勿为读取已有结果重新复审。

### 更正已验收的原命题取舍

体验版升级后重新生成多项目补丁并重启 Web，沿用原账本与原工程。新会话先说「用 Caseweave 恢复工单 ABC-123，只展示逐题对账，不复审」，把示例工单号换成实际编号。核对每条原命题。复审反驳（`refute`）且你也认为原命题不成立时，正确值是 `reject`。若本地有意支持该命题，则保留 `accept` 和 `conflict`。[四种组合](V04.md#044-体验版--原命题取舍与一次更正)

确认确有误填后，在已绑定会话中说「请用 Caseweave 把第 1、2、3 题的原命题取舍从 accept 更正为 reject。一次列全给我确认，不重新调查或复审。」按实际情况调整题号和方向。卡片列出工单、原票、命题及更正前后值。取消、跳过或确认过期都不写入更正。不要为消除冲突自动改判。

`caseweave_correct_decisions` 只接受当前 `revision` 和 `changes`，例如 `[{"id":1,"previous":"accept","decision":"reject"}]`。每份已验收修订只能确认一次，可同时改 1–3 题。仅更正有明确命题及有效结构化复审的取舍标签。既有引用仍须符合更正后的要求。不能改写理由、报告或证据，不启动高级模型。更正后可说「只读展示逐题对账和更正记录」，也可在审计页查看。原始草稿始终保留更正前的值。

### 首次自动注册与停用

新生成的多项目补丁在 `caseweave_start_investigation` 同时收到新工单号和非空问题时，按 Host 当前本地路径注册，材料预检和会话绑定失败会回滚。工具说明要求 DS 仅在用户明确请求调查时发起。桥接不读取聊天原文，无法独立验证自然语言意图。状态查询、取交付、复审、仅凭工单号恢复都不会建项目。需要预先限定工程时，生成补丁加 `--registered-only`，用 `caseweave add` 指定项目。

优先沿用同一路径已有项目名。新项目采用目录名，同名或不合规时使用带后缀的合法名称，以回执中的 `project` 为准。首次调查的本地审计事件包含项目名、根路径和会话摘要，导出时注意脱敏。拒绝远程工作区、非规范路径、符号链接、已注册工程的父子目录及与账本、补丁或外部材料重叠的目录。外部别名仍须手动授权。

本人可在可信终端运行 `caseweave workspace disable 项目名`，用 `caseweave workspace enable 项目名` 恢复。仅停用该自动登记项目的多项目入口，保留根路径占位、工单和费用记录。不会终止已启动进程，也不更改 DSH 文件权限、其他入口或资产授权。

| 返回状态 | 本人操作 |
|---|---|
| `unregistered_workspace` | 恢复时打开原项目。新工程可明确发起调查，旧补丁或仅限已注册模式须先 add。 |
| `workspace_disabled` | 本人核实项目后按需恢复多项目入口。 |
| `session_mismatch` | 回到原会话，或在目标工程新建对话。 |
| `unbound_session` / `ticket_mismatch` | 按当前项目工单号恢复，或检查完整 D2 票号。 |
| `not_ready` | 当前工单尚无 D2，检查综合或本地未决报告。 |
| `wrong_workspace` / `path_mismatch` | 核对本地根目录与发行版。独立测试按提示打开指定目录，单项目补丁不自动扩展授权范围。 |

### 工作区外的只读工程材料

工单与账本仍绑定当前项目。工作区外的源码、符号表等需要两层独立授权，均由本人控制。

1. 在 DSH 宿主允许对指定目录进行只读检索。Caseweave 不改变宿主权限，也不能确认宿主是否已允许读取。宿主不支持限定读取时，可由本人将获准的最小文本副本放进项目。
2. 在可信终端给同一账本中的项目登记可取证目录。别名只在该项目有效。授权允许 Caseweave 独立从该目录读取、冻结引用片段。这些片段有可能进入之后人工批准的复审简报。请仅登记可以这样处理的材料。

例如已注册项目 `graphics` 的根目录是 `/work/graphics`。在 Linux 或 WSL 内运行以下命令，无需重启已升级的多项目 Host。

```bash
.cw-venv/bin/caseweave asset grant graphics kernel /src/kernel
.cw-venv/bin/caseweave asset grant graphics symbols /symbols/gpu
.cw-venv/bin/caseweave asset list graphics
```

Windows DSH + WSL 请在 WSL 用实际绝对目录（如 `/mnt/d/sdk`）登记，并在 Windows 另行限定读取对应目录。别名用英文数字开头，可含点、短横线或下划线。授权根不得为系统根、本人主目录、符号链接或与本账本和已注册项目重叠。插件目录也须放在资产之外。

- **启动。** 对 DS 说「用 Caseweave 调查 ISSUE.md，结合已授权的 /src/kernel（@kernel）和 /symbols/gpu（@symbols）。」工具传 `materials=["ISSUE.md","@kernel","@symbols"]`。预检只检查路径，不递归枚举或读取正文。模型不得猜测别名、传绝对路径或自行执行授权命令。
- **查找与引用。** DS 通过宿主仅在已授权范围内只读检索。Caseweave 用 `sources=[{"file":"@kernel/lib/task.c","start":8,"end":10,"anchor":"dispatch"}]` 重新读取精确片段。路径首字符 `@` 保留给别名。外部引用不跟随符号链接，拒绝隐藏路径、特殊文件和多重硬链接。只保留别名路径及已提交的内容，请避免向问题正文或草稿写入敏感路径。
- **中途追加。** 缺少权限时说明具体目录、用途，仅按宿主能力申请该目录只读访问。遇到 `asset_not_authorized` 时停止读取此资产，由本人登记别名。授权完成后同一会话说「用 @symbols 继续原工单」，恢复工具可传 `materials=["@symbols"]` 并省略 issue，新会话需另给原 issue。拒绝时把缺失材料记录为证据缺口，继续可做的工作。不得扩大目录或申请全盘访问。
- **撤销。** 本人执行 `.cw-venv/bin/caseweave asset revoke graphics symbols` 并另行撤销宿主权限。之后无法用此别名抓取新材料，已冻结的原文和待审批票仍保留。目录替换或迁移请用新别名，同一项目的旧别名不可改绑。
- **恢复失败。** 工作区、账本、会话或工单不匹配时立即停止。不要搜索账本、跨项目探测、切换旧 MCP 或申请提权。工程材料授权不能用来找回账本。

### 0.4.4 恢复与交付

升级后，重新生成并加载与后端一致的原生补丁。已有待审批或已完成的票沿用旧的冻结简报。无需重新调查、重建票或重复批准。

- 新会话先说「用 Caseweave 恢复工单 SAMPLE-01，只交付已有结果，不修改、不复审」。换成实际工单号。若已获答复，调查、复审和修订分别展示。DSH 自身仍会使用模型额度。
- 已绑定会话可用 `caseweave_delivery` 读取摘要。指定 `section` 为 `report`、`review`、`draft`、`errors`、`validation`、`usage`、`amendment`、`facts` 或 `reconciliation`。长文本按 `next_offset` 分页，单页最多 8000 字符。原始拒绝记录与当前规则重新检查的结果分开保留。
- 调查详情页支持「导出交付 JSON」。草稿始终标明未验收。离线读取无需 DSH、项目原文件或 CLI 登录。安装 0.4.4 后，在可信目录用以下命令，替换账本目录、调查 ID 和已注册项目名。

```bash
(umask 077 && caseweave --home "$HOME/.local/state/caseweave" delivery "$INVESTIGATION_ID" --project "$PROJECT" > delivery.json)
```

交付状态独立于付费票状态。已调查为 `investigated`，复审已返回为 `reviewed`，中断后存在未验收修订为 `revision_draft`，修订有拒绝记录为 `reviewed_with_gaps`，修订通过为 `revised`。两次修订被拒后，回执以 `pause_revision` 提醒 DS 交付已有成果、暂停自动提交。用户仍可明确要求继续修订。此提示无法阻止 Host 自行重试网络请求。离线导出不包含连接配置和 CLI 会话标识，正文及草稿仍可能包含敏感信息。

### 0.4.2 环境检查、恢复与离线统计

升级后重新生成多项目补丁，停用旧的单项目调查 MCP 和模拟插件，重启 Web。新建对话说「检查 Caseweave 当前环境」。`caseweave_status` 只读检查版本、项目、客户端路径可用性、预算和会话进度，不校验登录或模型权限。工具列表不可见时 `tool_check=unknown`，请人工确认没有重复插件。遇到冲突或工作区错误先停止。Caseweave 只能拦截自己的工具，无法限制 DSH 的其他 Shell 工具。不要为寻找材料批准跨项目搜索或提权。

- 「用 Caseweave 调查 ISSUE.md」应在读取前预检。新工单的 `materials` 接受 1 到 24 个项目内相对路径或已授权外部材料别名路径，纯描述可省略。材料缺失请在正确项目补齐，按提示重新发起。
- 0.4.4 体验分支会在新调查中单独跟踪点名材料。启动时把文件或目录列入 `materials`，调查中可追加，累计去重后最多 24 项。预检只登记路径。综合前把相关摘录记入 `sources`，关键原文列入相应的 `pivots[].refs`。纯文本问题不会自动提取任意文件名，仅在省略材料时兼容直接点名根目录 ISSUE.md 的部分问法。
- 在 `material_coverage` 中，综合前的 `unrecorded` 表示没有摘录，`recorded` 表示已取证。冻结后区分未取证、已取证但未送审（`unsent`）和已送审摘录（`sent`）。目录有一份摘录即可计入，不能代表整目录或全部需求已覆盖。即使每题都是 `declared_covered`，仍需核对点名材料。缺口会提示，不阻止建票。D2 简报的 `material_gaps` 仅附缺口数量，不自动附加文件路径或正文，已冻结的证据保持不变。
- 中断后在原对话说「继续上次 Caseweave 调查」。默认返回当前阶段和增量。若出现 `pending_draft`，先用 `caseweave_recover_draft` 分页读取未验收原稿，再修正提交。确需历史时用 `start` 工具的 `detail=true` 恢复原视图。聊天摘要不代替账本原文。
- 审批卡仅批准指定客户端的一次复审。预留金额等待对账，不能当作实际花费。切换客户端需再次批准。

在安装目录运行以下只读命令。自定义账本时在 doctor 前加 `--home 账本路径`，将 graphics 换成已注册项目名。

```bash
.cw-venv/bin/caseweave doctor --project graphics
.cw-venv/bin/caseweave report session.zip investigation.json d2.json
```

report 使用本地 DSH 会话导出 ZIP、同一调查的分阶段 JSON 和已完成的独立 D2 JSON。按工单、简报和回执核对。DS 统计覆盖整个会话，建议一案一会话。高级模型仅统计匹配票。重试事件单列，缺失用量不补零，时间包括人工等待。请勿将原始导出上传到公开 issue。

### 0.4.1 复审中断后继续

先按上文重新生成 Host 补丁并重启 DSH。只更新 Python 包或沿用旧补丁无法启用第二张卡。原生多项目、单项目和隔离测试均支持。单独配置 stdio MCP 不提供聊天内审批。

1. 例如 Claude Code 提示额度不足。卡片会显示上次调用、可能原因、原预留、本月可用金额和同一份简报的指纹。核对原进程已停止、费用风险和新客户端的数据授权后，选择「切换并批准一次 Codex」。这会立即按卡片指定的模型和金额新启动一次 CLI。原调查、证据、计算和问题全部复用，不发送上次客户端的错误信息。
2. 想等额度恢复，选「稍后继续 · 保留本票」。之后在原对话说「继续复审」，重新选择客户端。新对话可说「继续复审 D2」并附完整票号。也可以选择「仅让 DS 继续核查」或「结束并保留报告」。这些选择均不调用高级模型。不会定时重试，DSH 自身的对话仍消耗 DS 额度。
3. 每次工具调用最多展示两张卡，每张卡最多授权一个 CLI 进程。再次失败就停止。没有有效审批、项目或会话变化、票已运行或已完成时不会重复启动。已完成票只读回传。检测到策略拒绝或权限限制时停止本票派发，先核对授权。错误分类只作提示，未知故障须核对原客户端。没有客户端时不提供批准选项，额度不足时按本补丁的预算策略处理。
4. 在审计页打开原 D2 查看「D2 调用记录」或导出 JSON 的 attempts。每次记录编号、模型配置、简报 SHA256、批准与运行时间、结果或错误类别、可取得的用量和费用。CLI 原始报错不写入审计。上次预留 3 美元、切换再批准 3 美元，两次未结算合计占用 6 美元。按各自批准月份计入共享账本，逐次选编号登记真实费用。只有确认未收费才填 0。没有账单时保留预留，用量未知不能视作免费。
5. 已显示 failed 的票直接在聊天恢复。若客户端异常退出后票仍为 running，先核实进程已停止和账单，再由本人执行 `caseweave recover TICKET --attempt N --confirmed-stopped`，用实际票号和调用编号替换占位符。此命令只标记中断，保留预留，不发起调用。旧版单次调用编号为 1。旧失败票首次重新批准时须能核对原审批与失败事件，历史未记的启动时间仍为未知。

## 2. 单项目注册与连接配置

### Linux 原生（包括 DSH 本身在 WSL 中运行）

在仓库根目录运行。示例项目仅注册一次，路径由命令打印。

```bash
sample="$(mktemp -d "$HOME/cw-sample-XXXXXXXX")" &&
printf 'normal request=A elapsed=18ms\nslow request=B elapsed=73ms\n' > "$sample/timing.log" &&
printf '%s\n' "$sample" &&
.cw-venv/bin/caseweave add sample "$sample" &&
.cw-venv/bin/caseweave config sample
```

实际工程把下面的 /work/graphics 换成 DSH 所在主机上已授权的项目根目录。每个工程单独注册，已注册时只执行 config。

```bash
.cw-venv/bin/caseweave add gfx /work/graphics &&
.cw-venv/bin/caseweave config gfx
```

默认配置直接调用虚拟环境内的 Python，不需要激活环境、Windows 互操作或 PowerShell。浏览器即使开在 Windows 上，只要 DSH 服务运行在 Linux，就使用此配置。

### 可选：Windows 上运行 DSH，Caseweave 在 WSL

在 WSL 里生成配置。两边需能访问相同文件，下面以 Windows D 盘为例。

```bash
.cw-venv/bin/caseweave add gfx /mnt/d/work/graphics &&
.cw-venv/bin/caseweave config gfx --windows
```

Windows 方式使用 C:\Windows\System32\wsl.exe 和当前 WSL 发行版，携带绝对路径、分开的参数和虚拟环境 Python。无需依赖 WSL 的 Windows PATH。Windows 启动 WSL 的默认 Linux 用户应与安装时相同。安装路径或发行版改变后重新生成。

## 3. 在 DSH Web 中添加 stdio MCP

打开对应工程，进入 MCP 服务器设置，新增本地 stdio 服务。不同版本的菜单名称可能不同。上一步输出是单个 Cordis 插件条目的 JSON 表示。若界面按字段添加，按下表填写。

| 字段 | 取值 |
| --- | --- |
| 服务器名 | config.serverName |
| 传输 | stdio |
| 可执行文件 | config.command，Windows 界面中反斜杠只写一次 |
| 参数 | config.args，保持数组顺序，含空格的路径仍是一个参数 |
| 环境变量 | 无需给 Caseweave 传 DS 或高级模型密钥 |

若使用 Cordis 配置，把生成的完整对象作为现有插件列表的一个元素，保留 id、name、config，勿覆盖现有列表。JSON 对象也可作为 YAML 的行内映射，置于列表项的 `- ` 后。两种方式选一种。参考 [DSH MCP client](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-client/README.md)。

每个项目配置一个服务器，仅对相应工作区启用。避免同时暴露无关项目。重载 MCP 或重启 DSH 并开启新会话。工具列表应出现带服务器前缀的 start_investigation、advance_investigation、recover_draft。服务器只管理调查，DSH 本身仍需相应的文件读取权限。保留 DSH 自己的工具授权策略。

## 4. 在 DSH 发起调查

在 DSH Web 打开第二步打印的 Linux 示例目录（Windows DSH 用户可在已注册项目中用同样的两行示例日志验证），发送一句话。

> 用 Caseweave 调查 timing.log 里的耗时差异，工单 SAMPLE-01。

- 检查首先调用 start_investigation，随后按阶段提交。如打开可选审计页，应看到「调查中」、原始提交、原文及核算。期望差值 55 ms。两行日志不足以证明原因。
- 正常完成时应有本地调查报告和一张 D2 待审批票，预留为零。材料耗尽主动停止时仅有本地未决报告。示例不需要付费，可在终端按 p 预览后回车退出。
- 如果当前 DSH 版本未注入服务器指令，在项目级常驻指令中一次性加入「用户要求 Caseweave 调查时，先调用本项目 start_investigation，按 next 连续调用 advance_investigation，综合后按 next 提供原生复审选择，禁止代批。」若工具列表都没有，先排查服务器和项目启用范围。
- 日常可说「用 Caseweave 调查这次启动失败」或「用 Caseweave 查这份报告，只要本地结果」。需要继续时说「继续 Caseweave 工单 SAMPLE-01」。新调查使用新编号，避免意外复用已关闭的目标。

新调查的 start_investigation 返回 protocol_version=4。各阶段 next 会提示材料、边界、反证、RCA 分级和可证伪命题。即使没有服务端源码，也可以交付已定位的区间和下一步验证。用户无需手填 JSON。见 [v0.4 审计说明](V04.md)。

## 5. 在聊天窗口批准一次真实 D2

原生插件通过 DSH Host 的单选卡片征求决定。MCP 仍只管理调查，不能批准。无需启动 Caseweave Web 或开放新端口。旧的 `caseweave_review_demo` 只处理模拟数据，勿同时载入。

### 单项目 MCP 配合原生复审

多项目模式已包含复审，请勿再加载单项目补丁。使用单项目模式时先按上文升级 MCP，确保账本和项目相同。在可信的仓库副本运行以下命令，保留此副本以及生成的目录。若使用自定义账本，两个命令均需指定相同的 `--home`。CLI 需要在当前环境已登录。准备命令只检测 PATH，无法确认账户、路由或额度。

```bash
cd ~/dev/caseweave &&
dst="$(mktemp -d)" &&
.cw-venv/bin/python -I integrations/dsh/prepare.py --project gfx \
  --output "$dst/host" --codex-model gpt-6-astra --usd 3
```

Windows DSH 连接 WSL 时，在 WSL 中将 `mktemp -d` 换成 `mktemp -d /mnt/c/Users/你的用户名/AppData/Local/Temp/cw-XXXXXXXX`，准备命令加 `--windows`。准备程序会生成使用 Windows 绝对路径 wsl.exe、指定发行版及 Python 的启动参数。高级客户端仍在 WSL 运行。生成物不复制登录凭据，依赖本机登录和运行时环境。Windows 启动的 WSL 进程不一定继承交互终端的代理、API 环境变量或 shell 函数。

1. 退出旧 DSH Web 服务，在运行 DSH 的系统执行打印的 `dsh web --patch ...`，打开打印的项目根目录，新开对话。一次只加载一个项目补丁。补丁对该 Host 可见，但审核时要求当前本地工作区根目录匹配。禁用不相关 MCP，尤其是同名测试项目。
2. 说「用 Caseweave 调查 ISSUE.md」。新调查综合成功后，MCP 的 next 引导 DS 交付本地结论并调用一次 `caseweave_review`。如果只要调查，首句加「仅本地，不复审」。若 DS 没有调起卡片，可说「调用 caseweave_review 复审这张票」并附完整票号。单项目未指定时仅匹配本项目唯一待审或失败 D2。已完成的票指定原票号只读返回结果。
3. 卡片展示项目、工单、票号、摘要指纹、材料规模、问题和待验命题预览、可用客户端、模型和预留。问题文字来自项目，不能充当授权。敏感项目先在审计页检查简报全文。选择「结束并保留报告」或「仅让 DS 继续核查」均保留待审票。后者让 DS 在当前对话继续查缺口，原报告和简报冻结不变。跳过、自填、超时或切换项目都不会批准。
4. 选择「批准一次 Codex」或「批准一次 Claude Code」并提交，才会启动相应 CLI。只发送冻结简报，沿用全新临时目录。工具把答复、逐题判断、补证建议和用量摘要返回当前 DS 对话，用于比较分歧和给出最小验证。结构异常时保留原文，聊天只返答复前 8000 字符并标记截断。完整答复和事件在本地账本。日常项目的新票会引导 DS 用原 issue 恢复并在同一工单提交修订，不再弹卡。检查 needs_revision=true 后有一次成功的 advance_investigation，以及审计页的「综合修订」。若聊天中断，发送「继续 Caseweave 工单 SAMPLE-01，完成复审后的综合修订」，替换为实际编号。DS 是否调用工具及如何归纳由 DSH 和模型决定。
5. 模型可用 `--codex-model` 和 `--claude-model` 固定，`--usd` 设置一次预留。未指定按同项目相应客户端最近成功设置，首次为 CLI 默认模型、3 美元。找不到对应 CLI 时不提供该客户端选项。准备时记录 CASEWEAVE_CENTS 月限额和可执行搜索路径，变更后重新生成。批准时在同一写事务重新核对材料、状态和余额，重复提交最多启动一次。单个客户端可能发起多个请求，预留无法保证实际费用上限。
6. 选择时限 180 秒，CLI 时限 900 秒。批准后断开页面可能继续计费。勿重跑或新建替代票，重连后按原票号查状态。只有仍显示 running 且已核实中断的票才使用 recover。没有自动重试、自动切换供应商或后台向新会话推送。

**新版普通 DSH 补丁的月预留额度默认为软限制。** 卡片展示本地月限额、已对账、未结算预留、剩余、本次预留和预计累计超出金额，不查询供应商账户。若本月已超 1 美元，本次预留 3 美元，卡片显示预计累计超出 4 美元。只有本人明确选择对应客户端的「超预算，仍批准一次」并提交，才会发起这一次调用。预算快照变化会使超预算选择失效。恢复或切换客户端需要重新批准。超支金额和选择原因随调用记录保存，月限额不变。状态中的 `budget.remaining` 可以为负。实际费用仍需按账单逐笔登记。

**需要关闭高级复审时**，使用 `CASEWEAVE_CENTS=0` 运行准备命令，同时加 `--hard-budget`。单独把月限额设为 0 仍允许显式超预算批准。硬限制只约束该补丁的本地预留。旧配置和独立回放票沿用硬限制，终端和审计页没有超预算批准入口。更换策略请用新输出目录生成补丁并重启 DSH Web，勿同时加载新旧补丁。升级后可用 `caseweave_status` 核对 `auto_register` 和 `soft_budget`。

**权限边界。** 卡片只从 Host 原生问答取选择，DS 工具参数仅允许票号。Host 与 Python 之间是私有标准输入输出，受信任的本机进程可以直接操作账本和 CLI。不要给模型任意 shell、账本、启动文件、密钥或浏览器控制权限。脚本、补丁和账本放在工作区外。只向授权端点交付允许外发的材料，返回意见还会进入 DSH 聊天历史和 DS 上下文。

### 复用已有调查做隔离测试

在原账本之外准备两个不存在的新目录。以下示例使用 Linux。Windows 按上一节调整输出目录和参数，账本仍在 WSL。复用只需 Python 3.10+ 标准库和仓库代码，无需为测试工作区安装 MCP。

```bash
tmp="$(mktemp -d)" &&
CASEWEAVE_CENTS=300 python3 -I integrations/dsh/prepare.py \
  --replay "$INVESTIGATION_ID" --source "$ORIGINAL_HOME" \
  --home "$tmp/state" --output "$tmp/host" --codex-model gpt-6-astra --usd 3
```

使用完整的调查 ID 和含 cases.sqlite3 的原目录。只读提取已完成调查的快照和步骤，从冻结原文重算，要求重建简报与原 D2 完全一致。新调查和新票均重新编号，不复制旧复审答复、授权、费用、会话或草稿。来源不唯一、简报变化或目标已存在时停止。检查新账本目录中的 D2.prompt.txt。测试票锁定在新工作区，向 DS 说「仅调用一次 caseweave_review，不传参数，不重新调查，等我选择后汇总复审结果」。一次准备只生成一张票，断线后沿用原补丁。测试账本独立计数，不共享原账本月限额，实际费用仍计入同一供应商账户。

新建独立测试的工作区名包含项目名、D2 和随机后缀，旧测试仍沿用原路径。若之前已生成独立测试票，在仓库副本执行下列命令恢复补丁。将 TEST_HOME 设为原测试账本目录，输出目录必须是新的。Windows DSH 需要将输出放在 Windows 本机并加 `--windows`。

```bash
dst="$(mktemp -d)" &&
CASEWEAVE_CENTS=300 python3 -I integrations/dsh/prepare.py --resume-test \
  --home "$TEST_HOME" --output "$dst/host" --codex-model gpt-6-astra --usd 3
```

恢复只为原票生成配置，不创建新票、不修改审批状态。只接受一个项目、一张 D2 且有只读复用记录的测试账本。保留原工作区和账本，打开打印的准确目录。测试补丁在错误工作区会将预期的测试路径作为工具提示回传到 DSH。不要在敏感对话中加载测试插件。

## 6. 终端快速复审（可选，无需开端口）

只要 DS 调查时，看到结果即可结束。需要第二意见时，在运行 Caseweave 的 Linux / WSL 本人终端复制 DSH 返回的指定票命令。无需复制票号到浏览器。也可在仓库目录执行：

```bash
.cw-venv/bin/caseweave review
```

- 只有一张 D2 时直接显示，多张先选序号。可传 `--project gfx` 或指定复审票唯一前缀。核对问题与授权范围，p 查看实际请求全文，回车退出并保留票。切勿将审批命令交给 DS 代执行。
- 输入 1 批准一次 Codex，2 批准一次 Claude Code。首次使用各 CLI 默认模型、预留 3 美元。按 m 切换模型 ID 或改预留，或在命令行附加 `--codex-model gpt-6-astra`、`--claude-model 模型ID`、`--usd 2.50`。设置不产生调用。每个项目、每个客户端自动沿用最近成功的 D2 模型参数和预留，包括 Web 批准的记录。空模型参数继续使用对应 CLI 当时的默认值。
- 复审后终端显示答案并写回原账本。在 DSH 说「读取这次复审结果」或指定 issue。用户仍需发起读取，DSH 不会自动收到推送。
- CLI 需要在该终端 PATH 上并已登录。仅支持交互式 D2 新简报，禁止管道确认。使用自定义 --home 或 CASEWEAVE_CENTS 时，终端和 Web 须用同一账本和月限额。预留不是实际费用，账单结算、退回和完整审计仍可按需打开 Web。中断或失败请先核对状态和计费，切勿直接重试。

### 可选的 Web 审计与复审

在安装 Caseweave 的 Linux 或 WSL 主机上另开终端，进入仓库目录，长期运行下列命令。若要用 Codex 或 Claude，先在这个终端确认对应 CLI 的 PATH 和登录。

```bash
.cw-venv/bin/caseweave web
```

在浏览器打开打印的完整地址，保留 # 后的凭据，不要分享。与 MCP 通过同一 SQLite 账本通信。

若 Linux 主机在远端，保持服务仅监听回环地址。在本机用 `ssh -N -L 8731:127.0.0.1:8731 用户名@主机` 转发默认端口，随后访问打印的完整地址。

1. 选 D2 独立复审，查看「请求全文」。核对问题、命题及前提、反事实、原文、数字与授权范围。措辞、路径和选材仍可能暗示结论。DS 的内部报告和草稿留在本地账本。
2. 选择 Codex 或 Claude Code，填写可用模型 ID（例如 gpt-6-astra）和预留金额，点击「批准并调用一次」。D2 禁用项目目录与旧会话。一次审批最多启动一个 CLI 进程，实际请求次数取决于客户端。临时目录与工具配置不提供系统级隔离。
3. 结果出现后回到 DSH 说「读取这张复审票的结果，核对反证，只补缺口」，附票号。不会自动向聊天注入结果。每次新增复审仍需批准。默认每月共享 300 美元预留，按账单手工登记，无法硬封顶。失败先对账，不自动重试。

## 7. 离线补建历史 D2

先停止旧版审计服务并备份账本。使用原调查票的完整 id（非 issue 或文件名里的短前缀）。自定义账本将 --home 放在子命令之前。

```bash
.cw-venv/bin/caseweave --home "$HOME/.local/state/caseweave" backfill-d2 调查完整ID
```

命令只读取本地账本中的冻结证据、已验收报告和计算。对 0.3.0 本地交付会追溯已验收的综合提交和它明确引用的原始草稿，恢复原问题。若原问题缺失、草稿不匹配或核算异常，停止并保留原状。未完成、提前停止的调查不能补建。多次运行返回同一张票，包括已退回或执行过的票。不会调用 DS 或高级模型。新建结果应为 created=true、status=pending。审批前检查完整请求。

从 0.3.1 起，完成综合时总会准备本地待审批包。旧参数 local_only 不再跳过建票。旧协议未提供 pivots 时使用一个通用证据问题。0.4 新调查必须提交关键问题和待验命题，纯描述问题可说明无命题的原因。提前以 stop 结束仍只生成未决报告。建票不占预算，只有用户批准才调用外部 CLI。

新工单的 D2 v3 按命题依赖选证，保留核算依据与缺口。见[分级、选证与交付说明](V04.md)。旧票仍按原规则重建。必需引用本身放不下时，请减少问题引用并复用原稿。程序重排结构化引用，问题文字请避免写死 E 编号。审批前请确认内容覆盖关键判断。

## 恢复与边界

- observe 收集事实，trace 要求实际路径、前提和计算或免算理由，challenge 要求竞争解释、检验与缺口，synthesis 提交报告与关键问题。阶段由 MCP 验收，DSH 决定是否调用工具。不会自动接管聊天、创建四个独立会话或后台继续已中断的 DS。
- 原文限项目内或已授权的外部目录内非隐藏、非符号链接的 UTF-8 文本。使用相对路径、1 起算行号、每段至多 50 行、至少 4 字符锚点。本地允许 256 段、512000 字符（含定位与行号）及 128 项计算，相同快照去重。D2 限 24 段、16000 字符、1–3 个问题、6 项计算，完整提示上限 24000 字符。报告不受该上限限制。只核算字面值，不验证单位、时钟、变量语义或字长。
- 只要有效工单的提交到达 advance 处理函数，就先保存原始数据，再验证。失败读 error、draft，按当前 revision 修正，可用 reuse_draft 指向同一版本原始对象并替换错误字段。recover_draft 按页读取，审计页可导出 JSON。已收原文冻结，若发现选错证据，另开工单重新选材。无法恢复未发送的上下文、传输失败或磁盘写入失败的内容。
- 调查、草稿、原文、路径和票据可能含公司机密，勿提交到公共仓库。只在经授权的项目、服务与模型间传递材料。原始提交也会持久化，不要提交密钥。
