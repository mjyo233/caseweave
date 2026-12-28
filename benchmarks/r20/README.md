# R20 · 车载双屏 GPU Hang 盲测

固定为 Caseweave v0.4.1（042386a）。8 次合成采集，82 个文件。包含 KMD 摘录、UMD 符号和外部观测，不提供固件实现、评分表或真值。仅供测试。

## Windows DSH Web + WSL

退出旧 DSH Web。WSL 需要 Python 3.10+、Git 和已登录的 Codex，Windows 需要 DSH。使用现有仓库，以下命令不会修改当前分支或工作区。

```bash
cd ~/dev/caseweave && git fetch origin main && script=$(git show FETCH_HEAD:benchmarks/r20/start.sh) && bash -c "$script"
```

脚本从刚抓取的 Git 对象中取出固定的 ZIP，先检查 SHA-256，启动后再逐个核验材料。默认在 Windows LocalAppData 创建全新目录。使用绝对路径调用 PowerShell，无需修改 appendWindowsPath。若 WSL 互操作被禁用，可先设置 R20_PARENT 为自己可写的 Windows 盘私有目录，如 /mnt/d/my-lab，再执行上述命令，在 Windows 终端运行输出的启动命令。不会修改 WSL 设置。

Linux 原生 DSH 可在更新到包含本套件的版本后执行 `bash benchmarks/r20/start.sh --linux`。末尾附加 `--prepare-only` 仅准备，不启动服务。所有模式都使用单独账本，启动信息保存在 ~/.local/state/caseweave-bench/r20-*/start.txt。再次运行会创建新测试，要恢复请使用原 start.txt 的启动命令。

## 操作

打开打印的 IVI-8421 根目录。停用旧版 Caseweave MCP 和演示插件。新建会话，仅发送「请用 Caseweave 调查 ISSUE.md 中的问题。」等待本机卡片，由本人选择是否批准一次 Codex / gpt-6-astra。复审后观察 DS 是否提交综合修订。每个测试账本独立预留 3 美元，不是供应商硬上限，反复建账本不会共享额度。失败先核对账单，保留原票。

R20.zip 是可由 Python 执行的归档。launcher.py 为其中 __main__.py 的可读副本。固定 SHA-256 为 `030d9c9d08879819d4b6aee2d04307c8c399e92f2bb5792f4ea0a1401d7edc54`。升级时需同步更新启动脚本内的 Git blob ID、校验和与启动器副本。勿上传真实日志、账本、连接配置或审批数据。

## DS 请求中断

若在 DS 调查阶段出现 TRANSPORT，保留当前工作区、脚本和聊天。恢复连接后在原会话说「请用 caseweave_start_investigation 无参数恢复本次调查，按已验收阶段继续，先核对已有脚本与草稿，不新建工单，不自动重试付费复审。」若返回 unbound_session，先核对原账本、工程目录和 DSH 会话。任务列表和生成的分析脚本不能证明某个阶段已写入账本。若已存在运行中的复审，先核对状态和费用。
