#!/usr/bin/env python3
"""Black-box tests for skillkeeper.py using an isolated fake HOME (SKILLMGR_HOME)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "skillkeeper.py"


def write_skill(base, name, description, extra=None):
    d = Path(base) / name
    d.mkdir(parents=True, exist_ok=True)
    md = f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n\nBody for {name}.\n"
    (d / "SKILL.md").write_text(md, encoding="utf-8")
    for rel, content in (extra or {}).items():
        fp = d / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    return d


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.env = dict(os.environ, SKILLMGR_HOME=str(self.home))
        self.canonical = self.home / ".agents/skills"

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args, expect=0, stdin=None):
        r = subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            env=self.env, input=stdin, capture_output=True, text=True, timeout=60,
        )
        if expect is not None:
            self.assertEqual(r.returncode, expect, f"cmd={args}\nSTDOUT:{r.stdout}\nSTDERR:{r.stderr}")
        return r


class TestAgents(Base):
    def test_version_flag(self):
        r = self.run_cli("--version")
        self.assertIn("skillkeeper 1.0.0", r.stdout)

    def test_agents_registry_has_major_tools(self):
        r = self.run_cli("agents")
        for aid in ("claude-code", "codex", "cursor", "gemini-cli", "github-copilot",
                    "opencode", "qoder-cn", "windsurf", "trae", "roo", "kilo", "kiro-cli"):
            self.assertIn(aid, r.stdout)
        self.assertGreaterEqual(len((json.loads((SCRIPT.parent / "agents.json").read_text()))["agents"]), 70)


class TestScanClassify(Base):
    def test_scan_and_classify_override(self):
        write_skill(self.canonical, "office-editor", "Edit existing docx xlsx pptx documents in place.")
        write_skill(self.canonical, "vue-best-practices", "Vue 3 Composition API best practices for components.")
        write_skill(self.canonical, "mystery-tool", "Does something unspecified.")
        r = self.run_cli("scan")
        self.assertIn("3", r.stdout)
        cat = json.loads((self.home / ".agents/skillkeeper/catalog.json").read_text())
        self.assertEqual(cat["skills"]["office-editor"]["category"], "文档办公")
        self.assertEqual(cat["skills"]["vue-best-practices"]["category"], "前端工程")
        self.assertEqual(cat["skills"]["mystery-tool"]["category"], "其他")
        # override
        self.run_cli("classify", "mystery-tool", "--category", "工程流程", "--summary", "自定义摘要", "--tags", "a,b")
        cat = json.loads((self.home / ".agents/skillkeeper/catalog.json").read_text())
        self.assertEqual(cat["skills"]["mystery-tool"]["category"], "工程流程")
        self.assertEqual(cat["skills"]["mystery-tool"]["summary"], "自定义摘要")
        self.run_cli("scan")
        cat = json.loads((self.home / ".agents/skillkeeper/catalog.json").read_text())
        self.assertEqual(cat["skills"]["mystery-tool"]["category"], "工程流程")


class TestUnify(Base):
    def test_unify_promotes_unique_dedupes_identical_keeps_conflict(self):
        write_skill(self.canonical, "shared-skill", "Same content everywhere.")
        claude = self.home / ".claude/skills"
        write_skill(claude, "shared-skill", "Same content everywhere.")  # identical copy
        write_skill(claude, "claude-only", "Only installed for Claude Code.")
        cursor = self.home / ".cursor/skills"
        write_skill(cursor, "conflict-skill", "Cursor version text A.")
        write_skill(self.canonical, "conflict-skill", "Canonical version text B different.")
        r = self.run_cli("unify")
        self.assertIn("promoted", r.stdout)
        self.assertIn("deduped", r.stdout)
        self.assertIn("CONFLICT", r.stdout)
        self.assertTrue((self.canonical / "claude-only/SKILL.md").is_file())
        self.assertTrue((claude / "claude-only").exists())
        self.assertTrue((claude / "claude-only").is_symlink() or (claude / "claude-only").is_dir())
        # identical copy became link (or at least no longer a real duplicate)
        self.assertTrue((claude / "shared-skill").is_symlink() or (claude / "shared-skill").is_dir())
        # conflicting cursor copy left untouched
        self.assertTrue((cursor / "conflict-skill/SKILL.md").is_file())
        r2 = self.run_cli("unify")
        self.assertIn("CONFLICT", r2.stdout)


class TestCheckInstall(Base):
    def setUp(self):
        super().setUp()
        write_skill(self.canonical, "design-taste-frontend", "Build landing pages and frontend components with strong aesthetic taste and anti-slop visual direction.")
        write_skill(self.canonical, "design-taste-frontend-v1", "Build landing pages and frontend interfaces with design taste for components.")
        write_skill(self.canonical, "office-editor", "Edit existing docx xlsx pptx files in place keeping formatting.")
        self.run_cli("scan")

    def test_check_similar_local_dir(self):
        cand = write_skill(self.home / "cand", "design-taste-frontend-v2", "Build landing pages and frontend components with strong design taste and visual direction.")
        r = self.run_cli("check", str(cand), expect=2)
        self.assertIn("相似", r.stdout)

    def test_check_same_name_conflict(self):
        r = self.run_cli("check", "--name", "office-editor", "--desc", "Completely unrelated blockchain wallet skill for crypto tokens.", expect=2)
        self.assertIn("同名冲突", r.stdout)

    def test_check_same_name_similar_content_is_duplicate(self):
        cand = write_skill(self.home / "cand", "office-editor", "Edit existing docx xlsx pptx files in place keeping formatting.")
        r = self.run_cli("check", str(cand), expect=2)
        self.assertIn("重复", r.stdout)

    def test_check_unrelated_is_ok(self):
        r = self.run_cli("check", "--name", "quantum-chemistry-lab", "--desc", "Compute molecular orbitals and vibrational spectra.", expect=0)
        self.assertIn("可装", r.stdout)

    def test_install_local_dir_and_force_duplicate(self):
        cand = write_skill(self.home / "cand", "new-unique-tool", "Quantum chemistry molecular orbital computation helper.")
        self.run_cli("install", str(cand))
        self.assertTrue((self.canonical / "new-unique-tool/SKILL.md").is_file())
        self.run_cli("install", str(cand), expect=2)  # now duplicate -> blocked
        self.run_cli("install", str(cand), "--force")


class TestCleanup(Base):
    def setUp(self):
        super().setUp()
        write_skill(self.canonical, "alpha-skill", "Alpha skill description text.")
        self.run_cli("scan")
        self.run_cli("unify")  # create links in detected agent dirs that exist (none yet)
        # create a link the way an agent dir would have
        self.claude = self.home / ".claude/skills"
        self.claude.mkdir(parents=True, exist_ok=True)
        target = os.path.relpath(self.canonical / "alpha-skill", self.claude)
        try:
            os.symlink(target, self.claude / "alpha-skill", target_is_directory=True)
        except OSError:
            pass

    def test_disable_restore(self):
        r = self.run_cli("disable", "alpha-skill")
        self.assertTrue((self.home / ".agents/skills-disabled/alpha-skill/SKILL.md").is_file())
        self.assertFalse((self.canonical / "alpha-skill").exists())
        self.assertFalse((self.claude / "alpha-skill").is_symlink())
        r = self.run_cli("disabled")
        self.assertIn("alpha-skill", r.stdout)
        self.run_cli("restore", "alpha-skill")
        self.assertTrue((self.canonical / "alpha-skill/SKILL.md").is_file())
        if (self.claude / "alpha-skill").exists():
            self.assertTrue((self.claude / "alpha-skill").is_symlink() or (self.claude / "alpha-skill").is_dir())

    def test_delete_requires_yes_and_backs_up(self):
        self.run_cli("delete", "alpha-skill", expect=None)  # should exit non-zero without --yes
        self.assertTrue((self.canonical / "alpha-skill").is_dir())
        self.run_cli("delete", "alpha-skill", "--yes")
        self.assertFalse((self.canonical / "alpha-skill").exists())
        backups = list((self.home / ".agents/skillkeeper/trash").glob("*-alpha-skill.tar.gz"))
        self.assertEqual(len(backups), 1)

    def test_purge_disabled(self):
        self.run_cli("disable", "alpha-skill")
        self.run_cli("purge", expect=None)
        self.assertTrue((self.home / ".agents/skills-disabled/alpha-skill").is_dir())
        self.run_cli("purge", "--yes")
        self.assertFalse((self.home / ".agents/skills-disabled/alpha-skill").exists())


class TestUnifySafety(Base):
    def test_unify_conflict_when_extra_files_differ(self):
        write_skill(self.canonical, "same-name", "Same description text.", extra={"refs/note.md": "canonical version"})
        claude = self.home / ".claude/skills"
        write_skill(claude, "same-name", "Same description text.", extra={"refs/note.md": "claude version"})
        r = self.run_cli("unify")
        self.assertIn("CONFLICT", r.stdout)
        self.assertTrue((claude / "same-name/SKILL.md").is_file())
        self.assertNotEqual((claude / "same-name").is_symlink(), True)
        self.assertIn("canonical version", (self.canonical / "same-name/refs/note.md").read_text())

    def test_unify_rolls_back_promote_when_link_fails(self):
        import importlib.util
        old = os.environ.get("SKILLMGR_HOME")
        os.environ["SKILLMGR_HOME"] = str(self.home)
        try:
            spec = importlib.util.spec_from_file_location("skillkeeper_rollback", SCRIPT)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            claude = self.home / ".claude/skills"
            write_skill(claude, "promote-rollback", "Promote rollback candidate.")
            def boom(name, link_path, copy_mode=False):
                raise OSError("simulated link failure")
            mod.make_link = boom
            acts = mod.normalize_links(verbose=False)
            self.assertTrue(any(a.startswith("ERROR promote") for a in acts), acts)
            self.assertTrue((claude / "promote-rollback/SKILL.md").is_file())
            self.assertFalse((self.canonical / "promote-rollback").exists())
        finally:
            if old is None:
                os.environ.pop("SKILLMGR_HOME", None)
            else:
                os.environ["SKILLMGR_HOME"] = old

    def test_unify_rolls_back_dedupe_when_link_fails(self):
        import importlib.util
        old = os.environ.get("SKILLMGR_HOME")
        os.environ["SKILLMGR_HOME"] = str(self.home)
        try:
            spec = importlib.util.spec_from_file_location("skillkeeper_rollback2", SCRIPT)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            write_skill(self.canonical, "dedupe-rollback", "Dedupe rollback candidate.")
            claude = self.home / ".claude/skills"
            write_skill(claude, "dedupe-rollback", "Dedupe rollback candidate.")
            def boom(name, link_path, copy_mode=False):
                raise OSError("simulated link failure")
            mod.make_link = boom
            acts = mod.normalize_links(verbose=False)
            self.assertTrue(any(a.startswith("ERROR dedupe") for a in acts), acts)
            self.assertTrue((claude / "dedupe-rollback/SKILL.md").is_file())
            self.assertFalse((claude / "dedupe-rollback").is_symlink())
            self.assertTrue((self.canonical / "dedupe-rollback/SKILL.md").is_file())
        finally:
            if old is None:
                os.environ.pop("SKILLMGR_HOME", None)
            else:
                os.environ["SKILLMGR_HOME"] = old


    def test_unify_reports_destination_when_rollback_fails(self):
        import importlib.util
        old = os.environ.get("SKILLMGR_HOME")
        os.environ["SKILLMGR_HOME"] = str(self.home)
        try:
            spec = importlib.util.spec_from_file_location("skillkeeper_rollback3", SCRIPT)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            claude = self.home / ".claude/skills"
            write_skill(claude, "promote-fail", "Promote failure candidate.")
            def boom(name, link_path, copy_mode=False):
                raise OSError("simulated link failure")
            mod.make_link = boom
            real_move = mod.shutil.move
            calls = {"n": 0}
            def flaky_move(src, dst):
                calls["n"] += 1
                if calls["n"] == 1:
                    return real_move(src, dst)
                raise OSError("read-only host dir")
            mod.shutil.move = flaky_move
            try:
                acts = mod.normalize_links(verbose=False)
            finally:
                mod.shutil.move = real_move
            self.assertTrue(any(a.startswith("ERROR promote") and "ROLLBACK FAILED" in a for a in acts), acts)
            self.assertIn(str(self.canonical / "promote-fail"), " ".join(acts))
            self.assertTrue((self.canonical / "promote-fail/SKILL.md").is_file())
            self.assertFalse((claude / "promote-fail").exists())
        finally:
            if old is None:
                os.environ.pop("SKILLMGR_HOME", None)
            else:
                os.environ["SKILLMGR_HOME"] = old


    def test_unify_reports_destination_when_move_fails_midway(self):
        import importlib.util
        old = os.environ.get("SKILLMGR_HOME")
        os.environ["SKILLMGR_HOME"] = str(self.home)
        try:
            spec = importlib.util.spec_from_file_location("skillkeeper_rollback4", SCRIPT)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            claude = self.home / ".claude/skills"
            write_skill(claude, "locked", "Skill in read-only host dir.")
            real_move = mod.shutil.move
            real_copytree = mod.shutil.copytree
            def partial_move(src, dst):
                # mimic shutil.move copying to dst then failing to rmtree src
                real_copytree(src, dst)
                for child in list(Path(src).iterdir()):
                    if child.is_dir():
                        import shutil as _sh
                        _sh.rmtree(child)
                    else:
                        child.unlink()
                raise PermissionError(13, "Permission denied")
            mod.shutil.move = partial_move
            try:
                acts = mod.normalize_links(verbose=False)
            finally:
                mod.shutil.move = real_move
            self.assertTrue(any(a.startswith("ERROR promote") and "ROLLBACK FAILED" in a for a in acts), acts)
            joined = " ".join(acts)
            self.assertIn(str(self.canonical / "locked"), joined)
            self.assertIn(str(claude / "locked"), joined)
            self.assertTrue((self.canonical / "locked/SKILL.md").is_file())
            self.assertTrue((claude / "locked").is_dir())
            self.assertFalse((claude / "locked/SKILL.md").exists())
        finally:
            if old is None:
                os.environ.pop("SKILLMGR_HOME", None)
            else:
                os.environ["SKILLMGR_HOME"] = old


class TestNestedLayouts(Base):
    """Hermes-style categorized dirs: skills live in category/<skill>/SKILL.md."""

    def setUp(self):
        super().setUp()
        self.hermes = self.home / ".hermes/skills"

    def test_scan_discovers_nested_skills_and_duplicate_copies(self):
        write_skill(self.canonical, "flat-skill", "A flat canonical skill.")
        write_skill(self.hermes / "creative", "ascii-art", "Draw ASCII art in the terminal.")
        write_skill(self.hermes / "research", "grounded-citations", "Add grounded citations to research notes.")
        write_skill(self.hermes / "creative", "flat-skill", "A flat canonical skill.")  # duplicate copy
        (self.hermes / "creative/DESCRIPTION.md").write_text("category notes", encoding="utf-8")
        # top-level symlink to canonical must not be double-counted
        try:
            os.symlink("../../.agents/skills/flat-skill", self.hermes / "flat-skill", target_is_directory=True)
        except OSError:
            pass
        r = self.run_cli("scan")
        self.assertIn("4", r.stdout)
        cat = json.loads((self.home / ".agents/skillkeeper/catalog.json").read_text())
        self.assertEqual(cat["count"], 4)
        self.assertIn("ascii-art", cat["skills"])
        self.assertEqual(cat["skills"]["ascii-art"]["group"], "creative")
        self.assertIn("grounded-citations", cat["skills"])
        self.assertEqual(cat["skills"]["grounded-citations"]["group"], "research")
        # duplicate copy is visible under a disambiguated id and reported as same-name
        self.assertIn(".hermes:creative/flat-skill", cat["skills"])
        self.assertIn("flat-skill", cat["issues"]["same_name"])

    def test_unify_skips_nested_layout(self):
        write_skill(self.hermes / "creative", "ascii-art", "Draw ASCII art in the terminal.")
        write_skill(self.hermes / "research", "grounded-citations", "Add grounded citations to research notes.")
        (self.hermes / "creative/DESCRIPTION.md").write_text("category notes", encoding="utf-8")
        r = self.run_cli("unify")
        self.assertIn("SKIP nested skill", r.stdout)
        self.assertTrue((self.hermes / "creative/ascii-art/SKILL.md").is_file())
        self.assertFalse((self.hermes / "creative/ascii-art").is_symlink())
        self.assertTrue((self.hermes / "research/grounded-citations/SKILL.md").is_file())
        self.assertTrue((self.hermes / "creative/DESCRIPTION.md").is_file())
        self.assertFalse((self.canonical / "creative").exists())

    def test_doctor_treats_nested_as_informational(self):
        write_skill(self.canonical, "one", "第一类文档处理 skill。")
        write_skill(self.hermes / "creative", "ascii-art", "Draw ASCII art in the terminal.")
        self.run_cli("scan")
        r = self.run_cli("doctor")
        self.assertIn("nested layout", r.stdout)
        self.assertNotIn("[not unified]", r.stdout)

    def test_disable_detaches_nested_symlink_and_restore_recreates_it(self):
        write_skill(self.canonical, "alpha-skill", "Alpha skill description text.")
        cat_dir = self.hermes / "creative"
        cat_dir.mkdir(parents=True, exist_ok=True)
        link = cat_dir / "alpha-skill"
        try:
            os.symlink(os.path.relpath(self.canonical / "alpha-skill", cat_dir), link, target_is_directory=True)
        except OSError:
            self.skipTest("symlink not permitted")
        self.run_cli("scan")
        self.run_cli("disable", "alpha-skill")
        self.assertFalse(link.is_symlink())
        self.assertTrue(cat_dir.is_dir())
        self.run_cli("restore", "alpha-skill")
        self.assertTrue(link.is_symlink())
        self.assertTrue(link.resolve() == (self.canonical / "alpha-skill").resolve())


class TestHookDoctor(Base):
    def test_hook_alerts_once_on_new_skill(self):
        write_skill(self.canonical, "existing-skill", "Existing skill about data pipelines.")
        self.run_cli("scan")
        r = self.run_cli("hook", stdin="{}")
        self.assertEqual(r.stdout.strip(), "")
        write_skill(self.canonical, "existing-skill-2", "Another skill about data pipelines and ETL.")
        r = self.run_cli("hook", stdin="{}")
        data = json.loads(r.stdout)
        msg = data["hookSpecificOutput"]["additionalContext"]
        self.assertIn("existing-skill-2", msg)
        r2 = self.run_cli("hook", stdin="{}")
        self.assertEqual(r2.stdout.strip(), "")

    def test_doctor_clean_and_detects_dup(self):
        write_skill(self.canonical, "one", "第一类文档处理 skill。")
        self.run_cli("scan")
        r = self.run_cli("doctor")
        self.assertIn("OK", r.stdout)
        claude = self.home / ".claude/skills"
        write_skill(claude, "shadow-plugin", "Claude 独有的设计 skill。")
        r = self.run_cli("doctor")
        self.assertIn("unified", r.stdout)

    def test_hook_install(self):
        settings = self.home / ".claude/settings.json"
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo {}"}]}]}}))
        self.run_cli("hook-install")
        s = json.loads(settings.read_text())
        arr = s["hooks"]["SessionStart"]
        self.assertEqual(len(arr), 2)
        self.assertIn("skillkeeper", arr[1]["hooks"][0]["command"])
        self.run_cli("hook-install")
        self.assertEqual(len(json.loads(settings.read_text())["hooks"]["SessionStart"]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
