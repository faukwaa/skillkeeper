# skillkeeper

一个目录、一个真源、安全清理——统一管理你机器上**所有** AI 编程工具的 skill。

[English](README.md) | 简体中文

同时用 Claude Code、Codex、Cursor、Gemini CLI、GitHub Copilot、OpenCode、Qoder、Windsurf、Trae、Roo、Kilo、Kiro、Cline、Continue、Goose、Amp……用着用着，你机器上的 `skills/` 目录大概率已经是一团重复拷贝、过期副本和互相打架的触发词。

`skillkeeper` 是一个 Agent Skill（同时是独立 CLI），帮你做五件事：

- 盘点并分类所有 skill，生成一句话摘要；
- 检测重复、同名冲突和高度相似的 skill；
- 安装新 skill 前先做相似/冲突预检；
- 把散落在各个工具目录里的 skill 收敛到统一真源；
- 安全禁用、删除、恢复 skill。

## 特性

- **盘点与分类**：扫描真源 `~/.agents/skills`、所有已检测 agent 的全局/项目 skill 目录（内置 78 个 agent 映射，来源 [`skills` CLI](https://github.com/vercel-labs/skills)）、插件缓存和当前仓库。规则分类 + 逐条 overrides（分类 / 一句话摘要 / 标签 / 备注）。
- **安装前预检**：`check <本地目录 | owner/repo | git地址>` 或 `--name/--desc`，与目录中所有 skill 比对（名称词、描述 Dice 相似度、内容哈希、分类），给出结论：可装 / 中度相似 / 高度相似 / 重复 / 同名冲突，并附建议。
- **带守卫的安装**：`install` 先预检，重复/冲突会阻断（除非 `--force`），然后仓库走 `npx skills add`、本地目录直接复制，并规范化软链。
- **查重与冲突**：`dupes` 列出同名冲突（如插件遮蔽了用户级 skill）和相似对及原因；`doctor` 做健康检查。
- **跨工具统一**：`unify` 把散落在各 agent 目录里的实目录并入 `~/.agents/skills` 并回链（软链；`--copy` 用复制）。完全相同的副本备份后去重，内容不同的保留原样并报告冲突。
- **安全清理**：两种模式任选——`disable`（可逆，移到 `~/.agents/skills-disabled/`，摘除软链，`restore` 还原）或 `delete --yes`（先 tar.gz 备份到 `trash/` 再删）。`purge --yes` 清空禁用区。
- **自动巡检 Hook**：`hook-install` 给 Claude Code / Qoder CN 的 `settings.json` 加 `SessionStart` hook（JSON `additionalContext`），新装 skill 时自动扫描并在下一次会话提示一次相似/冲突结论，平时静默。
- **零依赖**：单个 Python 3.8+ 脚本，只用标准库，支持 macOS / Linux / Windows。

## 安装

作为 Agent Skill（推荐）：

```bash
npx skills add faukwaa/skillkeeper -g -y
```

或手动：把 `SKILL.md` 和 `scripts/` 复制到 `~/.agents/skills/skillkeeper/`。

或直接克隆跑 CLI：

```bash
git clone https://github.com/faukwaa/skillkeeper.git
cd skillkeeper
python3 scripts/skillkeeper.py scan
```

## 快速开始

```bash
SM="python3 $HOME/.agents/skills/skillkeeper/scripts/skillkeeper.py"

$SM agents                          # 78 个已知 agent，本机哪些目录存在
$SM unify --dry-run                 # 预览收敛计划
$SM unify                           # 并入 ~/.agents/skills 并回链
$SM scan                            # 建目录，输出分类统计 / 冲突 / 未归类
$SM list --category 前端设计        # 按分类浏览
$SM stats
$SM dupes                           # 同名冲突 + 相似对
$SM doctor                          # 健康检查

$SM check vercel-labs/agent-skills   # 也支持本地目录，或 --name X --desc Y
$SM install vercel-labs/agent-skills # 预检 → 安装 → 刷新目录
$SM classify my-skill --category 文档办公 --summary "一句话中文描述" --tags docx,office

$SM disable my-skill                # 可逆禁用
$SM restore my-skill
$SM delete my-skill --yes           # 打包备份到 trash/ 后删除
$SM disabled
$SM purge --yes

$SM hook-install                    # 给检测到的 settings.json 装 SessionStart hook
```

## 命令速查

| 命令 | 作用 |
|---|---|
| `agents` | 列出已知 agent 及本机存在的 skill 目录 |
| `scan` | 重新扫描所有来源并重建目录，输出分类统计、失效软链、同名冲突和未归类项 |
| `list [--category C] [--type user\|plugin\|project] [--search Q] [--json]` | 列出 skill（分类 / 来源 / 摘要） |
| `show <ref>` | 查看单个 skill 的完整记录 |
| `stats` | 按分类和来源统计数量、文件数与占用大小 |
| `dupes [--threshold 0.3] [--limit N]` | 列出同名冲突与相似对及原因 |
| `doctor` | 健康检查：未登记/过期条目、失效软链、同名冲突、高相似对、未收敛的实目录 |
| `check <目录\|owner/repo\|git地址> \| --name X --desc Y` | 安装前预检，命中阻断项时退出码为 `2` |
| `install <target> [--agent a,b] [--force]` | 预检 → 安装（仓库走 `npx skills add`，本地目录复制）→ 规范化软链 → 重扫 |
| `classify <ref> [--category C] [--summary S] [--tags a,b] [--note N] [--alias a,b]` | 写入 overrides，修正分类、摘要、标签、备注和别名 |
| `unify [--dry-run] [--copy]` | 把散落在各 agent 目录的实目录并入真源并回链 |
| `disable <name>` / `restore <name>` / `disabled` | 可逆禁用 / 恢复 / 查看禁用列表 |
| `delete <name> --yes` | 先打 tar.gz 备份到 `trash/`，再删除真源中的 skill 并摘除软链 |
| `purge --yes` | 永久清空禁用区 |
| `hook` / `hook-install [--file settings.json]` | SessionStart hook 入口 / 安装到检测到的 agent 配置 |

> 提示：`check` 的阻断结论（重复 / 同名冲突 / 高度相似）会把退出码设为 `2`，可以直接接入脚本或 CI 使用。

## 核心模型

- **真源（canonical store）**：`~/.agents/skills/`，存放真正的 skill 目录。其他 agent 目录中的 skill 期望是指向这里的软链；不支持软链时回退为复制。
- **Agent 目录**：`scripts/agents.json` 记录了 78 个 agent 的全局和项目级 skill 目录（例如 Claude Code `~/.claude/skills`、Codex `~/.agents/skills` 和旧的 `~/.codex/skills`、Cursor `~/.cursor/skills`、Gemini `~/.gemini/skills`、Qoder CN `~/.qoder-cn/skills` 等）。运行 `$SM agents` 查看本机检测结果。
- **数据目录**：`~/.agents/skillkeeper/`。
- **禁用区**：`~/.agents/skills-disabled/`。

## 预检判定逻辑

候选 skill 会与目录中每个条目打分：

- 名称完全相同 → 视为冲突（内容和描述也像 = 重复；只是重名但功能不同 = 同名冲突）；
- 描述相似度：token Dice 系数（英文词 + 中文二元组，去停用词），同分类有加成；
- 名称词 Jaccard；
- `SKILL.md` 哈希完全相同。

阈值：≥ 0.55 高度相似，≥ 0.30 中度相似（`--threshold` 可调）。命中阻断项时退出码为 `2`，可接入脚本/CI。

## 支持的 agent

`scripts/agents.json` 内置 78 个 agent 的全局/项目 skill 目录（Claude Code、Codex、Cursor、Gemini CLI、GitHub Copilot、OpenCode、Qoder / Qoder CN、Windsurf、Trae / Trae CN、Roo Code、Kilo Code、Kiro、Cline、Continue、Goose、Amp、Zed、Warp、Crush、OpenClaw、Hermes Agent、Qwen Code、Kimi Code、MiniMax Code、iFlow、Droid、Junie、AiderDesk……），数据来自 MIT 协议的 [`skills` CLI](https://github.com/vercel-labs/skills) `AGENT_SPECS`。新的工具直接往 `agents.json` 里加条目即可。

## 配置

`~/.agents/skillkeeper/config.json`（可选）：

```json
{
  "copy_mode": false,
  "plugin_globs": ["{home}/.qoder-cn/plugins/cache/*/*/*/skills/*"]
}
```

- `copy_mode`：不用软链改复制（不支持软链的系统）；注意复制模式下 agent 目录里的副本不会被当作链接追踪/摘除。
- `plugin_globs`：纳入目录的插件/市场 skill 通配路径，`{home}`/`{config}` 会被展开。
- 环境变量 `SKILLMGR_HOME` 可覆盖 home 目录（测试用）。

数据在 `~/.agents/skillkeeper/`：

| 文件/目录 | 说明 |
|---|---|
| `catalog.json` | 生成的目录，不要手改 |
| `overrides.json` | 分类 / 摘要 / 标签 / 备注 / 别名修正 |
| `state.json` | hook 巡检状态 |
| `config.json` | 可选配置 |
| `trash/` | `delete` 生成的 tar.gz 备份及清单 |
| `backup/` | `unify` 去重时的副本备份 |

## Hook（自动巡检）

`$SM hook-install` 会向存在的 `~/.claude/settings.json`、`~/.qoder-cn/settings.json` 追加一个 `SessionStart` hook（原文件先备份）。会话启动时若 `~/.agents/skills` 出现了上次扫描后新增的 skill，会自动重扫、比对并注入一条简洁提示，否则静默。

手动配置（任何支持 Claude 兼容 `SessionStart` hook 的工具）：

```json
{
  "hooks": {
    "SessionStart": [
      { "hooks": [ { "type": "command", "command": "python3 \"$HOME/.agents/skills/skillkeeper/scripts/skillkeeper.py\" hook 2>/dev/null || true" } ] }
    ]
  }
}
```

## 局限

- 分类是规则匹配（快、离线、确定），可用 `classify` 或扩展 `CATEGORY_RULES` 定制。
- 相似度是词面级（名称、描述、哈希），能抓触发词重叠和近似重复，抓不到换了说法的语义等价。
- `unify` 不会静默覆盖不同内容：冲突只报告、不动原目录。
- 除 Qoder CN 外其他插件市场默认不扫，需要时加 `plugin_globs`。

## 开发

```bash
python3 tests/test_skillkeeper.py    # 标准库 unittest，通过 SKILLMGR_HOME 使用隔离的假 HOME
```

## 协议

MIT，见 [LICENSE](LICENSE)。

`scripts/agents.json` 的 agent 注册表数据衍生自 MIT 协议的 [`skills`](https://github.com/vercel-labs/skills) CLI。
