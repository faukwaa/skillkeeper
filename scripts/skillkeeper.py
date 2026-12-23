#!/usr/bin/env python3
"""skillkeeper: inventory, classify, dedupe, clean and pre-check skills across AI coding agents.

Canonical store: ~/.agents/skills (overridable via SKILLMGR_HOME or config.json).
Data:            ~/.agents/skillkeeper/{catalog.json,overrides.json,state.json,config.json,trash/}
Disabled store:  ~/.agents/skills-disabled/

Agent skill directory map: scripts/agents.json (from the open-source `skills` CLI AGENT_SPECS).
Only Python 3.8+ stdlib is required.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

VERSION = "1.0.0"

HOME_DIR = Path(os.environ.get("SKILLMGR_HOME") or Path.home()).expanduser()
AGENTS_DIR = HOME_DIR / ".agents"
CANONICAL = AGENTS_DIR / "skills"
DATA_DIR = AGENTS_DIR / "skillkeeper"
CATALOG = DATA_DIR / "catalog.json"
OVERRIDES = DATA_DIR / "overrides.json"
STATE = DATA_DIR / "state.json"
CONFIG = DATA_DIR / "config.json"
TRASH = DATA_DIR / "trash"
DISABLED = AGENTS_DIR / "skills-disabled"
DISABLED_MANIFEST = DISABLED / ".manifest.json"
REGISTRY_FILE = Path(__file__).resolve().parent / "agents.json"
REL_LINK_PREFIX = "../../.agents/skills/"
DEFAULT_THRESHOLD = 0.30
DEFAULT_PLUGIN_GLOBS = ["{home}/.qoder-cn/plugins/cache/*/*/*/skills/*"]

# 分类规则：顺序匹配，先命中先生效；英文按词边界，中文按子串；可在 overrides.json 中逐条改写
CATEGORY_RULES = [
    ("投资研究", ["investment", "earnings", "thesis", "portfolio-review", "stock", "news-pulse", "估值", "投资", "财报", "选股", "公司研究", "买方", "卖方", "异动"]),
    ("微信生态", ["小程序", "小游戏", "公众号", "gzh", "wemp", "wechat", "微信"]),
    ("文档办公", ["office", "docx", "xlsx", "pptx", "powerpoint", "word", "excel", "wps", "pdf", "文档", "表格", "演示", "公文", "幻灯片"]),
    ("测试与质量", ["qa", "test", "playwright", "e2e", "coverage", "bug", "reproduce", "triage", "sentry", "验收", "测试", "质量", "缺陷", "回归"]),
    ("图表与可视化", ["diagram", "chart", "mermaid", "flowchart", "架构图", "流程图", "可视化", "图表"]),
    ("后端与数据", ["java", "spring", "mysql", "postgres", "database", "sql", "redis", "cache", "backend", "后端", "数据库", "缓存", "接口", "服务端", "计费"]),
    ("前端工程", ["vue", "nuxt", "vite", "vitest", "pinia", "unocss", "tsdown", "turborepo", "pnpm", "nitro", "vueuse", "jsx", "typescript", "javascript", "monorepo", "simplify", "构建"]),
    ("前端设计", ["design", "ui", "ux", "figma", "tailwind", "shadcn", "visual", "aesthetic", "css", "animate", "motion", "frontend", "brand", "banner", "prototype", "canvas", "scroll", "layout", "设计", "视觉", "前端", "动效", "动画", "排版", "原型", "审美", "滚动"]),
    ("站点与部署", ["sites", "vitepress", "slidev", "deploy", "cloudflare", "vercel", "部署", "上线", "站点", "文档站"]),
    ("工程流程", ["git", "branch", "pull request", "code review", "ci", "cd", "pipeline", "release", "roadmap", "prd", "user-story", "persona", "jobs-to-be-done", "strategy", "planning", "prioritization", "discovery", "opportunity", "workshop", "pmp", "hkdev", "team-projects", "epic", "backlog", "customer", "voice", "interview", "需求", "发布", "流程", "规划", "评审", "项目管理", "产品", "访谈", "客户"]),
    ("知识检索与元技能", ["skill", "context7", "qmind", "memory", "wiki", "检索", "知识", "搜索", "find-skills", "元技能", "提示词"]),
]


def eprint(*a):
    print(*a, file=sys.stderr)


def ensure_dirs():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    TRASH.mkdir(parents=True, exist_ok=True)
    DISABLED.mkdir(parents=True, exist_ok=True)
    CANONICAL.mkdir(parents=True, exist_ok=True)


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(p, obj):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(p) + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def load_config():
    cfg = load_json(CONFIG, {})
    return cfg if isinstance(cfg, dict) else {}


# ---------------- agent registry ----------------
def _config_home():
    env = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if env:
        return Path(env)
    if os.name == "nt":
        appdata = os.environ.get("APPDATA", "").strip()
        if appdata:
            return Path(appdata)
    return HOME_DIR / ".config"


def _expand(tpl):
    return Path(tpl.format(home=str(HOME_DIR), config=str(_config_home()))).expanduser()


def load_agents():
    data = load_json(REGISTRY_FILE, {"agents": []})
    return data.get("agents", [])


def agent_global_dirs():
    """Returns {agent_id: [Path, ...]} for every known agent (global skill dirs)."""
    out = {}
    for a in load_agents():
        dirs = []
        if a.get("global"):
            dirs.append(_expand(a["global"]))
        for lg in a.get("legacyGlobal", []):
            dirs.append(_expand(lg))
        # dedupe preserving order
        seen, uniq = set(), []
        for d in dirs:
            s = str(d)
            if s not in seen:
                seen.add(s)
                uniq.append(d)
        out[a["id"]] = {"name": a.get("name", a["id"]), "dirs": uniq, "readsCanonical": a.get("globalReadsCanonical", True)}
    return out


def agent_project_dirs(cwd):
    """Returns {agent_id: Path} for project-level skill dirs in cwd (existing or not)."""
    out = {}
    for a in load_agents():
        rel = a.get("project")
        if rel:
            out[a["id"]] = Path(cwd) / rel
    return out


def existing_global_skill_dirs(include_canonical=False):
    """Ordered unique list of (dir, [agent names]) that currently exist on disk."""
    order, by_dir = [], {}
    for aid, info in agent_global_dirs().items():
        for d in info["dirs"]:
            if not d.is_dir():
                continue
            if d.resolve() == CANONICAL.resolve():
                if not include_canonical:
                    continue
            key = str(d)
            if key not in by_dir:
                by_dir[key] = {"path": d, "agents": []}
                order.append(key)
            if info["name"] not in by_dir[key]["agents"]:
                by_dir[key]["agents"].append(info["name"])
    return [by_dir[k] for k in order]


def project_skill_dirs(cwd):
    out, seen = [], set()
    for aid, d in agent_project_dirs(cwd).items():
        if d.is_dir():
            key = str(d.resolve())
            if key not in seen:
                seen.add(key)
                out.append(d)
    return out


def plugin_globs():
    cfg = load_config()
    globs = cfg.get("plugin_globs", DEFAULT_PLUGIN_GLOBS)
    out = []
    for g in globs:
        g = g.replace("{home}", str(HOME_DIR)).replace("{config}", str(_config_home()))
        out.append(Path(g).expanduser())
    return out


# ---------------- parsing ----------------
def parse_frontmatter(md_text):
    meta = {}
    m = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", md_text, re.S)
    if not m:
        return meta
    lines = m.group(1).split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.lstrip().startswith("#") or line.startswith((" ", "\t")):
            i += 1
            continue
        km = re.match(r"^([A-Za-z0-9_-]+)\s*:\s*(.*)$", line)
        if not km:
            i += 1
            continue
        key, val = km.group(1), km.group(2).strip()
        if val in (">", "|", ">-", "|-"):
            block = []
            i += 1
            while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            meta[key] = (" " if val.startswith(">") else "\n").join(block).strip()
            continue
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        meta[key] = val
        i += 1
    return meta


def read_skill_meta(path):
    sk = Path(path) / "SKILL.md"
    if not sk.is_file():
        return None
    try:
        text = sk.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return None
    fm = parse_frontmatter(text)
    return {
        "name": (fm.get("name") or Path(path).name).strip(),
        "description": " ".join((fm.get("description") or "").split()),
        "when_to_use": " ".join((fm.get("when_to_use") or "").split()),
        "raw": text,
    }


def dir_stats(path):
    files = bytes_ = 0
    has = {"scripts": False, "references": False, "assets": False}
    for dp, dn, fn in os.walk(path):
        dn[:] = [d for d in dn if d not in ("node_modules", ".git")]
        rel = Path(dp).relative_to(path)
        top = rel.parts[0] if rel.parts else ""
        if top in has:
            has[top] = True
        for f in fn:
            files += 1
            try:
                bytes_ += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return files, bytes_, has


def auto_summary(desc, limit=70):
    desc = (desc or "").strip()
    if not desc:
        return ""
    m = re.search(r"[。！？!?]|\.\s", desc)
    s = desc[: m.end()] if m and m.end() <= limit + 20 else desc
    s = s.strip().rstrip("。.")
    if len(s) > limit:
        s = s[:limit] + "…"
    return s


def content_hash(raw_text):
    return hashlib.sha256(raw_text.encode("utf-8", "replace")).hexdigest()[:16]


# ---------------- classification & similarity ----------------
STOP = set("""a an the to of for and or in on with use when user users skill skills this that is are be as by it its from you your can do does should will would if then than into not no but at all any also such using used make sure must may only more most other each per via so we our their they them has have had was were which who what how why where while about over under again further once here there both few own same just very""".split())

_KW_CACHE = {}


def _kw_re(kw):
    if kw not in _KW_CACHE:
        if re.search(r"[\u4e00-\u9fff]", kw):
            _KW_CACHE[kw] = re.compile(re.escape(kw))
        else:
            body = r"[\s_\-]+".join(re.escape(w) for w in re.split(r"[\s\-_]+", kw))
            _KW_CACHE[kw] = re.compile(r"(?<![a-z0-9])" + body + r"(?:s|es|ed|ing)?(?![a-z0-9])")
    return _KW_CACHE[kw]


def classify(name, description, extra=""):
    text = f"{name} {description} {extra}".lower()
    for cat, kws in CATEGORY_RULES:
        for kw in kws:
            if _kw_re(kw).search(text):
                return cat
    return "其他"


def tokens(text):
    text = (text or "").lower()
    words = re.findall(r"[a-z0-9]{2,}", text)
    cjk = re.findall(r"[\u4e00-\u9fff]", text)
    bigrams = [cjk[i] + cjk[i + 1] for i in range(len(cjk) - 1)]
    return {w for w in words if w not in STOP} | set(bigrams)


def name_tokens(name):
    return {t for t in re.split("[-_:/. ]+", (name or "").lower()) if t and t not in STOP}


def dice(a, b):
    return 2.0 * len(a & b) / (len(a) + len(b)) if a and b else 0.0


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def prepare_entry(ent):
    ent = dict(ent)
    ent["_toks"] = tokens((ent.get("description") or "") + " " + " ".join(ent.get("tags") or []))
    ent["_ntoks"] = name_tokens(ent.get("name", ""))
    return ent


def score_pair(cand, ent, cand_toks, cand_ntoks):
    desc_d = dice(cand_toks, ent.get("_toks", set()))
    name_j = jaccard(cand_ntoks, ent.get("_ntoks", set()))
    same_name = cand["name"].lower() == ent["name"].lower()
    same_content = bool(cand.get("hash") and cand.get("hash") == ent.get("hash"))
    score = max(desc_d, 0.6 * name_j + 0.4 * desc_d)
    if cand.get("category") and ent.get("category") == cand.get("category") and score >= 0.15:
        score = min(1.0, score + 0.08)
    if same_name:
        # 同名时按内容/描述判断是否重复，仅重名但功能不同应落到“同名冲突”
        score = 1.0 if same_content else desc_d
    reasons = []
    if same_name:
        reasons.append("同名")
    if same_content:
        reasons.append("内容相同")
    shared_name = sorted(cand_ntoks & ent.get("_ntoks", set()))
    if shared_name:
        reasons.append("名称词重叠:" + ",".join(shared_name[:4]))
    shared = sorted(cand_toks & ent.get("_toks", set()))
    if desc_d >= 0.15:
        reasons.append(f"描述重叠{desc_d:.2f}(" + ",".join(shared[:6]) + ")")
    return score, reasons, same_name


def verdict_for(matches):
    same = [m for m in matches if m[2]]
    if same:
        best = same[0]
        if best[0] >= 0.5 or "内容相同" in best[1]:
            return "重复(不建议装)", f"已有同名同功能 skill `{best[3]['id']}`"
        return "同名冲突(慎装)", f"已有同名但功能不同的 skill `{best[3]['id']}`，建议改名或跳过"
    if not matches:
        return "可装", "未发现相似 skill"
    top = matches[0]
    if top[0] >= 0.55:
        return "高度相似(慎装)", f"与 `{top[3]['id']}` 高度重叠 {top[0]:.2f}，建议二选一或说明差异后再装"
    if top[0] >= DEFAULT_THRESHOLD:
        return "中度相似(注意)", f"与 `{top[3]['id']}` 相似 {top[0]:.2f}，触发词可能互相竞争"
    return "可装", "未发现相似 skill"


# ---------------- scanning ----------------
def _entry_from_dir(eid, path, real, root, source_type, name_for_classify=None, extra=None):
    meta = read_skill_meta(real)
    if meta is None:
        return None
    files, nbytes, has = dir_stats(real)
    ent = {
        "id": eid, "name": meta["name"], "source_type": source_type,
        "root": str(root), "path": str(path), "real_path": str(real),
        "description": meta["description"],
        "category": classify(name_for_classify or path.name, meta["description"]),
        "tags": [], "hash": content_hash(meta["raw"]),
        "files": files, "bytes": nbytes,
        "has_scripts": has["scripts"], "has_references": has["references"], "has_assets": has["assets"],
        "installed_at": None, "lock_source": None,
    }
    if extra:
        ent.update(extra)
    return ent


def _is_under(p, base):
    try:
        Path(p).resolve().relative_to(Path(base).resolve())
        return True
    except Exception:
        return False


def iter_skill_dirs(root, _base=None):
    """Yield (path, rel_posix) for every directory containing SKILL.md under root.

    Descends through category directories that are not themselves skills (e.g. Hermes
    `creative/<skill>/SKILL.md`). Stops at a skill dir, skips hidden dirs, and never
    traverses through symlinked dirs.
    """
    root = Path(root)
    base = Path(_base) if _base else root
    if not root.is_dir():
        return
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name)
    except OSError:
        return
    for c in children:
        if c.name.startswith("."):
            continue
        if not c.is_dir():
            continue
        if (c / "SKILL.md").is_file():
            yield c, c.relative_to(base).as_posix()
            continue
        if c.is_symlink():
            continue
        yield from iter_skill_dirs(c, base)


def iter_broken_links(root):
    """Yield broken symlinks under root (without following symlinked dirs)."""
    root = Path(root)
    if not root.is_dir():
        return
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name)
    except OSError:
        return
    for c in children:
        if c.name.startswith("."):
            continue
        if c.is_symlink():
            if not c.exists():
                yield c
            continue
        if c.is_dir() and not (c / "SKILL.md").is_file():
            yield from iter_broken_links(c)


def iter_symlinks(root):
    """Yield symlinks under root, descending into category dirs but not into skill dirs."""
    root = Path(root)
    if not root.is_dir():
        return
    try:
        children = sorted(root.iterdir(), key=lambda p: p.name)
    except OSError:
        return
    for c in children:
        if c.name.startswith("."):
            continue
        if c.is_symlink():
            yield c
            continue
        if c.is_dir() and not (c / "SKILL.md").is_file():
            yield from iter_symlinks(c)


def collect_entries(cwd=None):
    ensure_dirs()
    cwd = Path(cwd or os.getcwd())
    entries, broken = {}, []
    lock = load_json(AGENTS_DIR / ".skill-lock.json", {}).get("skills", {})
    canon_resolved = CANONICAL.resolve() if CANONICAL.exists() else CANONICAL

    # 1) canonical
    if CANONICAL.is_dir():
        broken.extend(str(p) for p in iter_broken_links(CANONICAL))
        for p, rel in iter_skill_dirs(CANONICAL):
            real = p.resolve()
            if not real.is_dir():
                broken.append(str(p))
                continue
            lk = lock.get(rel, {}) or lock.get(p.name, {})
            e = _entry_from_dir(rel, p, real, AGENTS_DIR, "user",
                                extra={"installed_at": lk.get("installedAt"), "lock_source": lk.get("source")})
            if e:
                entries[rel] = e

    # 2) other agent global dirs
    for info in existing_global_skill_dirs(include_canonical=False):
        d = info["path"]
        if d.resolve() == canon_resolved:
            continue
        broken.extend(str(p) for p in iter_broken_links(d))
        for p, rel in iter_skill_dirs(d):
            real = p.resolve()
            if _is_under(real, CANONICAL):
                continue
            if p.name not in entries:
                eid = p.name
            else:
                eid = f"{d.parent.name}:{rel}"
            if eid in entries:
                eid = f"{d.parent.name}:{rel}"
            if eid in entries:
                continue
            extra = {"agents": info["agents"], "external": True}
            if "/" in rel:
                extra["group"] = rel.rsplit("/", 1)[0]
            e = _entry_from_dir(eid, p, real, d.parent, "user", extra=extra)
            if e:
                entries[eid] = e

    # 3) plugin skill globs
    for g in plugin_globs():
        for sk in __import__("glob").glob(str(g)):
            skp = Path(sk)
            if not skp.is_dir() or not (skp / "SKILL.md").is_file():
                continue
            parts = skp.parts
            plugin = parts[-4] if len(parts) >= 4 else "plugin"
            ver = parts[-3] if len(parts) >= 3 else ""
            eid = f"{plugin}:{skp.name}"
            if eid in entries:
                prev = entries[eid]
                if ver <= prev.get("version", ""):
                    continue
            e = _entry_from_dir(eid, skp, skp, plugin, "plugin",
                                name_for_classify=f"{plugin} {skp.name}",
                                extra={"plugin": plugin, "version": ver})
            if e:
                entries[eid] = e

    # 4) project-level dirs in cwd
    repo_name = cwd.name
    for pr in project_skill_dirs(cwd):
        for p, rel in iter_skill_dirs(pr):
            real = p.resolve()
            if not real.is_dir():
                continue
            if _is_under(real, CANONICAL):
                continue
            eid = f"project:{repo_name}:{rel}"
            if eid in entries:
                continue
            extra = {"group": rel.rsplit("/", 1)[0]} if "/" in rel else None
            e = _entry_from_dir(eid, p, real, cwd, "project", extra=extra)
            if e:
                entries[eid] = e

    # overrides
    ov = load_json(OVERRIDES, {})
    for eid, ent in entries.items():
        o = ov.get(eid)
        if o:
            for k in ("category", "tags", "note", "aliases"):
                if k in o:
                    ent[k] = o[k]
            if o.get("summary"):
                ent["summary"] = o["summary"]
    for ent in entries.values():
        if not ent.get("summary"):
            ent["summary"] = auto_summary(ent.get("description", ""))

    by_name = {}
    for ent in entries.values():
        by_name.setdefault(ent["name"].lower(), []).append(ent["id"])
    same_name = {k: v for k, v in by_name.items() if len(v) > 1}
    return entries, broken, same_name


def find_similar_pairs(entries, threshold=DEFAULT_THRESHOLD, limit=None):
    items = [prepare_entry(e) for e in entries.values()]
    pairs = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            if a["name"].lower() == b["name"].lower():
                continue
            score, reasons, _ = score_pair(a, b, a["_toks"], a["_ntoks"])
            if score >= threshold:
                pairs.append((round(score, 3), a["id"], b["id"], reasons))
    pairs.sort(reverse=True)
    return pairs[:limit] if limit else pairs


def scan_catalog(cwd=None):
    entries, broken, same_name = collect_entries(cwd)
    cat = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "cwd": str(cwd or os.getcwd()),
        "canonical": str(CANONICAL),
        "count": len(entries),
        "skills": entries,
        "issues": {"broken_links": broken, "same_name": same_name},
    }
    save_json(CATALOG, cat)
    disk = sorted(p.name for p in CANONICAL.iterdir() if p.is_dir() and not p.name.startswith(".")) if CANONICAL.is_dir() else []
    save_json(STATE, {"known": disk, "last_hook": load_json(STATE, {}).get("last_hook")})
    return cat


def load_catalog(auto_scan=True):
    cat = load_json(CATALOG, None)
    if cat is None and auto_scan:
        cat = scan_catalog()
    return cat


def resolve_entry(cat, ref):
    sk = cat["skills"]
    if ref in sk:
        return ref, sk[ref]
    hits = [eid for eid, e in sk.items() if e["name"] == ref or eid.split(":")[-1] == ref]
    if len(hits) == 1:
        return hits[0], sk[hits[0]]
    if not hits:
        hits = [eid for eid, e in sk.items() if e["source_type"] == "user" and eid.startswith(ref)]
    if len(hits) == 1:
        return hits[0], sk[hits[0]]
    if not hits:
        raise SystemExit(f"skill not found: {ref}")
    raise SystemExit(f"'{ref}' is ambiguous, use full id: {', '.join(hits[:10])}")


# ---------------- candidate loading (check / install) ----------------
def looks_like_repo(s):
    return bool(re.match(r"^(https?://|git@)", s) or re.match(r"^[\w.-]+/[\w.-]+$", s))


def repo_url(target):
    if re.match(r"^(https?://|git@)", target):
        return target
    return f"https://github.com/{target}.git"


def canonical_from_dir(d):
    meta = read_skill_meta(d)
    if meta is None:
        return None
    files, nbytes, has = dir_stats(d)
    return {
        "name": meta["name"], "description": meta["description"], "path": str(d),
        "category": classify(meta["name"], meta["description"]),
        "hash": content_hash(meta["raw"]),
        "files": files, "bytes": nbytes, "has_scripts": has["scripts"],
    }


def load_candidates(target=None, name=None, desc=None):
    if target and Path(target).expanduser().is_dir():
        d = Path(target).expanduser().resolve()
        c = canonical_from_dir(d)
        if not c:
            raise SystemExit(f"no readable SKILL.md in {d}")
        return [c], None
    if target and looks_like_repo(target):
        tmp = tempfile.mkdtemp(prefix="skillkeeper-")
        r = subprocess.run(["git", "clone", "--depth", "1", "--quiet", repo_url(target), os.path.join(tmp, "repo")],
                           capture_output=True, text=True, timeout=180)
        if r.returncode != 0:
            shutil.rmtree(tmp, ignore_errors=True)
            raise SystemExit(f"git clone failed: {r.stderr.strip()[:300]}")
        repo = Path(tmp) / "repo"
        cands = []
        for sk in repo.rglob("SKILL.md"):
            parts = sk.relative_to(repo).parts
            if any(x in ("node_modules", ".git") for x in parts) or len(parts) > 6:
                continue
            c = canonical_from_dir(sk.parent)
            if c:
                cands.append(c)
        seen = {}
        for c in sorted(cands, key=lambda x: (len(x["path"]), x["path"])):
            seen.setdefault(c["name"], c)
        if not seen:
            shutil.rmtree(tmp, ignore_errors=True)
            raise SystemExit(f"no skill (SKILL.md) found in repo {target}")
        return list(seen.values()), tmp
    if name or desc:
        c = {"name": name or "(unnamed)", "description": desc or "", "path": None,
             "category": classify(name or "", desc or ""), "hash": None, "files": 0, "bytes": 0, "has_scripts": False}
        return [c], None
    raise SystemExit("Provide a local dir, owner/repo, git URL, or --name/--desc")


def compare_candidates(cands, cat, threshold=DEFAULT_THRESHOLD, topn=5):
    entries = [prepare_entry(e) for e in cat["skills"].values()]
    out = []
    for c in cands:
        cc = dict(c)
        cc["_toks"] = tokens(c.get("description", ""))
        cc["_ntoks"] = name_tokens(c.get("name", ""))
        matches = []
        for e in entries:
            score, reasons, same_name = score_pair(cc, e, cc["_toks"], cc["_ntoks"])
            if same_name or score >= threshold:
                matches.append((round(score, 3), reasons, same_name, e))
        matches.sort(key=lambda x: x[0], reverse=True)
        verdict, advice = verdict_for(matches)
        out.append({
            "candidate": c, "verdict": verdict, "advice": advice,
            "matches": [
                {"id": m[3]["id"], "name": m[3]["name"], "score": m[0], "reasons": m[1],
                 "source_type": m[3]["source_type"], "category": m[3].get("category"),
                 "summary": m[3].get("summary", "")[:60]}
                for m in matches[:topn]
            ],
        })
    return out


def print_check_report(results, as_json=False):
    if as_json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
        return
    for r in results:
        c = r["candidate"]
        print(f"== {c['name']}  [{r['verdict']}]")
        if c.get("description"):
            print(f"   desc: {c['description'][:120]}")
        print(f"   advice: {r['advice']}")
        for m in r["matches"]:
            print(f"   - {m['id']} ({m['source_type']}/{m['category']}) score={m['score']} | {'; '.join(m['reasons'])} | {m['summary']}")


# ---------------- linking / unifying ----------------
def _rel_link_target(name, link_path):
    return os.path.relpath(CANONICAL / name, link_path.parent)


def make_link(name, link_path, copy_mode=False):
    """Create link_path -> canonical/<name>. Falls back to copy when symlink is not permitted."""
    src = CANONICAL / name
    link_path = Path(link_path)
    if link_path.is_symlink() or link_path.exists():
        if link_path.is_symlink() and link_path.exists() and _is_under(link_path.resolve(), CANONICAL):
            return "exists"
        if link_path.is_dir() and _is_under(link_path, CANONICAL):
            return "exists"
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if not copy_mode:
        try:
            os.symlink(_rel_link_target(name, link_path), link_path, target_is_directory=True)
            return "linked"
        except OSError:
            pass
    shutil.copytree(src, link_path, symlinks=True)
    return "copied"


def _dirs_identical(a, b):
    a, b = Path(a), Path(b)
    fa = sorted(p.relative_to(a).as_posix() for p in a.rglob("*") if p.is_file() or p.is_symlink())
    fb = sorted(p.relative_to(b).as_posix() for p in b.rglob("*") if p.is_file() or p.is_symlink())
    if fa != fb:
        return False
    for rel in fa:
        pa, pb = a / rel, b / rel
        if pa.is_symlink() or pb.is_symlink():
            if not (pa.is_symlink() and pb.is_symlink()) or os.readlink(pa) != os.readlink(pb):
                return False
        elif pa.read_bytes() != pb.read_bytes():
            return False
    return True


def _link_back_ok(name, link_path, copy_mode):
    link_path = Path(link_path)
    if copy_mode:
        return link_path.is_dir() and not link_path.is_symlink() and (link_path / "SKILL.md").is_file()
    if not link_path.is_symlink():
        return False
    try:
        return link_path.exists() and link_path.resolve() == (CANONICAL / name).resolve()
    except OSError:
        return False


def _remove_partial(path):
    p = Path(path)
    try:
        if p.is_symlink() or p.is_file():
            p.unlink()
        elif p.is_dir():
            shutil.rmtree(p)
    except OSError:
        return False
    return True


class RollbackError(RuntimeError):
    pass


def _move_and_link(p, dest, name, copy_mode):
    """Move p -> dest, then recreate p as a link back. Rolls back if the link fails verification."""
    p, dest = Path(p), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.move(str(p), str(dest))
    except Exception as e:
        if dest.exists() or dest.is_symlink():
            shell = f"; original path {p} may remain as an empty shell" if p.exists() or p.is_symlink() else ""
            raise RollbackError(
                f"move failed midway: {e}; ROLLBACK FAILED (content already moved); "
                f"skill content is preserved at {dest}; move it back to {p} and link manually{shell}"
            ) from e
        raise
    try:
        res = make_link(name, p, copy_mode)
        if not _link_back_ok(name, p, copy_mode):
            raise RuntimeError(f"link verification failed ({res})")
        return res
    except Exception as e:
        failures = []
        if not _remove_partial(p):
            failures.append(f"could not remove partial path {p}")
        keep = dest.exists() or dest.is_symlink()
        restored = False
        if keep and not p.exists() and not p.is_symlink():
            try:
                shutil.move(str(dest), str(p))
                restored = True
            except Exception as re:
                failures.append(f"{type(re).__name__}: {re}")
        if keep and not restored:
            raise RollbackError(
                f"{e}; ROLLBACK FAILED ({'; '.join(failures) or 'destination still present'}); "
                f"skill content is preserved at {dest}; move it back to {p} and link manually"
            ) from e
        raise


def normalize_links(verbose=True, copy_mode=None, dry_run=False):
    """Consolidate real skill dirs from every known agent dir into canonical, then link back."""
    cfg = load_config()
    if copy_mode is None:
        copy_mode = bool(cfg.get("copy_mode", False))
    actions = []

    def act(msg, fn=None):
        prefix = "[dry-run] " if dry_run else ""
        actions.append(prefix + msg)
        if not dry_run and fn:
            fn()

    ensure_dirs()
    for info in existing_global_skill_dirs(include_canonical=False):
        d = info["path"]
        if d.resolve() == CANONICAL.resolve():
            continue
        for b in iter_broken_links(d):
            target = os.readlink(b)
            suffix = (os.sep + os.path.join(".agents", "skills", b.name)).replace("\\", "/")
            if target.replace("\\", "/").endswith(suffix):
                act(f"removed broken link {b}", b.unlink)
        for p, rel in iter_skill_dirs(d):
            if p.is_symlink():
                continue
            if "/" in rel:
                actions.append(f"SKIP nested skill {p} (categorized layout preserved, left untouched)")
                continue
            canon = CANONICAL / p.name
            if not canon.exists() and not canon.is_symlink():
                if not dry_run:
                    try:
                        res = _move_and_link(p, canon, p.name, copy_mode)
                        actions.append(f"promoted {p} -> {canon} ({res} {p})")
                    except Exception as e:
                        suffix = "ROLLBACK FAILED — content preserved at destination" if isinstance(e, RollbackError) else "rolled back, left in place"
                        actions.append(f"ERROR promote {p} -> {canon}: {e} ({suffix})")
                else:
                    actions.append(f"[dry-run] would promote {p} -> {canon} and link back")
            else:
                if _dirs_identical(canon, p):
                    bk = DATA_DIR / "backup" / f"unify-{info['path'].parent.name}-{p.name}-{int(time.time())}"
                    if not dry_run:
                        try:
                            res = _move_and_link(p, bk, p.name, copy_mode)
                            actions.append(f"deduped {p} (identical copy -> backup {bk}), {res}")
                        except Exception as e:
                            suffix = "ROLLBACK FAILED — content preserved at destination" if isinstance(e, RollbackError) else "rolled back, left in place"
                            actions.append(f"ERROR dedupe {p}: {e} ({suffix})")
                    else:
                        actions.append(f"[dry-run] would move identical duplicate {p} to backup and link back")
                else:
                    actions.append(f"CONFLICT {p} differs from {canon}; left untouched (inspect and remove/disable manually)")
    if verbose:
        for a in actions:
            print("  " + a)
        if not actions:
            print("  (nothing to do — already unified)")
    return actions


def links_pointing_to(name):
    out = []
    target = (CANONICAL / name).resolve()
    seen = set()
    for info in existing_global_skill_dirs(include_canonical=False):
        for p in iter_symlinks(info["path"]):
            ok = False
            try:
                ok = p.resolve() == target
            except Exception:
                ok = False
            if not ok:
                try:
                    ok = os.readlink(p).replace("\\", "/").endswith(f"/.agents/skills/{name}")
                except OSError:
                    ok = False
            if ok and str(p) not in seen:
                seen.add(str(p))
                out.append(p)
    return out


def user_skill_dir(ref):
    d = CANONICAL / ref
    if not d.is_dir() or d.is_symlink():
        raise SystemExit(f"not a real skill dir in canonical store: {d}")
    return d


def disable_skill(name):
    src = user_skill_dir(name)
    dst = DISABLED / name
    if dst.exists():
        raise SystemExit(f"already in disabled store: {dst}")
    links = [str(p) for p in links_pointing_to(name)]
    for l in links:
        os.unlink(l)
    shutil.move(str(src), str(dst))
    mf = load_json(DISABLED_MANIFEST, {})
    mf[name] = {"disabled_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "links": links}
    save_json(DISABLED_MANIFEST, mf)
    return len(links)


def restore_skill(name):
    src = DISABLED / name
    if not src.is_dir():
        raise SystemExit(f"not in disabled store: {name}")
    dst = CANONICAL / name
    if dst.exists() or dst.is_symlink():
        raise SystemExit(f"canonical already has: {dst}")
    shutil.move(str(src), str(dst))
    mf = load_json(DISABLED_MANIFEST, {})
    info = mf.pop(name, {})
    save_json(DISABLED_MANIFEST, mf)
    for l in info.get("links", []):
        p = Path(l)
        if not p.exists() and not p.is_symlink():
            try:
                make_link(name, p)
            except Exception:
                pass
    return info


def delete_skill(name, assume_yes=False):
    src = user_skill_dir(name)
    if not assume_yes:
        raise SystemExit("refusing to delete without --yes (a tar.gz backup is written to trash/ first)")
    TRASH.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S")
    arc = TRASH / f"{ts}-{name}.tar.gz"
    with tarfile.open(arc, "w:gz") as tf:
        tf.add(src, arcname=name)
    links = links_pointing_to(name)
    for l in links:
        os.unlink(l)
    shutil.rmtree(src)
    mf = load_json(TRASH / "manifest.json", {})
    mf[arc.name] = {"name": name, "deleted_at": ts, "links": [str(x) for x in links]}
    save_json(TRASH / "manifest.json", mf)
    return arc, len(links)


def purge_disabled(assume_yes=False):
    items = [p for p in DISABLED.iterdir() if p.is_dir() and not p.name.startswith(".")] if DISABLED.is_dir() else []
    if not items:
        return []
    if not assume_yes:
        raise SystemExit(f"about to permanently delete {len(items)} disabled skill(s); add --yes to confirm")
    removed = []
    for p in items:
        shutil.rmtree(p)
        removed.append(p.name)
    save_json(DISABLED_MANIFEST, {})
    return removed


# ---------------- commands ----------------
def cmd_agents(args):
    ag = agent_global_dirs()
    detected = 0
    for aid, info in sorted(ag.items()):
        ex = [d for d in info["dirs"] if d.is_dir()]
        flag = "detected" if ex else "-"
        if ex:
            detected += 1
        dirs = ", ".join(str(d) for d in info["dirs"]) or "(project-only)"
        print(f"{aid:20s} {info['name']:22s} {flag:9s} {dirs}")
    print(f"-- {len(ag)} agents known, {detected} with existing global skill dir(s) on this machine")


def cmd_scan(args):
    cat = scan_catalog()
    by_cat = {}
    for e in cat["skills"].values():
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + 1
    print(f"scanned {cat['count']} skills -> {CATALOG}")
    print("categories: " + ", ".join(f"{k}={v}" for k, v in sorted(by_cat.items(), key=lambda x: -x[1])))
    if cat["issues"]["broken_links"]:
        print("broken links: " + "; ".join(cat["issues"]["broken_links"]))
    if cat["issues"]["same_name"]:
        print("same-name conflicts: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in cat["issues"]["same_name"].items()))
    unclassified = [e["id"] for e in cat["skills"].values() if e["category"] == "其他"]
    if unclassified:
        print(f"uncategorized {len(unclassified)}: " + ", ".join(unclassified[:20]) + ("..." if len(unclassified) > 20 else ""))


def cmd_list(args):
    cat = load_catalog()
    rows = []
    for e in cat["skills"].values():
        if args.category and e["category"] != args.category:
            continue
        if args.type and e["source_type"] != args.type:
            continue
        if args.search:
            q = args.search.lower()
            if q not in (e["id"] + " " + e.get("description", "") + " " + " ".join(e.get("tags") or [])).lower():
                continue
        rows.append(e)
    rows.sort(key=lambda e: (e["category"], e["source_type"] != "user", e["id"]))
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return
    for e in rows:
        print(f"{e['id']:42s} {e['category']:10s} {e['source_type']:7s} {e.get('summary', '')[:70]}")
    print(f"-- {len(rows)} shown (total {cat['count']})")


def cmd_show(args):
    cat = load_catalog()
    _, e = resolve_entry(cat, args.ref)
    print(json.dumps({k: v for k, v in e.items() if not k.startswith("_")}, ensure_ascii=False, indent=1))


def cmd_stats(args):
    cat = load_catalog()
    for title, key in (("by category", "category"), ("by source", "source_type")):
        d = {}
        for e in cat["skills"].values():
            d[e[key]] = d.get(e[key], 0) + 1
        print(title + ": " + "  ".join(f"{k}={v}" for k, v in sorted(d.items(), key=lambda x: -x[1])))
    total_bytes = sum(e.get("bytes", 0) for e in cat["skills"].values())
    total_files = sum(e.get("files", 0) for e in cat["skills"].values())
    print(f"total: {cat['count']} skills, {total_files} files, {total_bytes / 1024 / 1024:.1f} MB; catalog {cat['generated_at']}")


def cmd_dupes(args):
    cat = load_catalog()
    if cat["issues"]["same_name"]:
        print("== same-name conflicts ==")
        for k, ids in cat["issues"]["same_name"].items():
            print(f"  {k}: {', '.join(ids)}")
    pairs = find_similar_pairs(cat["skills"], args.threshold, limit=args.limit)
    print(f"== similar pairs (threshold {args.threshold}, showing {len(pairs)}) ==")
    for score, a, b, reasons in pairs:
        print(f"  {score:.2f}  {a}  <->  {b}  | {'; '.join(reasons)}")


def cmd_check(args):
    cat = load_catalog()
    cands, tmp = load_candidates(args.target, args.name, args.desc)
    try:
        results = compare_candidates(cands, cat, threshold=args.threshold)
        print_check_report(results, as_json=args.json)
        if not args.json:
            print("\nnext: if installable -> `skillkeeper.py install <target>` or `npx skills add <target> -g -y`;"
                  " duplicate/conflict -> reuse existing or rename before installing.")
        bad = [r for r in results if r["verdict"].startswith(("重复", "同名冲突", "高度相似"))]
        sys.exit(2 if bad else 0)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def cmd_install(args):
    cat = load_catalog()
    target = args.target
    cands, tmp = load_candidates(target, args.name, args.desc)
    try:
        results = compare_candidates(cands, cat, threshold=args.threshold)
        print_check_report(results)
        blocking = [r for r in results if r["verdict"].startswith(("重复", "同名冲突", "高度相似"))]
        if blocking and not args.force:
            print("\nblocked by duplicate/conflict (use --force to install anyway, or reuse/rename instead).")
            sys.exit(2)
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)

    if target and Path(target).expanduser().is_dir():
        d = Path(target).expanduser().resolve()
        name = cands[0]["name"]
        dst = CANONICAL / name
        if dst.exists():
            if not args.force:
                raise SystemExit(f"canonical already has {dst}")
            arc = TRASH / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}.tar.gz"
            with tarfile.open(arc, "w:gz") as tf:
                tf.add(dst, arcname=name)
            shutil.rmtree(dst)
        ensure_dirs()
        shutil.copytree(d, dst, symlinks=True)
        for info in existing_global_skill_dirs(include_canonical=False):
            lp = info["path"] / name
            if not lp.exists() and not lp.is_symlink():
                try:
                    make_link(name, lp)
                except Exception:
                    pass
        print(f"\ninstalled local dir {name} -> {dst}")
    else:
        cmd = ["npx", "-y", "skills", "add", target, "-g"]
        if args.agent:
            for a in args.agent.split(","):
                cmd += ["-a", a.strip()]
        cmd += ["-y"]
        print("\nrunning: " + " ".join(cmd))
        r = subprocess.run(cmd)
        if r.returncode != 0:
            raise SystemExit(f"npx skills add failed (exit {r.returncode})")
        print("normalizing links:")
        normalize_links()
    cat = scan_catalog()
    print(f"\ncatalog refreshed: {cat['count']} skills.")
    for r in results:
        eid = r["candidate"]["name"]
        if eid in cat["skills"]:
            e = cat["skills"][eid]
            print(f"installed {eid}: category={e['category']} summary={e['summary']}")
            print(f"  tweak: skillkeeper.py classify {eid} --category <cat> --summary <text>")


def cmd_classify(args):
    cat = load_catalog()
    eid, _ = resolve_entry(cat, args.ref)
    ov = load_json(OVERRIDES, {})
    o = ov.setdefault(eid, {})
    if args.category:
        o["category"] = args.category
    if args.summary:
        o["summary"] = args.summary
    if args.tags is not None:
        o["tags"] = [t.strip() for t in args.tags.split(",") if t.strip()]
    if args.note:
        o["note"] = args.note
    if args.alias:
        o["aliases"] = [x.strip() for x in args.alias.split(",") if x.strip()]
    save_json(OVERRIDES, ov)
    ent = cat["skills"][eid]
    for k in ("category", "tags", "note", "aliases"):
        if k in o:
            ent[k] = o[k]
    if "summary" in o:
        ent["summary"] = o["summary"]
    save_json(CATALOG, cat)
    print(f"updated {eid}: category={ent.get('category')} summary={ent.get('summary')}")


def cmd_unify(args):
    acts = normalize_links(verbose=True, copy_mode=args.copy or None, dry_run=args.dry_run)
    if not args.dry_run:
        cat = scan_catalog()
        print(f"catalog refreshed: {cat['count']} skills.")
    errors = [a for a in acts if a.startswith("ERROR")]
    if errors:
        eprint(f"WARNING: {len(errors)} item(s) failed and were rolled back; see ERROR lines above")
        sys.exit(1)


def cmd_disable(args):
    n = disable_skill(args.name)
    scan_catalog()
    print(f"disabled {args.name}: moved to {DISABLED / args.name}, detached {n} link(s). restore: skillkeeper.py restore {args.name}")


def cmd_restore(args):
    info = restore_skill(args.name)
    scan_catalog()
    print(f"restored {args.name} -> {CANONICAL / args.name}, recreated {len(info.get('links', []))} link(s)")


def cmd_delete(args):
    arc, n = delete_skill(args.name, assume_yes=args.yes)
    scan_catalog()
    print(f"deleted {args.name} (detached {n} link(s)), backup: {arc}")


def cmd_disabled(args):
    mf = load_json(DISABLED_MANIFEST, {})
    dirs = [p.name for p in DISABLED.iterdir() if p.is_dir() and not p.name.startswith(".")] if DISABLED.is_dir() else []
    if not dirs:
        print("disabled store is empty")
        return
    for n in sorted(dirs):
        info = mf.get(n, {})
        print(f"{n:42s} disabled_at={info.get('disabled_at', '?')} links={len(info.get('links', []))}")


def cmd_purge(args):
    removed = purge_disabled(assume_yes=args.yes)
    print("permanently removed: " + (", ".join(removed) if removed else "(none)"))


def cmd_doctor(args):
    cat = load_catalog()
    issues = 0
    print("== doctor ==")
    disk = {p.name for p in CANONICAL.iterdir() if p.is_dir() and not p.name.startswith(".")} if CANONICAL.is_dir() else set()
    canon_parent = str(CANONICAL)
    users = {eid for eid, e in cat["skills"].items()
             if e["source_type"] == "user" and os.path.dirname(e.get("path", "")) == canon_parent}
    new_on_disk = sorted(disk - users)
    missing = sorted(users - disk)
    if new_on_disk:
        issues += 1
        print(f"[unregistered] {len(new_on_disk)} skill(s) on disk not in catalog: {', '.join(new_on_disk)} -> run scan")
    if missing:
        issues += 1
        print(f"[stale] {len(missing)} catalog entr(y/ies) missing on disk: {', '.join(missing)} -> run scan")
    now_broken = []
    for info in existing_global_skill_dirs(include_canonical=False):
        now_broken.extend(str(p) for p in iter_broken_links(info["path"]))
    if now_broken:
        issues += 1
        print(f"[broken links] {len(now_broken)}: " + "; ".join(now_broken[:10]))
    if cat["issues"]["same_name"]:
        issues += 1
        print(f"[same-name] {len(cat['issues']['same_name'])}: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in cat["issues"]["same_name"].items()))
    pairs = find_similar_pairs(cat["skills"], 0.55)
    if pairs:
        print(f"[high similarity >=0.55] {len(pairs)} pair(s):")
        for s, a, b, _ in pairs[:10]:
            print(f"    {s:.2f} {a} <-> {b}")
    # non-symlinked duplicates across agent dirs
    dup_real, nested_real = [], []
    for info in existing_global_skill_dirs(include_canonical=False):
        for p, rel in iter_skill_dirs(info["path"]):
            if p.is_symlink() or _is_under(p.resolve(), CANONICAL):
                continue
            if "/" in rel:
                nested_real.append(str(p))
            else:
                dup_real.append(str(p))
    if dup_real:
        issues += 1
        print(f"[not unified] {len(dup_real)} real skill dir(s) outside canonical store (run `unify`): " + ", ".join(dup_real[:10]))
    if nested_real:
        print(f"[nested layout] {len(nested_real)} categorized skill(s) left in place (scan includes them; unify skips nested layouts): " + ", ".join(nested_real[:5]) + (" ..." if len(nested_real) > 5 else ""))
    dis = [p.name for p in DISABLED.iterdir() if p.is_dir() and not p.name.startswith(".")] if DISABLED.is_dir() else []
    trash = [p.name for p in TRASH.glob("*.tar.gz")] if TRASH.is_dir() else []
    print(f"disabled: {len(dis)}, trash backups: {len(trash)}, catalog: {cat['generated_at']}")
    if issues == 0:
        print("OK: no issues found")


def cmd_hook(args):
    """SessionStart hook entry: emits JSON additionalContext only when new skills appeared."""
    try:
        if not sys.stdin.isatty():
            sys.stdin.read()
    except Exception:
        pass
    try:
        ensure_dirs()
        disk = sorted(p.name for p in CANONICAL.iterdir() if p.is_dir() and not p.name.startswith(".")) if CANONICAL.is_dir() else []
        state = load_json(STATE, {})
        known = set(state.get("known", []))
        new_names = [n for n in disk if n not in known]
        if not new_names:
            return
        cat = scan_catalog()
        lines = []
        for n in new_names[:6]:
            cand = canonical_from_dir(CANONICAL / n)
            if not cand:
                lines.append(f"- {n}: missing SKILL.md")
                continue
            others = {"skills": {k: v for k, v in cat["skills"].items()
                                 if not (v["source_type"] == "user" and v["name"].lower() == cand["name"].lower())}}
            res = compare_candidates([cand], others)[0]
            top = res["matches"][:2]
            sim = "; ".join(f"similar to {m['id']} {m['score']:.2f} ({'/'.join(m['reasons'])})" for m in top) or "no similar skill found"
            lines.append(f"- {n} (suggested category: {cand['category']}): {res['verdict']} - {sim}")
        if len(new_names) > 6:
            lines.append(f"- ...and {len(new_names) - 6} more new skills")
        msg = ("[skillkeeper] detected newly installed skill(s) (auto-scanned and added to catalog):\n" + "\n".join(lines) +
               "\nRun `skillkeeper.py classify / disable / dupes` to adjust.")
        state = load_json(STATE, {})
        state["last_hook"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        save_json(STATE, state)
        if args.plain:
            print(msg)
        else:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": msg}}, ensure_ascii=False))
    except Exception:
        if args.plain:
            raise


def _hook_command():
    script = Path(__file__).resolve()
    return f'python3 "{script}" hook 2>/dev/null || true'


def cmd_hook_install(args):
    targets = args.file if args.file else []
    if not targets:
        for cand in (HOME_DIR / ".claude/settings.json", HOME_DIR / ".qoder-cn/settings.json"):
            if cand.parent.is_dir():
                targets.append(str(cand))
    if not targets:
        raise SystemExit("no settings.json found; pass --file <path>")
    cmd = _hook_command()
    for tf in targets:
        tf = Path(tf)
        s = load_json(tf, {})
        hooks = s.setdefault("hooks", {})
        arr = hooks.setdefault("SessionStart", [])
        if any("skillkeeper" in hk.get("command", "") and " hook" in hk.get("command", "")
               for g in arr for hk in g.get("hooks", [])):
            print(f"already installed: {tf}")
            continue
        if tf.exists():
            shutil.copy2(tf, f"{tf}.bak.{time.strftime('%Y%m%d%H%M%S')}")
        arr.append({"hooks": [{"type": "command", "command": cmd}]})
        save_json(tf, s)
        print(f"hook installed into {tf}: {cmd}")


def main():
    ap = argparse.ArgumentParser(prog="skillkeeper", description="skillkeeper: multi-agent skill inventory/classification/dedupe/cleanup/pre-install check")
    ap.add_argument("--version", action="version", version=f"skillkeeper {VERSION}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("agents", help="list known agents and their skill directories").set_defaults(func=cmd_agents)
    sub.add_parser("scan", help="scan and rebuild catalog").set_defaults(func=cmd_scan)

    p = sub.add_parser("list", help="list skills")
    p.add_argument("--category")
    p.add_argument("--type", choices=["user", "plugin", "project"])
    p.add_argument("--search")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="show one skill")
    p.add_argument("ref")
    p.set_defaults(func=cmd_show)

    sub.add_parser("stats", help="counts by category/source").set_defaults(func=cmd_stats)

    p = sub.add_parser("dupes", help="list same-name conflicts and similar pairs")
    p.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    p.add_argument("--limit", type=int, default=40)
    p.set_defaults(func=cmd_dupes)

    p = sub.add_parser("check", help="pre-install check: local dir | owner/repo | git url | --name --desc")
    p.add_argument("target", nargs="?")
    p.add_argument("--name")
    p.add_argument("--desc")
    p.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("install", help="check then install (npx skills add for repos, copy for local dirs)")
    p.add_argument("target")
    p.add_argument("--name")
    p.add_argument("--desc")
    p.add_argument("--agent", default="", help="comma separated agents passed to `npx skills add -a`")
    p.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    p.add_argument("--force", action="store_true", help="ignore duplicate/conflict verdicts")
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("classify", help="write overrides: category / summary / tags / note / aliases")
    p.add_argument("ref")
    p.add_argument("--category")
    p.add_argument("--summary")
    p.add_argument("--tags")
    p.add_argument("--note")
    p.add_argument("--alias")
    p.set_defaults(func=cmd_classify)

    p = sub.add_parser("unify", help="move real skill dirs from all agent dirs into canonical store and link back")
    p.add_argument("--copy", action="store_true", help="copy instead of symlink (e.g. Windows without symlink permission)")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_unify)

    p = sub.add_parser("disable", help="disable: move to skills-disabled/ and detach links (restorable)")
    p.add_argument("name")
    p.set_defaults(func=cmd_disable)

    p = sub.add_parser("restore", help="restore a disabled skill")
    p.add_argument("name")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("delete", help="delete: tar.gz backup to trash/ then remove (requires --yes)")
    p.add_argument("name")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=cmd_delete)

    sub.add_parser("disabled", help="list disabled store").set_defaults(func=cmd_disabled)

    p = sub.add_parser("purge", help="permanently empty disabled store (requires --yes)")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=cmd_purge)

    sub.add_parser("doctor", help="health check").set_defaults(func=cmd_doctor)

    p = sub.add_parser("hook", help="SessionStart hook entry (JSON additionalContext)")
    p.add_argument("--plain", action="store_true")
    p.set_defaults(func=cmd_hook)

    p = sub.add_parser("hook-install", help="install SessionStart hook into detected agent settings.json")
    p.add_argument("--file", action="append", help="settings.json path (repeatable)")
    p.set_defaults(func=cmd_hook_install)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
