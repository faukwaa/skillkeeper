# skillkeeper

English | [简体中文](README.zh-CN.md)

One catalog, one source of truth, safe cleanup — for the skills installed across **all** your AI coding agents.

If you use Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode, Qoder, Windsurf, Trae, Roo, Kilo, Kiro, Cline, Continue, Goose, Amp, and a dozen more, your `skills/` directories are probably a mess of duplicates, stale copies, and overlapping triggers. `skillkeeper` is an Agent Skill (plus a standalone CLI) that inventories every skill, classifies and describes them, detects duplicates/conflicts, checks a candidate skill before you install it, and cleans up safely.

## Features

- **Inventory & classify** — scans the canonical store (`~/.agents/skills`), every detected agent's global/project skill dirs (78 agents known via [`skills` CLI](https://github.com/vercel-labs/skills) registry), plugin caches, and the current repo. Rule-based categories + per-skill overrides (category, one-line summary, tags, notes).
- **Pre-install check** — `check <local-dir | owner/repo | git-url>` (or `--name/--desc`) compares the candidate against your catalog (name tokens, description Dice similarity, content hash, category) and returns a verdict: `可装` / similar / duplicate / same-name conflict, with advice.
- **Guarded install** — `install` runs the check first, blocks on duplicates/conflicts unless `--force`, then delegates to `npx skills add` for repos (or copies local dirs) and normalizes links.
- **Duplicate & conflict detection** — `dupes` lists same-name conflicts (e.g. a plugin shadowing a user skill) and similar pairs with reasons; `doctor` runs a health check.
- **Unify** — `unify` moves real skill dirs scattered across agent directories into `~/.agents/skills` and links them back (symlink, or copy with `--copy`). Identical copies are backed up and deduped; differing copies are reported and left untouched.
- **Safe cleanup** — two modes for every skill: `disable` (reversible, moved to `~/.agents/skills-disabled/`, links detached, `restore` to undo) or `delete --yes` (tar.gz backup to `trash/` first). `purge --yes` empties the disabled store.
- **Auto-watch hook** — `hook-install` adds a `SessionStart` hook (Claude Code / Qoder CN compatible JSON `additionalContext`) that auto-scans newly installed skills and tells you once if they look similar to or conflict with existing ones.
- **Zero dependencies** — single Python 3.8+ script using only the standard library. macOS, Linux, Windows.

## Install

As an Agent Skill (recommended):

```bash
npx skills add faukwaa/skillkeeper -g -y
```

Or manually: copy `SKILL.md` and `scripts/` into `~/.agents/skills/skillkeeper/`.

Or just clone and run the CLI:

```bash
git clone https://github.com/faukwaa/skillkeeper.git
cd skillkeeper
python3 scripts/skillkeeper.py scan
```

## Quick start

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

## How the check works

For each candidate skill, every catalog entry is scored:

- exact same name → treated as a conflict (duplicate if content/description also match, otherwise same-name conflict);
- description similarity: token Dice coefficient (English words + CJK bigrams, stopwords removed), boosted when the category matches;
- name token Jaccard;
- identical `SKILL.md` hash.

Verdict thresholds: ≥ 0.55 high similarity, ≥ 0.30 moderate similarity (configurable with `--threshold`). Exit code is `2` when something blocking is found, so it can be used in scripts/CI.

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

Data lives in `~/.agents/skillkeeper/`: `catalog.json` (generated; do not edit), `overrides.json` (your category/summary/tags/note/aliases overrides), `state.json`, `trash/`, `backup/`.

## Hook (auto check after install)

`$SM hook-install` adds a `SessionStart` hook to `~/.claude/settings.json` and `~/.qoder-cn/settings.json` (whichever exist; originals are backed up). On session start, if new skill directories appeared in `~/.agents/skills` since the last scan, the hook rescans, compares them with the catalog and injects one concise message; it stays silent otherwise.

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
