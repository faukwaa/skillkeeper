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
    return {t for t in re.split(r"[-_:/.\]+", (name or "").lower())[:0] if t and t not in STOP} | {t for t in re.split(r"[-_:/.\]+", (name or "").lower()) if t and t not in STOP}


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
    score = max(desc_d, 0.6 * name_j + 0.4 * desc_d)
    if cand.get("category") and ent.get("category") == cand.get("category") and score >= 0.15:
        score = min(1.0, score + 0.08)
    if same_name:
        score = max(score, 1.0 if (cand.get("hash") and cand.get("hash") == ent.get("hash")) else 0.9)
    reasons = []
    if same_name:
        reasons.append("同名")
    if cand.get("hash") and cand.get("hash") == ent.get("hash"):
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
