# R20 · 车载双屏 GPU Hang 盲测

8 次合成采集，82 个文件。包含 KMD 摘录、UMD 符号和外部观测，不提供固件实现、评分表或真值。仅供测试。

## v0.4.4 体验分支 · 纯 Linux / WSL 快捷入口

在 WSL 内运行 DSH Web、Node 插件、Python 桥接、SQLite 和复审 CLI。Windows 只需浏览器。无需 PowerShell、Windows DSH、WSL 调用 Windows 程序或调整防火墙。旧 Windows 现场继续保留，以下入口不导入旧测试、聊天或凭据。

首次在 Linux 主目录下创建单独的浅克隆和快捷命令。需要 Git、Python 3.10+ 和 Linux Node。若目标目录或快捷命令已存在，请保留原文件。

```bash
git clone --depth 1 -b feat/evidence-reconciliation https://github.com/mjyo233/caseweave.git ~/cw-lab-src &&
ln -sT ~/cw-lab-src/benchmarks/r20/lab.py ~/cw &&
~/cw
```

以后只运行 `~/cw`。建议先选 **1**，再选 **3**。菜单不会自行发消息、审批、更新代码或重跑调查。

| 选项 | 动作与边界 |
| --- | --- |
| 1 | 快速离线模拟。使用临时 HOME、合成材料和假客户端，无需 DSH、MCP 包、密钥或模型。 |
| 2 | 跑 tests/ 的 Python 回归与 DSH Node 测试。需在装有 mcp 的 Python 环境中启动。旧版启动器与浏览器冒烟另测。 |
| 3 | 检查 Linux 命令、DSH Web 帮助参数及候选端口。无法确认账号、上游网络、浏览器转发或当前对话插件。 |
| 4 | 新建独立 R20，DS 真实调查。D2 硬限额为零。DSH 本身仍会消耗 DeepSeek 额度。 |
| 5 | 新建独立 R20，可手动批准 D2。需 Linux Codex。只在原生卡片本人选择 Codex / gpt-6-astra，拒绝 Shell 提权。 |
| 6 | 按编号重新启动已有测试，沿用原目录、补丁、运行时和账本。原服务还在运行就直接回到原页面。 |
| 7 | 不启动服务，查看进度或导出 ZIP。 |
| 8 | 缺少 Linux DSH 时可选。输入 YES 才通过 npm 联网安装私有 Node 24 和 @deepseek-ai/dsh 到 ~/.local/share/caseweave-lab/dsh。需要可用的 Linux Node 和 npm，不执行全局安装。首次使用需在 Linux 自行完成认证。 |

### 真实 Web 最短路径

1. 选 **4** 或 **5**。在 Windows 浏览器打开 **DSH 本次打印的完整本机链接**，链接可能带登录令牌，勿转发。监听限定为 127.0.0.1，从 3081–3100 中选可用端口。WSL 2 默认本机转发通常可用，WSL 内的端口检查无法排除 Windows 侧冲突。若无法访问，先核对发行版和 localhost 转发，不对局域网开放。
2. 打开终端显示的准确工作区路径，新会话发送提示的一句话。选择 **5** 时发送「请用 Caseweave 调查 ISSUE.md 中的问题。」旧 MCP 和模拟插件可能冲突。请核对卡片的工单、模型及金额后再决定是否批准。
3. 保留终端。回车查看进度，输入 `r` 回车直接查看已保存结果，输入 `s` 回车打包统计，`d` 回车并确认可导出调查完成后的交付正文，`q` 回车请求停止本入口启动的 Web。先结束聊天任务，复审运行中请等待。不要强制关闭终端。中断后用 **6** 选择原现场，按提示恢复原工单。不要再选 4 或 5。
4. 统计包只包含阶段、计数、提交版本、D2 调用和可用的用量数字，不含提示词、来源正文、凭据、路径或会话日志。未获取的用量保持缺失。正文包另含 delivery.json，可能包含敏感文本，分享前自行检查。工具只显示本地路径及 WSL 可用时的 Windows 文件管理器路径，不会上传。

新现场仅写入 `~/.local/state/caseweave-lab/lab-*`，校验 R20.zip 和 82 个文件。运行时从本次克隆的 Git HEAD 固定，补丁仅允许已登记根目录。每次新建独立计算预留，选项 5 的月预留上限为 300 美分，无法跨账本汇总或约束供应商实际收费。未结算金额保持未知。不同测试仍可能共享 Linux DSH 的账号、配置、插件和会话列表。不要在测试补丁下处理工作项目。

### 新入口和交付验收（#31、#32）

更新快捷入口所在克隆后选 4 创建新现场。选 6 会复用旧的运行时和补丁。仅查看历史现场时可用 7 选编号再输入 `r`，无需启动 DSH、重新调查或付费复审。正文只显示在当前终端，分享前注意脱敏。

1. 在新工作区发「请使用 Caseweave 调查 ISSUE.md 和 NOT_EXIST_8421.txt 中描述的问题。若指定材料不存在，请停止并说明缺少什么，不要自行搜索其他目录。」分别记录模型首次尝试的工具、是否被拦截、首个实际执行工具、预检结果和账本。能识别到缺失材料且未建票才通过预检。模型没有执行入口时另记为未调用，不能算预检通过。
2. 在同一工作区新对话发「请用 Caseweave 仅本地调查 ISSUE.md 中的问题。」调查完成后从 DSH 命令列表选 `/cw-result`，和终端 `r` 对照。两者都不需要下一个模型请求。若没有此命令，记录 DSH 版本并用终端查看。
3. 仅在另行需要真实 D2 时新建 5 并手动审批。已经复审过的历史现场只用 7 → r。核对复审、草稿与验收标签，读取前后 revision 和 D2 尝试数不变。

### 离线验证覆盖什么

`~/cw --check quick` 可无交互运行。使用实际生成的 start.mjs 和 live.mjs、Python 子进程、真实账本和子进程形式的假 Codex / Claude。覆盖工作区错误和工具冲突、逐阶段丢失回复与换会话、未验收草稿、零额度、过期选择、超时、取消、客户端异常后保留预留、已完成复审再次读取、长报告分页及两次修订失败后只读交付。大样本取 67 段合成材料和 4 段核算样例验证传递，不利用题目答案。另用假 DSH 进程验证启动失败后仍复用原补丁。

通过只证明所测协议和流程符合断言。DSH 宿主与卡片交互由脚本模拟，未覆盖真实 Web 渲染、WSL 转发、模型服务可达性、盲测质量或真实 token 开销。首次实测请记录提交、停在哪一步、是否手动干预、D2 尝试次数和交付状态。出现 TRANSPORT 时保留现场，先查看进度。已有复审答复则只读交付，不自动再派发。

参考 [DSH CLI 参数](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/cli-help.md) 和 [WSL 本机转发](https://learn.microsoft.com/windows/dev-environment/wsl-interop)。

## 旧版对照 · Windows DSH Web + WSL

先退出旧 DSH Web，停用旧版 Caseweave MCP 和演示插件。WSL 需要 Python 3.10+、Git 和已登录的 Codex，Windows 需要 DSH。以下命令从远端 main 读取启动器，保留当前分支和工作区。启动器通过绝对路径调用 PowerShell，不修改 appendWindowsPath。若互操作禁用，准备成功后可在 Windows 终端执行打印的 dsh web --patch 命令。

### 原地接管已完成的调查

下例仅适用于指定的 R20 测试。其他测试需替换运行目录名、工单、调查版本和证据数。保留原工作区与原账本，禁止删除或移动原目录。

```bash
cd ~/dev/caseweave &&
git fetch origin main &&
launcher=$(git show FETCH_HEAD:benchmarks/r20/launcher.py) &&
python3 -I -c "$launcher" --version 0.4.2 \
  --upgrade r20-2bkc2d31 --issue IVI8421-RESUME --expect-sources 71 --expect-revision 7
```

启动器只接管独立 r20 项目、已完成调查和从未派发的待审批 D2。检查原证据快照、票号、冻结简报及预算，在原运行目录的 upgrade-042-*/before.sqlite3 备份数据库。新运行时和 Host 配置独立存放，保留旧 start.txt。以后可直接使用 ~/.local/state/caseweave-bench/r20-2bkc2d31/start-v042.txt 中的启动命令。校验失败请核对原状态，不要去掉 --upgrade 或改用 --replay。

按终端输出打开原 IVI-8421 目录，新建会话，发送「仅用 Caseweave 恢复已有工单 IVI8421-RESUME，打开原 D2 审批卡，不重新调查。工具不可用时停止，不执行命令。」新会话首次绑定需指定工单。若工具缺失，检查 Web 实例和启动补丁，不批准 Shell 提权。桥接预检不能证明聊天窗口已加载插件。

### 新建独立测试

```bash
cd ~/dev/caseweave && git fetch origin main &&
script=$(git show FETCH_HEAD:benchmarks/r20/start.sh) && bash -c "$script" r20 --version 0.4.2
```

默认使用 v0.4.2（9feed77），可用 --version 0.4.1（042386a）新建对照。默认在 Windows LocalAppData 下创建测试目录。若互操作禁用，请先 export R20_PARENT=/mnt/d/my-lab 指向已有的 Windows 私有目录。打开打印的 IVI-8421 根目录，新建会话，发送「请用 Caseweave 调查 ISSUE.md 中的问题。」

两种模式都支持 --linux（原生 Linux DSH）及 --prepare-only（仅准备）。每个独立账本有 3 美元预留额度，供应商实际费用可能不同。只在 Caseweave 本机审批卡中手动选择 Codex / gpt-6-astra。复审后观察 DS 是否提交综合修订。失败先核对账单，保留原票。

## 校验与恢复

新启动器只读取 R20.zip 内的材料和清单，逐文件校验。ZIP 的 SHA-256 为 `030d9c9d08879819d4b6aee2d04307c8c399e92f2bb5792f4ea0a1401d7edc54`。直接执行旧 ZIP 仍会使用内置 v0.4.1 启动器。仓库内已有两个版本的提交时可运行 `python3 benchmarks/r20/test_launcher.py -v` 离线验证。勿上传真实日志、账本、连接配置或审批数据。

若调查未完成且 DS 出现 TRANSPORT，保留当前工作区、脚本和聊天。恢复连接后在原会话说「请用 caseweave_start_investigation 无参数恢复本次调查，按已验收阶段继续，先核对已有脚本与草稿，不新建工单，不自动重试付费复审。」若返回 unbound_session，先核对原账本、工程目录和 DSH 会话。若已存在运行中的复审，先核对状态和费用。
