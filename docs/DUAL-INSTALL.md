# 在同一台机器上保留稳定版和体验版

日常使用可以只装[主线版本](DSH-WEB.md#1-安装到-linux-或-wsl)。要用少量工单评估 [PR #22](https://github.com/mjyo233/caseweave/pull/22)，可保留现有安装，另建一套体验环境。

## 两个版本有什么区别

这里的「稳定版」和「体验版」是部署建议。以下比较固定在两个提交，分支后续可能移动。

| 版本 | 代码基线 | 能力范围 |
| --- | --- | --- |
| 稳定版 0.4.3 | `main` · [788a1e1](https://github.com/mjyo233/caseweave/commit/788a1e18a40ca890a2c72cbc671b92a550f9de31) | 已支持按命题声明依赖、v2 轮转选证、人工审批 D2、恢复调查与交付已有结果。见[主线交接协议](V04.md#043-的交接与修订协议)。 |
| 体验版 0.4.4 | `feat/evidence-reconciliation` · [cfca1bc](https://github.com/mjyo233/caseweave/commit/cfca1bca82683df2149808129ab5bd38953b6a93) | 新工单用 v3 优先保留完整依赖组，新增稳定的计算编号、结构化引用校验、分歧对账及按项目授权外部只读材料。 |

**已实现**的功能包括用 `--home` 指定账本、用 `--output` 生成独立补丁、启动 DSH Web 时用 `--patch` 选择其一。本文的手动切换步骤适用于两套原生多项目补丁（`--all-projects`）。目前没有内置版本选择器、聊天内热切换、跨账本同步或统一预算。

## 需要分开什么

- **安装目录与补丁**各用一套。补丁复制了 `live.mjs`，还记录了 Python、`prepare.py` 和配置文件的位置。保留源码和虚拟环境，更新或移动后重新生成补丁。
- **账本**分别注册项目。旧工单、证据、审批票和审计记录留在原账本。不要让两个版本交替写同一个数据库，也不要用符号链接指向同一目录。
- **DSH 程序**可以共用。`--home` 不隔离聊天历史或项目文件。试用时选项目副本、不同项目名和新对话，避免分析脚本或文件修改影响日常工作。
- **模型客户端**可沿用获准使用的 CLI。两个账本各自计算月度预留和支出，同一供应商账户仍累计计费。请按总预算分配两边的限额。

## 首次准备体验版

以下示例适用于 Linux 原生 DSH，包括在 WSL 内运行的 DSH。先保存稳定版启动命令。准备期间可继续使用稳定版。需要 Git、Python 3.10+、venv、pip 及获准访问的仓库和包源。

把 `/work/preview-project` 换成已有的试验项目根目录。源码、虚拟环境、补丁和账本应放在调查项目和授权材料目录之外。示例只准备体验环境，不启动 DSH 或发起复审。

**Windows DSH + WSL** 用户请先调整示例。源码、虚拟环境和账本留在 WSL，项目用可往返转换的挂载路径。给 `prepare.py` 加 `--windows`，将 `--output` 改为 Windows 私有目录下尚不存在的子目录。切换时在 Windows 使用各自打印的启动命令。见 [Windows DSH 与 WSL](DSH-WEB.md#windows-dsh-与-wsl)。

```bash
(
  set -eu
  umask 077
  trial="$HOME/.local/share/caseweave-preview/cfca1bc"
  ledger="$HOME/.local/state/caseweave-preview/cfca1bc"
  project=/work/preview-project
  rev=cfca1bca82683df2149808129ab5bd38953b6a93
  test -d "$project" || { echo "请先指定试验项目目录"; exit 1; }
  for dir in "$trial" "$ledger"; do
    if [ -e "$dir" ] || [ -L "$dir" ]; then
      echo "目标已存在，请核对已有安装，勿覆盖"
      exit 1
    fi
  done
  mkdir -p "$trial"
  git clone --no-checkout https://github.com/mjyo233/caseweave.git "$trial/src"
  git -C "$trial/src" switch --detach "$rev"
  test "$(git -C "$trial/src" rev-parse HEAD)" = "$rev"
  python3 -m venv "$trial/venv"
  bin="$trial/venv/bin"
  "$bin/python" -m pip install "$trial/src"
  export CASEWEAVE_CENTS=0
  "$bin/caseweave" --home "$ledger" add preview "$project"
  "$bin/python" -I "$trial/src/integrations/dsh/prepare.py" \
    --all-projects --home "$ledger" --output "$trial/host"
  "$bin/caseweave" --home "$ledger" doctor --project preview
)
```

保存 `prepare.py` 打印的启动命令。使用原生补丁时，跳过 `add` 打印的单项目 MCP 配置。括号内的变量只在本次准备时生效。之后运行体验版 CLI 也要指定对应的可执行文件、账本和额度。下例只检查本地体验项目。

```bash
CASEWEAVE_CENTS=0 "$HOME/.local/share/caseweave-preview/cfca1bc/venv/bin/caseweave" \
  --home "$HOME/.local/state/caseweave-preview/cfca1bc" doctor --project preview
```

## 切换和回退

**一次准备，日常复用。** 把两条实际的 `dsh web --patch` 命令分别标为「日常」「试用」，保存补丁绝对路径、对应的 `--home`、项目根目录和月限额。首次切换前记录原工单号、版本、D2 状态和尝试次数。找不到原启动命令或原补丁时，先确认能恢复稳定版再切换。

1. **先停旧实例。** 切换影响该 Web 实例的所有对话。等运行中的任务结束，未决定的审批卡可跳过并保留待审票。正常退出服务，确认监听端口已释放。只关浏览器标签页不够。端口仍被占用时先核对进程归属，勿强杀或继续用旧页面。
2. **只启动目标版本。** 停用冲突的 Caseweave MCP 和模拟插件。使用保存的目标命令，无需重新安装、注册项目或生成补丁。Linux 用户按上例准备后可这样启动体验版。

   ```bash
   dsh web --patch "$HOME/.local/share/caseweave-preview/cfca1bc/host/live.patch.yml"
   ```

3. **先查再用。** 重新打开 Web，在目标根目录新建对话，说「仅调用一次 caseweave_status，返回原始状态。不要调查、复审或执行命令。」核对工具返回的 `status=ok`、`mode=multi`、`ledger=readable`、`binding=unbound` 和下表。预期 `tool_check=clear`。若为 `unknown`，人工确认只加载一套工具后再继续。

   | 目标 | `version` 和 `host_version` | `project` | `budget.limit`（美分） |
   | --- | --- | --- | --- |
   | 试用（按上例） | 均为 `0.4.4` | `preview` | `0` |
   | 回到日常 | 均为 `0.4.3` | 原项目名 | 原有效限额 |

4. **回退也走前三步。** 选择「日常」，检查通过后按唯一原工单号恢复，核对进度和 D2 状态。体验版的票和草稿留在体验账本，无需卸载或复制数据库。

**检查失败就暂停。** 无工具回执或任一项不符时，不建票、不审批。核对补丁和账本，必要时退回原版本。若复审中断，先在原账本核对尝试和费用，勿重复派发。`doctor` 无法确认 Web 加载的补丁或模型登录状态。`ledger=readable` 只说明账本可读，不能唯一识别它。

## 切换验证计划

**已离线核对**上述两个提交的 Python 桥接。两套临时账本各有同名调查和独立待审票。按「日常 → 试用 → 日常」顺序交替查询三轮，已绑定和新会话的状态符合预期。错目录、跨版本配置均被识别。查询前后两份数据库的内容哈希不变，复审尝试均为零。

**尚未验证**真实 DSH Web 的连续往返和故障回退。离线检查没有重启 Web、加载真实插件或执行付费复审。0.4.4 的新一轮 R20 盲测在调查阶段中断，尚未验证完整交付。

建议在 Linux 原生 DSH 和 Windows DSH + WSL 上分别用两套临时账本、项目副本和零额度补丁执行以下检查，保留真实工单现场。

| 场景 | 通过条件 |
| --- | --- |
| 日常 → 试用 → 日常，连续三轮 | 每次只有一套工具，状态符合上表和测试限额。记录切换耗时、重试和额外操作，无需重装或重建账本。 |
| 两边用同名工单、不同标记，分别保留待审批票和未验收草稿 | 各自只能恢复本侧内容。对比切换前后的工单、证据、草稿、票状态和预留，均无意外变化，复审尝试不增加。 |
| 分别模拟端口占用、错补丁、未注册目录和桥接中断 | 按流程识别并停止，不向错误账本写入。解除故障后能用原命令回退，原票仍可读取。 |

**待实现的建议**是提供两个命名启动入口，启动前检查端口和目标路径，启动后核对版本及不含路径的账本标识。校验失败时停止并提示原启动命令，不自动杀进程、重派复审或迁移数据。

## 体验版验收建议

- **先验证调查。** 在含 `ISSUE.md` 的试验项目中说「请用 Caseweave 调查 ISSUE.md 中的问题。」观察证据、未决问题和待审批票。示例将零额度写入体验补丁配置，聊天卡片不提供付费选项。DSH 本身仍消耗模型额度，另开的 CLI 和审计页也需单独设置限额。
- **再决定是否复审。** 核对总预算。若要启用 D2，用原体验环境及同一 `--home`，设置正数 `CASEWEAVE_CENTS`（月限额，美分），只重跑 `prepare.py` 并指定新的 `--output`。可用 `--codex-model` 选模型、`--usd` 设单次预留。单独标记新启动命令，重启后核对新限额。桥接取补丁与运行环境限额的较小值。恢复原体验工单，核对简报和模型，由本人在聊天卡片中批准一次。预留金额不保证实际费用上限。
- **检查交付。** 旧票保留冻结简报。用新工单验证体验版的[事实引用、送审覆盖和分歧对账](https://github.com/mjyo233/caseweave/blob/cfca1bca82683df2149808129ab5bd38953b6a93/docs/V04.md#保留计算的归属)，记录未验收草稿、人工干预和用量。结构化校验无法判定因果结论是否正确。
- **保护工作材料。** 主线 0.4.3 只从项目内取证。体验版的[外部只读材料授权](https://github.com/mjyo233/caseweave/blob/cfca1bca82683df2149808129ab5bd38953b6a93/docs/DSH-WEB.md#工作区外的只读工程材料)还需要宿主读取权限。复审前确认冻结片段允许发往所选模型。撤销授权不会删除已有快照。
