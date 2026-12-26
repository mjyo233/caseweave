# Nova R7 · 仅用于本地盲测

在 Caseweave 仓库根目录、已安装项目依赖的 WSL Python 环境中执行以下命令。

```bash
python3 benchmarks/nova --run
```

这条命令授权 **一次 Windows DSH 调查和三次 WSL Codex 调用**。每个客户端都可能在内部发起多轮请求并计费。仅用于随附的合成工程。无自动重跑，不写正式账本，不走 Web 审批，也不受正式版月度预算控制。不要将它用于日常项目。

## 首次准备

- WSL 需要 Python 3.10+ 和仓库依赖（在虚拟环境运行 `python3 -m pip install .`）。要求 WSL 本地的 codex 已经登录、支持 `gpt-6-astra`、JSON 事件、MCP 和 `--ignore-user-config`。该选项沿用基准 C 的设置，依赖自定义 Codex 配置的路由可能不可用。
- Windows 用户需在 PATH 或 npm 默认目录安装 dsh，支持 headless、--patch、--permission-mode、--approval-policy、--json。Windows PowerShell 需要能从 WSL 调用，Windows 临时目录可双向读写。建议先执行 `python3 benchmarks/nova --check`，只做预检，不发起模型任务。
- 通过 Windows DSH 的临时配置启用已保存凭据，不把 API Key 传给 Python。沿用 Windows headless 的默认模型和路由，**先确认该默认路由使用 DeepSeek**。Web 某个会话的模型选择未必是 headless 默认值。预检不验证余额、实际模型身份或凭据有效性。配置依据见 [DSH headless](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/bundle/headless/README.md#credentials)。
- 无需手工下载、解压或传递材料。nova.zip 是原始 Nova R7 合成题包，内有 238 个 C 文件（其中 216 个板级配置）、两份合计 73,852 行的运行日志和任务说明。使用固定摘要检查一致性。脚本不运行压缩包中的程序。

## 实验设计

1. Windows DSH 以 workspace-write 和 never 在独立临时副本工作。需要额外审批的工具会被拒绝。回收两个输出，校验原工程哈希、原文锚点、引用范围和数量。
2. A 获得问题和 DS 报告。B 通过源码树中的 Caseweave Book 生成 Blind 包，只用 DS 引用在干净副本中提取原文。C 仅获得原始问题和共用的任务与输出要求，自行检索，无 DS 报告或选材。三组分别启动全新 gpt-6-astra / medium 会话，均可通过同一套只读 MCP 工具检索干净副本。报告和 DS 工作目录不在检索范围内。不同输入格式和选材也会影响比较。临时工作目录不是强安全隔离。
3. 每次重新运行 A、B、C，不读取历史 C 组结果。DS 先运行一次，随后随机排列三组，用 run.json 记录实际计划顺序。可用 `--run --order CAB` 指定顺序。重复实验可轮换 ABC、BCA、CAB，降低固定先后次序造成的偏差。缓存预热和客户端附加上下文仍可能影响结果。CLI 提示最多 16 次工具调用，非硬性计费上限。请人工核对首选组件、函数、数值链与验证方案，程序不会把成功返回等同于答对。

## 结果和失败处理

每次独立结果位于 `~/.local/state/caseweave-bench/nova-*/`。run.json 是客户端版本与请求配置，ds-report.md 和 ds-refs.json 是原始交接材料，A/B/C 的 prompt.txt 和 answer.txt 供复核。usage.csv 为逐组汇总，usage.json 保留各步数字。只提取 CLI 报告的用量，不保存原始推理流。客户端本身可能另存会话。

- comparison.json 的 codex_delta_pct 分别给出 A 对 C、B 对 C、B 对 A 的 Codex 总 token 变化，负值代表减少。standalone_workflow_tokens 按独立运行的口径列出 DS+A、DS+B、C。不要将这三项相加，experiment_total 才是实际整轮 DS+A+B+C。不同模型的分词和定价不同，不能按合计直接推算费用。
- Codex 的 uncached_input 为本轮输入减去缓存命中。DSH 路由的缓存统计口径不统一，此列留空。
- DSH 按 step_end.usage 逐步累加，直接使用提供方 totalTokens。inputTokens 和缓存口径按路由而异，不能盲目相加。DS 调查只计一次。
- Codex 读取 turn.completed.usage，通常总量为输入加输出。缓存命中和推理分别为子项，不重复计入。缺失或不完整的指标显示 NA、空格或 null，和实际零值分开。该实验不估算美元费用。
- 调用失败、中途退出、事件丢失或超时时，结果可能不完整，仍可能已经计费。脚本停止，检查终端打印的目录和服务端账单后再决定是否重跑。成功后清理 Windows 临时副本。超时时检查 Windows 子进程是否仍在运行。
- 离线测试使用 `python3 benchmarks/nova/test_nova.py -v`，模拟 PowerShell 和模型 CLI，另用真实 MCP 客户端检查检索边界。不会发起付费任务。
