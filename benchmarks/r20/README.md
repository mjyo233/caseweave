# R20 · 车载双屏 GPU Hang 盲测

8 次合成采集，82 个文件。包含 KMD 摘录、UMD 符号和外部观测，不提供固件实现、评分表或真值。仅供测试。

## 数据版本和离线导出

原版 `--variant R20` 仍为默认。增强版 `--variant R20B` 从同一份经校验的 ZIP 确定性派生，保留工程、8 次采集和 82 个文件，改变部分事件、采样覆盖和采集编号。两版属于同一个案例族。不要把它们计作两道独立题。`--version` 只选择 Caseweave 运行时。

在包含本改动的仓库根目录执行。仅用 Git 和 Python 3.10+，不依赖 Codex、DSH、WSL 或模型凭据。导出目的目录必须尚不存在，命令不会覆盖旧调查。

```bash
python3 benchmarks/r20/test_variant.py -v &&
lab=$(mktemp -d "$HOME/cw-lab-XXXXXXXX") &&
bash benchmarks/r20/start.sh --variant R20B --export-only "$lab/IVI-8421"
```

只把生成的 IVI-8421 交给被测端。不要开放仓库、父目录、生成器、评分文件、旧会话或另一个版本的材料。项目目录分离不能代替权限隔离，严格盲测请使用只挂载该目录的独立环境并禁用外部检索。

R20B 的内容摘要为 `66eae93feb96036973d400be603f8e592041aefab8a405b36fb3fcd2777008c1`，按相对路径和内容 SHA-256 生成，不依赖时间戳。启动器新建测试时在项目外保存 fixture.json。升级原有 R20B 测试也要传 `--variant R20B`，未标记的历史运行按原版处理。已有工单不能跨数据版本接管。

若需单独准备 DSH Web 环境，WSL 执行 `bash benchmarks/r20/start.sh --variant R20B --version 0.4.2 --prepare-only`，原生 Linux 追加 `--linux`。该命令另建工程和空账本，不读取上面导出的目录。启动后使用下文相同的单句提示。不要把导出目录与账本混放。

评测者可在封存回答后阅读 [评分说明](EVALUATION.md)。两个运行时提交都已在本地时，可用 `python3 -m unittest discover -s benchmarks/r20 -v` 离线检查启动、材料和升级。

## Windows DSH Web + WSL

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
