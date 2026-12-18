# skillkeeper

一个目录、一个真源、安全清理——统一管理你机器上**所有** AI 编程工具的 skill。

[English](README.md) | 简体中文

同时用 Claude Code、Codex、Cursor、Gemini CLI、GitHub Copilot、OpenCode、Qoder、Windsurf、Trae、Roo、Kilo、Kiro、Cline、Continue、Goose、Amp……用着用着，你机器上的 `skills/` 目录大概率已经是一团重复拷贝、过期副本和互相打架的触发词。

`skillkeeper` 是一个 Agent Skill（同时附带独立 CLI），装上之后你只需要在 Agent 里用自然语言提需求，它会帮你：

- 盘点并分类所有 skill，生成一句话摘要；
- 检测重复、同名冲突和高度相似的 skill；
- 安装新 skill 前先做相似/冲突预检；
- 把散落在各个工具目录里的 skill 收敛到统一真源；
- 安全禁用、删除、恢复 skill。

## 特性

- **盘点与分类**：扫描真源 `~/.agents/skills`、所有已检测 agent 的全局/项目 skill 目录（内置 78 个 agent 映射，来源 [`skills` CLI](https://github.com/vercel-labs/skills)）、插件缓存和当前仓库。规则分类 + 逐条 overrides（分类 / 一句话摘要 / 标签 / 备注）。
- **安装前预检**：对比候选 skill 与已有目录（名称词、描述 Dice 相似度、内容哈希、分类），给出结论：可装 / 中度相似 / 高度相似 / 重复 / 同名冲突，并附建议。
- **带守卫的安装**：预检不通过会阻断安装（除非你明确要求强制安装）。
- **查重与冲突**：列出同名冲突（如插件遮蔽了用户级 skill）和相似对及原因；提供健康检查。
- **跨工具统一**：把散落在各 agent 目录里的实目录并入 `~/.agents/skills` 并回链。完全相同的副本备份后去重，内容不同的保留原样并报告冲突。
- **安全清理**：可逆禁用（移到 `~/.agents/skills-disabled/`，摘除软链，可恢复）或备份后删除（先 tar.gz 备份到 `trash/` 再删）。
- **自动巡检 Hook**：新装 skill 后，下一次会话自动提示一次相似/冲突结论，平时静默。
- **零依赖**：单个 Python 3.8+ 脚本，只用标准库，支持 macOS / Linux / Windows。

## 在 Agent 里使用

### 1. 安装 skill

推荐用 `skills` CLI 全局安装：

```bash
npx skills add faukwaa/skillkeeper -g -y
```

或手动把本仓库的 `SKILL.md` 和 `scripts/` 复制到 `~/.agents/skills/skillkeeper/`（Windows 见下方“Windows 使用说明”）。

安装后重启/新开一个 Agent 会话即可生效。

### 2. 直接用自然语言提需求

不需要记命令，在任意支持 Agent Skills 的 AI 编程工具里直接说就行，Agent 会读取 `SKILL.md`、调用内置脚本并汇报结果：

| 你可以这样说 | Agent 会做什么 |
|---|---|
| “盘点一下我装了哪些 skill” / “我的 skill 都装在哪” | 列出检测到的 agent 目录、skill 数量、分类统计和来源 |
| “帮我整理分类我的 skills，每个写一句中文摘要” | 扫描并写入分类、中文摘要、标签（保存到 overrides，不改上游 SKILL.md） |
| “有没有重复或者相似、冲突的 skill？” | 列出同名冲突、相似对及原因，并给出健康检查结果 |
| “我想装这个 skill：`vercel-labs/agent-skills`” | **先自动预检**，可装才安装；重复/冲突会列出匹配项让你决定 |
| “把各个工具目录里的 skill 统一一下” | 先展示 `dry-run` 计划，确认后并入 `~/.agents/skills` 并回链 |
| “禁用 xxx skill” / “恢复 xxx skill” | 可逆禁用或恢复，并同步处理各 agent 目录里的软链 |
| “删除 xxx skill” / “清空禁用区” | 说明影响并等你确认后再备份删除 |
| “给 skill 加上新 skill 自动巡检” | 把 SessionStart hook 写入检测到的 Agent 配置 |

换一种说法也没关系，只要表达出上述意图即可。

### 3. 让 Agent 安装新 skill 时会发生什么

1. Agent 先运行预检（本地目录、`owner/repo`、git 地址，或你给出的名称/描述）。
2. 预检结果：
   - **可装**：继续安装；
   - **中度相似**：展示相似项，你确认后继续；
   - **重复 / 同名冲突 / 高度相似**：Agent 不会擅自安装，而是列出最相似的 skill（id、分数、原因），让你选择复用已有、改名、跳过或强制安装。
3. 安装完成后刷新目录，并告诉你新 skill 的分类和如何调整。

### 4. 让 Agent 清理 skill 时会发生什么

Agent 会先说明会影响哪些软链/副本，然后让你选择：

- **禁用（推荐）**：可逆，之后可以随时恢复；
- **删除**：先打包备份，再移除。

未经你明确确认，Agent 不会执行删除。

## 手动使用 CLI（可选）

适合想在终端里直接操作、写脚本或接入 CI 的场景。

克隆仓库后直接运行：

```bash
git clone https://github.com/faukwaa/skillkeeper.git
cd skillkeeper
python3 scripts/skillkeeper.py scan
```

已作为 skill 安装的话，脚本在 `~/.agents/skills/skillkeeper/scripts/skillkeeper.py`：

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

## Windows 使用说明

需要先安装 Python 3.8+ 和 Node.js（仅 `npx skills add` 及相关安装命令需要 Node）。Windows 下用 `py -3`（Python Launcher）或 `python` 代替示例里的 `python3`。

**安装**（PowerShell）：

```powershell
npx skills add faukwaa/skillkeeper -g -y
```

或手动复制：

```powershell
New-Item -ItemType Directory -Force "$HOME\.agents\skills\skillkeeper" | Out-Null
Copy-Item SKILL.md "$HOME\.agents\skills\skillkeeper\" -Recurse
Copy-Item scripts "$HOME\.agents\skills\skillkeeper\" -Recurse
```

**直接运行 CLI**（PowerShell）：

```powershell
git clone https://github.com/faukwaa/skillkeeper.git
cd skillkeeper
py -3 scripts\skillkeeper.py scan

# 已作为 skill 安装时：
$SM = "$HOME\.agents\skills\skillkeeper\scripts\skillkeeper.py"
python "$SM" agents
python "$SM" unify --dry-run
python "$SM" scan
python "$SM" list --category 前端设计
python "$SM" check vercel-labs/agent-skills
```

CMD 下路径用 `%USERPROFILE%`：

```bat
python "%USERPROFILE%\.agents\skills\skillkeeper\scripts\skillkeeper.py" scan
```

数据目录在 `C:\Users\<用户名>\.agents\` 下：真源 `skills\`、数据 `skillkeeper\`、禁用区 `skills-disabled\`。

**软链权限**：Windows 默认需要开启“开发者模式”或以管理员身份运行，才能创建符号链接。没有权限时 `unify` 会自动退化为复制；也可以显式使用 `unify --copy`，或在 `C:\Users\<用户名>\.agents\skillkeeper\config.json` 里设置：

```json
{
  "copy_mode": true
}
```

注意：复制模式下，`disable` / `delete` 无法像软链那样从其他 agent 目录摘除副本，需要手动清理对应副本。

**Hook**：`hook-install` 生成的命令是 POSIX shell 语法（含 `2>/dev/null || true`），在 cmd / PowerShell 下可能无法执行。如果 Windows 上的工具不是用 Git Bash 等 POSIX shell 运行 hook，请手动写入 `settings.json`（JSON 中反斜杠需写成 `\\`）：

```json
{
  "hooks": {
    "SessionStart": [
      { "hooks": [ { "type": "command", "command": "py -3 \"C:\\Users\\<用户名>\\.agents\\skills\\skillkeeper\\scripts\\skillkeeper.py\" hook" } ] }
    ]
  }
}
```

## CLI 命令速查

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

`$SM hook-install`（或直接在 Agent 里让它安装巡检 hook）会向存在的 `~/.claude/settings.json`、`~/.qoder-cn/settings.json` 追加一个 `SessionStart` hook（原文件先备份）。会话启动时若 `~/.agents/skills` 出现了上次扫描后新增的 skill，会自动重扫、比对并注入一条简洁提示，否则静默。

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
