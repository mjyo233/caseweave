# R20 · 车载双屏 GPU Hang 盲测

8 次合成采集，82 个文件。包含 KMD 摘录、UMD 符号和外部观测，不提供固件实现、评分表或真值。仅供测试。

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
