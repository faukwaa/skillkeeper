# skillkeeper

English | [简体中文](README.zh-CN.md)

One catalog, one source of truth, safe cleanup — for the skills installed across **all** your AI coding agents.

If you use Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode, Qoder, Windsurf, Trae, Roo, Kilo, Kiro, Cline, Continue, Goose, Amp, and a dozen more, your `skills/` directories are probably a mess of duplicates, stale copies, and overlapping triggers. `skillkeeper` is an Agent Skill (plus a standalone CLI) that inventories every skill, classifies and describes them, detects duplicates/conflicts, checks a candidate skill before you install it, and cleans up safely.

## Features

- **Inventory & classify** — scans the canonical store (`~/.agents/skills`), every detected agent's global/project skill dirs (78 agents known via [`skills` CLI](https://github.com/vercel-labs/skills) registry), plugin caches, and the current repo. Rule-based categories + per-skill overrides (category, one-line summary, tags, notes).
- **Pre-install check** — compares a candidate against your catalog (name tokens, description Dice similarity, content hash, category) and returns a verdict: `可装` / similar / duplicate / same-name conflict, with advice.
- **Guarded install** — the pre-install check runs first; duplicates/conflicts block installation unless you explicitly ask to force it.
- **Duplicate & conflict detection** — lists same-name conflicts (e.g. a plugin shadowing a user skill) and similar pairs with reasons; includes a health check.
- **Unify** — moves real skill dirs scattered across agent directories into `~/.agents/skills` and links them back. Identical copies are backed up and deduped; differing copies are reported and left untouched.
- **Safe cleanup** — reversible `disable` (moved to `~/.agents/skills-disabled/`, links detached, restorable) or backup-then-delete (tar.gz to `trash/` first).
- **Auto-watch hook** — after a new skill is installed, the next session gets a one-time similarity/conflict notice; silent otherwise.
- **Zero dependencies** — single Python 3.8+ script using only the standard library. macOS, Linux, Windows.

## Use inside an agent

### 1. Install the skill

Recommended, via the `skills` CLI:

```bash
npx skills add faukwaa/skillkeeper -g -y
```

Or manually copy `SKILL.md` and `scripts/` into `~/.agents/skills/skillkeeper/` (see "Windows usage" below for Windows).

Start (or restart) a session in any supported agent — the skill is picked up automatically.

### 2. Just ask in natural language

You don't need to memorize commands. Ask in any Agent Skills–capable AI coding tool; the agent reads `SKILL.md`, runs the bundled script, and reports back:

| You can say | What the agent does |
|---|---|
| "What skills do I have installed?" / "Where are my skills stored?" | Lists detected agent dirs, skill counts, category stats, and sources |
| "Organize and classify my skills, add a one-line summary for each" | Classifies each skill and writes category/summary/tags to overrides (never rewrites upstream SKILL.md) |
| "Are there any duplicate, similar, or conflicting skills?" | Lists same-name conflicts and similar pairs with reasons, plus a health check |
| "I want to install `vercel-labs/agent-skills`" | **Runs the pre-install check first**; installs only if clear, or shows matches and lets you decide |
| "Unify the skill directories across my tools" | Shows a dry-run plan first, then consolidates into `~/.agents/skills` and links back after you confirm |
| "Disable xxx skill" / "Restore xxx skill" | Reversible disable/restore, including detaching/recreating agent symlinks |
| "Delete xxx skill" / "Empty the disabled store" | Explains the impact and waits for your confirmation before backing up and deleting |
| "Set up auto-checks for newly installed skills" | Writes the SessionStart hook into detected agent settings |

Any phrasing that expresses the intent works.

### 3. What happens when you ask the agent to install a skill

1. The agent runs the pre-install check (local dir, `owner/repo`, git URL, or the name/description you provide).
2. Verdict handling:
   - **可装** — proceeds with installation;
   - **中度相似** — shows matches and continues after your confirmation;
   - **重复 / 同名冲突 / 高度相似** — does NOT install silently; lists top matches (id, score, reasons) and asks you to choose: reuse existing / rename / skip / force.
3. After installation it refreshes the catalog and tells you the new skill's category and how to tweak it.

### 4. What happens when you ask the agent to clean up

The agent explains which links/copies are affected, then asks you to choose:

- **Disable (recommended)** — reversible, can be restored later;
- **Delete** — backed up first, then removed.

Nothing is deleted without your explicit confirmation.

## Manual CLI (optional)

Useful when you want to work directly in a terminal, write scripts, or wire it into CI.

Clone and run:

```bash
git clone https://github.com/faukwaa/skillkeeper.git
cd skillkeeper
python3 scripts/skillkeeper.py scan
```

If installed as a skill, the script lives at `~/.agents/skills/skillkeeper/scripts/skillkeeper.py`:

```bash
SM="python3 $HOME/.agents/skills/skillkeeper/scripts/skillkeeper.py"

$SM agents                       # 78 known agents, which dirs exist here
$SM unify --dry-run              # see what would be consolidated
$SM unify                        # consolidate into ~/.agents/skills + link back
$SM scan                         # build catalog, show categories / conflicts
$SM list --category 前端设计       # browse
$SM stats
$SM dupes                        # same-name conflicts + similar pairs
$SM doctor                       # health check

$SM check vercel-labs/agent-skills   # or a local dir, or --name X --desc Y
$SM install vercel-labs/agent-skills # check + install + rescan
$SM classify my-skill --category 文档办公 --summary "一句话中文描述" --tags docx,office

$SM disable my-skill             # reversible
$SM restore my-skill
$SM delete my-skill --yes        # backup to trash/ then remove
$SM disabled
$SM purge --yes

$SM hook-install                 # add SessionStart hook to detected settings.json
```

## Windows usage

Requires Python 3.8+ and Node.js (Node is only needed for `npx skills add` and related install commands). On Windows use `py -3` (Python Launcher) or `python` instead of `python3`.

**Install** (PowerShell):

```powershell
npx skills add faukwaa/skillkeeper -g -y
```

Or copy manually:

```powershell
New-Item -ItemType Directory -Force "$HOME\.agents\skills\skillkeeper" | Out-Null
Copy-Item SKILL.md "$HOME\.agents\skills\skillkeeper\" -Recurse
Copy-Item scripts "$HOME\.agents\skills\skillkeeper\" -Recurse
```

**Run the CLI directly** (PowerShell):

```powershell
git clone https://github.com/faukwaa/skillkeeper.git
cd skillkeeper
py -3 scripts\skillkeeper.py scan

# when installed as a skill:
$SM = "$HOME\.agents\skills\skillkeeper\scripts\skillkeeper.py"
python "$SM" agents
python "$SM" unify --dry-run
python "$SM" scan
python "$SM" list --category 前端设计
python "$SM" check vercel-labs/agent-skills
```

In CMD, use `%USERPROFILE%`:

```bat
python "%USERPROFILE%\.agents\skills\skillkeeper\scripts\skillkeeper.py" scan
```

Data lives under `C:\Users\<you>\.agents\`: canonical store `skills\`, data `skillkeeper\`, disabled store `skills-disabled\`.

**Symlink permissions**: Windows requires Developer Mode or an elevated (administrator) shell to create symlinks by default. Without permission, `unify` automatically falls back to copying; you can also pass `unify --copy` or set this in `C:\Users\<you>\.agents\skillkeeper\config.json`:

```json
{
  "copy_mode": true
}
```

Note: in copy mode, `disable` / `delete` cannot detach copies in other agent dirs the way symlinks are detached — remove those copies manually.

**Hook**: `hook-install` generates a POSIX shell command (with `2>/dev/null || true`) that may not work in cmd / PowerShell. If your Windows tool does not run hook commands through a POSIX shell such as Git Bash, configure it manually in `settings.json` (escape backslashes as `\\` in JSON):

```json
{
  "hooks": {
    "SessionStart": [
      { "hooks": [ { "type": "command", "command": "py -3 \"C:\\Users\\<you>\\.agents\\skills\\skillkeeper\\scripts\\skillkeeper.py\" hook" } ] }
    ]
  }
}
```

## CLI command reference

| Command | Purpose |
|---|---|
| `agents` | List known agents and which skill dirs exist here |
| `scan` | Rescan all sources and rebuild catalog; print category counts, broken links, same-name conflicts, uncategorized |
| `list [--category C] [--type user\|plugin\|project] [--search Q] [--json]` | List skills (category / source / summary) |
| `show <ref>` | Full record of one skill |
| `stats` | Counts by category/source, files, size |
| `dupes [--threshold 0.3] [--limit N]` | Same-name conflicts + similar pairs with reasons |
| `doctor` | Health check: unregistered/stale entries, broken links, same-name, high similarity, not-unified real dirs |
| `check <dir\|owner/repo\|git-url> \| --name X --desc Y` | Pre-install check; exit code `2` on blocking verdicts |
| `install <target> [--agent a,b] [--force]` | check → install (`npx skills add` for repos, copy for local dirs) → normalize links → rescan |
| `classify <ref> [--category C] [--summary S] [--tags a,b] [--note N] [--alias a,b]` | Write overrides for category/summary/tags/note/aliases |
| `unify [--dry-run] [--copy]` | Move real dirs from agent dirs into canonical store and link back |
| `disable <name>` / `restore <name>` / `disabled` | Reversible disable / restore / list disabled |
| `delete <name> --yes` | tar.gz backup to `trash/` then remove from canonical store + detach links |
| `purge --yes` | Permanently empty the disabled store |
| `hook` / `hook-install [--file settings.json]` | SessionStart hook entry / install into detected agent settings |

> Note: blocking verdicts from `check` (duplicate / same-name conflict / high similarity) exit with code `2`, ready for scripts and CI.

## How the check works

For each candidate skill, every catalog entry is scored:

- exact same name → treated as a conflict (duplicate if content/description also match, otherwise same-name conflict);
- description similarity: token Dice coefficient (English words + CJK bigrams, stopwords removed), boosted when the category matches;
- name token Jaccard;
- identical `SKILL.md` hash.

Verdict thresholds: ≥ 0.55 high similarity, ≥ 0.30 moderate similarity (configurable with `--threshold`). Exit code is `2` when something blocking is found, so it can be used in scripts/CI.

## Core model

- **Canonical store**: `~/.agents/skills/` holds the real skill dirs. Other agent dirs are expected to be symlinks here; falls back to copies where symlinks are unavailable.
- **Agent dirs**: `scripts/agents.json` maps 78 agents → global + project skill dirs (Claude Code `~/.claude/skills`, Codex `~/.agents/skills` + legacy `~/.codex/skills`, Cursor `~/.cursor/skills`, Gemini `~/.gemini/skills`, Qoder CN `~/.qoder-cn/skills`, ...). Run `$SM agents` to see what's detected.
- **Data**: `~/.agents/skillkeeper/`.
- **Disabled store**: `~/.agents/skills-disabled/`.

## Supported agents

`scripts/agents.json` contains 78 agents (Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode, Qoder / Qoder CN, Windsurf, Trae / Trae CN, Roo Code, Kilo Code, Kiro, Cline, Continue, Goose, Amp, Zed, Warp, Crush, OpenClaw, Hermes Agent, Qwen Code, Kimi Code, MiniMax Code, iFlow, Droid, Junie, AiderDesk, ...) with their global and project skill directories, derived from the open-source [`skills` CLI](https://github.com/vercel-labs/skills) `AGENT_SPECS` table (MIT). Add or edit entries in `agents.json` to support anything else.

## Configuration

`~/.agents/skillkeeper/config.json` (optional):

```json
{
  "copy_mode": false,
  "plugin_globs": ["{home}/.qoder-cn/plugins/cache/*/*/*/skills/*"]
}
```

- `copy_mode` — copy instead of symlink (for filesystems/OSes without symlink permission). Note: in copy mode, cleanup cannot track/enable/disable copies in agent dirs as links.
- `plugin_globs` — glob patterns for marketplace/plugin skills to include in the catalog. `{home}` and `{config}` are expanded.
- `SKILLMGR_HOME` env var overrides the home directory (used by tests).

Data lives in `~/.agents/skillkeeper/`:

| File/Dir | Purpose |
|---|---|
| `catalog.json` | Generated catalog; do not edit |
| `overrides.json` | Category / summary / tags / note / alias overrides |
| `state.json` | Hook scan state |
| `config.json` | Optional config |
| `trash/` | `delete` tar.gz backups and manifest |
| `backup/` | Copies backed up during `unify` dedupe |

## Hook (auto check after install)

`hook-install` adds a `SessionStart` hook to `~/.claude/settings.json` and `~/.qoder-cn/settings.json` (whichever exist; originals are backed up). On session start, if new skill directories appeared in `~/.agents/skills` since the last scan, the hook rescans, compares them with the catalog and injects one concise message; it stays silent otherwise.

Manual hook config (any tool that supports Claude-compatible `SessionStart` hooks):

```json
{
  "hooks": {
    "SessionStart": [
      { "hooks": [ { "type": "command", "command": "python3 \"$HOME/.agents/skills/skillkeeper/scripts/skillkeeper.py\" hook 2>/dev/null || true" } ] }
    ]
  }
}
```

## Limitations

- Classification is rule-based (fast, offline, deterministic). Use `classify` overrides or extend `CATEGORY_RULES` for your own taxonomy.
- Similarity is lexical (names, descriptions, hashes) — it catches overlapping triggers and near-duplicates, not semantic equivalence across different wording.
- `unify` never overwrites differing content silently: conflicts are reported and left in place.
- Plugin marketplaces other than Qoder CN are not scanned by default — add `plugin_globs`.

## Development

```bash
python3 tests/test_skillkeeper.py    # stdlib unittest, isolated fake HOME via SKILLMGR_HOME
```

## License

MIT — see [LICENSE](LICENSE).

Agent registry data in `scripts/agents.json` is derived from the MIT-licensed [`skills`](https://github.com/vercel-labs/skills) CLI.
