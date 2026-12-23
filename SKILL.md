---
name: skillkeeper
description: 多 AI 工具 skill 资产管家：盘点、分类、中文摘要、查重与冲突检测、安装前预检、清理（禁用/删除/恢复）、跨工具目录统一。Inventory, classify, summarize, dedupe, conflict-check, clean up, and pre-check new skills across 70+ AI coding agents (Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode, Qoder, Windsurf, Trae, Roo, Kilo, Kiro, ...). Use when the user asks 有哪些 skill / 盘点 skill / 整理分类 skill / 清理或删除或禁用 skill / 装 skill 前查重 / 有没有相似或冲突的 skill / skill 装在哪 / manage my skills. Always run the pre-install check before installing any new skill.
---

# skillkeeper

Cross-agent skill governance: one catalog, one canonical store, similarity/conflict detection, safe cleanup.

`sm() { python3 "$HOME/.agents/skills/skillkeeper/scripts/skillkeeper.py" "$@"; }` — if running from the source repo, use `python3 scripts/skillkeeper.py`. (`sm agents` etc. below; a shell function avoids zsh's no-word-splitting issue with `SM="python3 ..."`.)

## Core model

- **Canonical store**: `~/.agents/skills/` (real skill dirs). Other agents' dirs are expected to be symlinks pointing here (fallback: copies when symlink is not allowed).
- **Agent dirs**: `scripts/agents.json` maps 78 agents → global + project skill dirs (Claude Code `~/.claude/skills`, Codex `~/.agents/skills` + legacy `~/.codex/skills`, Cursor `~/.cursor/skills`, Gemini `~/.gemini/skills`, Qoder CN `~/.qoder-cn/skills`, ...). Run `sm agents` to see which are detected.
- **Nested layouts**: agents like Hermes organize skills in category subdirs (`~/.hermes/skills/creative/<skill>/SKILL.md`). `scan`/`doctor` discover every nested `SKILL.md` recursively (stopping at skill dirs, skipping hidden dirs), record `group` as the category path, and `unify` never promotes nested skills — it leaves categorized layouts untouched.
- **Data**: `~/.agents/skillkeeper/` — `catalog.json` (generated), `overrides.json` (category/summary/tags/note/aliases per skill id), `state.json`, `trash/`; disabled skills live in `~/.agents/skills-disabled/`.
- Never rewrite upstream `SKILL.md` frontmatter to fix metadata — write to `overrides.json` via `classify`.

## Commands

| Command | Purpose |
|---|---|
| `scan` | Rescan all sources → rebuild catalog, print category counts + broken links + same-name conflicts + uncategorized |
| `list [--category C] [--type user\|plugin\|project] [--search Q] [--json]` | List skills with category/source/summary |
| `show <ref>` | Full record of one skill |
| `stats` | Counts by category/source, files, size |
| `dupes [--threshold 0.3] [--limit N]` | Same-name conflicts + similar pairs with reasons |
| `doctor` | Health check: unregistered/stale entries, broken links, same-name, high similarity, not-unified real dirs |
| `check <dir\|owner/repo\|git-url> \| --name X --desc Y [--json]` | Pre-install check; exit 2 if duplicate/same-name-conflict/high-similarity |
| `install <target> [--agent a,b] [--force]` | check → `npx skills add` (repos) or copy (local dir) → normalize links → rescan |
| `classify <ref> [--category C] [--summary S] [--tags a,b] [--note N] [--alias a,b]` | Write overrides (preferred way to fix category/description) |
| `unify [--dry-run] [--copy]` | Move real dirs found in any agent dir into canonical store and symlink back; identical copies deduped to backup; differing copies reported as CONFLICT and left untouched |
| `disable <name>` / `restore <name>` / `disabled` | Reversible disable (moves to `skills-disabled/`, detaches links) |
| `delete <name> --yes` | tar.gz backup to `trash/` then remove from canonical store + detach links |
| `purge --yes` | Permanently delete everything in disabled store |
| `hook` / `hook-install [--file settings.json]` | SessionStart hook: alerts once about newly installed skills with similarity verdict; `hook-install` merges into detected agent `settings.json` |
| `agents` | Show agent registry and which dirs exist on this machine |

## Workflow: installing a new skill (mandatory pre-check)

1. Run `sm check <target>` (local dir, `owner/repo`, git URL) or `sm check --name ... --desc ...`.
2. Read the verdict:
   - `可装` → proceed.
   - `中度相似(注意)` → show matches, proceed unless user objects.
   - `重复(不建议装)` / `同名冲突(慎装)` / `高度相似(慎装)` → do NOT install silently. Show top matches (id, score, reasons) and ask the user to choose: reuse existing / rename / skip / force.
3. Install with `sm install <target> [--force]` (or `npx skills add <target> -g -y`), then `sm scan` and tell the user the new skill's suggested category and how to tweak it with `classify`.
4. If the user installed a skill themselves outside this workflow, `hook` (next session) or `scan` will pick it up; run `sm dupes` / `sm doctor` to surface conflicts.

## Workflow: inventory / classify / describe

1. `sm scan` → shows counts, uncategorized list, broken links, same-name conflicts.
2. `sm list --category <C>` or `--search <kw>` to inspect; summaries come from the frontmatter description's first sentence.
3. Fix/curate metadata: `sm classify <id> --category <C> --summary "<one-line>" --tags a,b`. Keep the user's own taxonomy consistent; reuse existing category names from `scan` output.
4. For uncategorized items (`其他`), either `classify` them individually or extend `CATEGORY_RULES` in `scripts/skillkeeper.py` and rescan.

## Workflow: cleanup (must let the user choose the mode)

1. Gather candidates: `sm dupes`, `sm doctor`, `sm list` (e.g. near-duplicate families, broken links, unused external copies).
2. Explain the impact (which links/copies will be detached) and ask the user: **disable (reversible, recommended)** or **delete (backed up to tar.gz)**. Never delete without explicit confirmation.
3. Apply:
   - Disable: `sm disable <name>` → reversible with `sm restore <name>`; list with `sm disabled`; permanently remove with `sm purge --yes` after confirmation.
   - Delete: `sm delete <name> --yes` → tar.gz in `~/.agents/skillkeeper/trash/`.
4. Re-run `sm scan` and report counts.

## Workflow: unify directories across agents

- `sm unify --dry-run` first; explain promotions (unique real dirs → canonical), dedupes (identical copies → backup), and CONFLICTs (differing copies, left untouched for manual decision).
- `sm unify` applies; on systems where symlinks are unavailable use `--copy` (or set `copy_mode: true` in `config.json`).

## Config (`~/.agents/skillkeeper/config.json`, optional)

- `copy_mode`: `true` to copy instead of symlink.
- `plugin_globs`: extra glob patterns for plugin/marketplace skills (default includes Qoder CN plugin cache).
- Env `SKILLMGR_HOME`: override home dir (tests/sandboxes).

## Resources

- `scripts/skillkeeper.py` — the CLI (Python 3.8+ stdlib only).
- `scripts/agents.json` — agent directory registry (from the open-source `skills` CLI).
