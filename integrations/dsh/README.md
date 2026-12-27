# Caseweave v0.3.3 · DSH Web 聊天内模拟复审

**第一阶段，只验证人机交互。** 本插件给当前 DSH Host 注册独立工具 `caseweave_review_demo`。它不读取工程、MCP 调查、D2 票据或账本，不运行 Codex 或 Claude，不启动其他端口。正常使用 DSH 时，发起工具调用和阅读结果仍消耗 DeepSeek 用量。请用空白测试工作区，勿粘贴公司材料。无需安装 Caseweave Python 包或填写高级模型密钥。

![DSH 0.3.0-rc.4 原生单选卡片，模拟 Codex、模拟 Claude Code、跳过和 Submit](card.png)

## 1. 只在本次启动加载

先关闭已运行的 DSH Web 服务，避免打开旧实例。如果正在工作，可等当前会话完成再操作。以下两种方式选一，在**运行 DSH 的系统**中执行。使用仓库里的相对路径补丁，不修改用户配置。若还没有仓库，先执行 `git clone https://github.com/mjyo233/caseweave.git ~/dev/caseweave`。若仓库有未提交修改，请在独立目录测试。

### Linux，或 DSH 就安装在 WSL 内

```bash
cd ~/dev/caseweave &&
git switch main &&
git pull --ff-only origin main &&
dsh --version &&
dsh web --patch "$PWD/integrations/dsh/caseweave.patch.yml"
```

### Windows DSH，仓库在 WSL

先在 WSL 更新仓库，并仅将两个运行文件复制到 Windows 临时目录。这样 Windows Node 不需要从 WSL 网络路径加载插件。下例沿用之前的 Windows 用户目录 29439，其他机器按实际修改。

```bash
cd ~/dev/caseweave &&
git switch main &&
git pull --ff-only origin main &&
dst="$(mktemp -d /mnt/c/Users/29439/AppData/Local/Temp/cw-dsh-XXXXXXXX)" &&
cp integrations/dsh/{index.mjs,caseweave.patch.yml} "$dst/" &&
printf 'dsh web --patch "%s"\n' "$(wslpath -w "$dst/caseweave.patch.yml")"
```

把最后打印的整条 `dsh web --patch ...` 命令复制到 Windows PowerShell 执行。若仓库已经在 Windows，直接在仓库根目录执行：

```powershell
dsh --version
dsh web --patch (Resolve-Path .\integrations\dsh\caseweave.patch.yml).Path
```

打开本次 DSH 启动时显示的地址，选择空白目录并新建会话。使用你已有的 DeepSeek 配置，保留原有权限策略。不要把含登录令牌的地址贴到聊天或公开日志。

## 2. 在同一个聊天窗口验证

第一轮发送：

> 调用一次 caseweave_review_demo 做模拟复审，等我选择后，原样报告回执码、客户端和补证建议。

在聊天输入区选择「批准模拟 Codex 复审」，点击提交（Submit）。无需再发「继续」。约 1.5 秒的模拟延迟后，工具的结果会随下一次模型请求返回给 DS，实际等待还包括 DS 响应时间。展开工具记录或在 Trajectory 中查看 tool_result。核对 DS 回答中的回执码与工具结果完全一致。

| 轮次 | 操作 | 验收标准 |
| --- | --- | --- |
| 1 | Codex | completed，Codex，建议核对请求 ID |
| 2 | 再发首句，选择 Claude Code | completed，Claude Code，建议核对时钟偏移和序号回绕 |
| 3 | 再发首句，选择「跳过复审」再提交 | skipped，engine 为 null，无回执码 |
| 4 | 用下方慢速提示，选择任一模拟客户端 | 工具参数 slow 为 true，等待约 65 秒，仍自动回到当前会话 |

> 请只调用一次 caseweave_review_demo，参数 {"slow":true}，测试超过 60 秒的等待。返回后原样报告回执码和建议。

每次成功结果含 `simulation:true` 和全新的 `CW-` 加 10 位十六进制回执。工具只返回固定示例的模拟意见，真实 DS 是否遵循指令需要本机确认。若模型没有报告回执，先看工具结果和下一次请求，区分模型省略与回传失败。不需要公开整份轨迹。记录版本、选择、是否自动继续、回执是否匹配和耗时即可。

## 3. 失败排查与退出

- 看不到工具：核实 DSH 版本、本次实例和所选会话是否允许插件工具。用相同启动参数追加 `--dump-config` 检查是否存在 `caseweave-review-demo` 和正确的 file URL。此命令只检查合成配置，不能验证模型是否调用。不要对外发送完整配置。
- 模型直接回答：明确指定工具名，查看轨迹有无真实调用。不要让 DS 在 shell 里执行模拟器。无需先配置 Caseweave MCP。
- 卡片关闭或跳过：关闭可能只是隐藏卡片。明确选择「跳过复审」再提交即可验证拒绝路径。自由文本不构成批准。原型请求 120 秒的答题时限，工具声明 240 秒预算，具体计时与取消行为由宿主策略决定。中断时可能直接终止回合，当前原型不恢复未完成交互。
- `unavailable` 表示未取得有效的宿主问答服务或请求失败。使用 Web 主会话，检查扩展和版本。其他 DSH 版本、公司策略及 Windows 尚需实机验证。
- 退出本次 DSH 后用平时的 `dsh web` 重启即可卸载。不会修改已注册的 Caseweave 项目。

## 4. 开发验证范围

```bash
node --test integrations/dsh/demo.test.mjs
```

Node 内置测试模拟 Cordis 接口，覆盖两条成功路径、无效答案、取消、超时错误、重复调用和伪造参数。另在 Linux、Node 24、DSH 0.3.0-rc.4、Chromium 138 完成实际 Web 验证：临时 DSH_HOME 使用本地模拟 Messages 服务，服务先返回工具调用，再检查下一次请求中的工具结果并回显。两种选择、65 秒 Claude 路径和跳过均已验证。未调用真实 DeepSeek、高级模型或进行真实付费授权。原型使用普通单选问答，尚未实现真实审批所需的账户、票据绑定、扣费和幂等控制。
