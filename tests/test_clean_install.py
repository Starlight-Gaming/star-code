"""The clean install: one yes, then a backup, then removal, then a fresh install, and a restore that undoes it."""

import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install  # noqa: E402
from shared import cleanup  # noqa: E402


def skill(folder: Path, name: str, extra: str = "") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: test\n{extra}---\n\nBody.\n", encoding="utf-8")


def hook_settings(*commands, **extra):
    """A settings or hooks.json file whose hooks run these commands, one handler each, on PreToolUse."""
    return json.dumps({**extra, "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
        {"type": "command", "command": command} for command in commands]}]}}, indent=2)


def hook_commands(path: Path) -> list:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [handler["command"] for groups in data.get("hooks", {}).values() for group in groups
            for handler in group.get("hooks", [])]


class Fixture(unittest.TestCase):
    adapter = "manual"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.home = base / "home"
        self.project = base / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.saved_home = os.environ.get("STAR_CODE_HOME")
        os.environ["STAR_CODE_HOME"] = str(self.home)
        self.files = importlib.import_module(f"adapters.{self.adapter}").render(ROOT)

    def tearDown(self):
        if self.saved_home is None:
            os.environ.pop("STAR_CODE_HOME", None)
        else:
            os.environ["STAR_CODE_HOME"] = self.saved_home
        self.temp.cleanup()

    def preview(self):
        return install.clean_apply(self.project, self.adapter, self.files, "preview", merge_instructions=True)

    def install(self, approve=None):
        return install.clean_apply(self.project, self.adapter, self.files, "install", merge_instructions=True,
                                   approve=approve)

    def snapshot(self, *roots):
        found = {}
        for root in roots:
            for path in sorted(root.rglob("*")):
                if path.is_file() and ".star-code" not in path.relative_to(root).parts:
                    found[str(path)] = path.read_bytes()
        return found

    def install_with_yes(self):
        first = self.preview()
        self.assertIn("needs_your_yes", first)
        self.assertEqual(first["ask"], install.ASK)
        waiting = self.install()
        self.assertEqual(waiting["summary"], "waiting for your yes")
        with self.assertRaises(install.InstallError):
            self.install("0000000000000000")
        done = self.install(first["approval"])
        self.assertEqual(done["summary"], "installed")
        self.assertEqual(install.clean_apply(self.project, self.adapter, self.files, "check", merge_instructions=True)["summary"], "already installed")
        self.assertNotIn("needs_your_yes", install.clean_apply(self.project, self.adapter, self.files, "check", merge_instructions=True))
        return first, done

    def restore(self, done):
        name = done["backup"].rsplit("/", 1)[1]
        return cleanup.restore(self.project, name)


class SharedRules(unittest.TestCase):
    def test_families_and_star_tools_names(self):
        for name, expected in (("karpathy-guidelines", "Karpathy"), ("superpowers", "Superpowers"),
                               ("ponytail-mode", "Ponytail"), ("caveman", "Caveman"), ("star-tools", "Star Tools"),
                               ("my-own-skill", None)):
            with self.subTest(name=name):
                self.assertEqual(cleanup.family(name), expected)
        for name in cleanup.STAR_TOOLS:
            self.assertTrue(cleanup.heading_family(name.replace("-", " ").title()))

    def test_strip_sections_takes_only_whole_matching_sections(self):
        text = ("# My rules\nkeep me\n\n## Superpowers workflow\nuse it\n### Details\nmore\n\n## Testing\nkeep\n\n"
                "```md\n# Star Code inside a fence stays\n```\n\n<!-- star-code:start -->\nold\n<!-- star-code:end -->\n"
                "## Project Bounds\nold rules\n\n## Last\nkeep\n")
        result, removed = cleanup.strip_sections(text)
        self.assertEqual(removed, ["## Superpowers workflow", "Star Code section (between the star-code markers)",
                                   "## Project Bounds"])
        for kept in ("keep me", "## Testing", "# Star Code inside a fence stays", "## Last"):
            self.assertIn(kept, result)
        for gone in ("use it", "more", "old rules", "star-code:start"):
            self.assertNotIn(gone, result)

    def test_a_project_with_nothing_to_remove_installs_without_asking(self):
        with tempfile.TemporaryDirectory() as home, tempfile.TemporaryDirectory() as project:
            saved = os.environ.get("STAR_CODE_HOME")
            os.environ["STAR_CODE_HOME"] = home
            try:
                files = importlib.import_module("adapters.manual").render(ROOT)
                first = install.clean_apply(Path(project), "manual", files, "preview")
                self.assertEqual(first["summary"], "ready to install")
                self.assertNotIn("needs_your_yes", first)
                self.assertEqual(install.clean_apply(Path(project), "manual", files, "install")["summary"], "installed")
            finally:
                os.environ["STAR_CODE_HOME"] = saved


@platforms.only("claude")
class ClaudeCleanInstall(Fixture):
    adapter = "claude"

    def test_overlaps_old_sections_and_plugins_are_backed_up_removed_and_restored(self):
        skill(self.home / ".claude/skills/caveman", "caveman")
        skill(self.home / ".claude/skills/code-tester", "code-tester", "metadata:\n  version: \"0.1.0-codex\"\n")
        skill(self.home / ".claude/skills/brainstorming", "brainstorming", "author: superpowers\n")
        skill(self.home / ".claude/skills/mine", "mine")
        skill(self.project / ".claude/skills/karpathy-guidelines", "karpathy-guidelines")
        (self.home / ".claude/settings.json").write_text(json.dumps(
            {"enabledPlugins": {"superpowers@superpowers-marketplace": True, "other@x": True}}), encoding="utf-8")
        (self.home / ".claude/CLAUDE.md").write_text("# Me\nkeep\n\n## Clean Claude\nold\n", encoding="utf-8")
        (self.project / "CLAUDE.md").write_text("# Project\nkeep\n\n## Caveman mode\ngrunt\n", encoding="utf-8")
        before = self.snapshot(self.home, self.project)
        first, done = self.install_with_yes()
        shown = "\n".join(first["needs_your_yes"])
        for word in ("~/.claude/skills/caveman", "~/.claude/skills/code-tester (Star Tools)",
                     "~/.claude/skills/brainstorming (Superpowers)", ".claude/skills/karpathy-guidelines",
                     "superpowers@superpowers-marketplace", "~/.claude/CLAUDE.md: ## Clean Claude",
                     "CLAUDE.md: ## Caveman mode"):
            self.assertIn(word, shown)
        self.assertNotIn("skills/mine", shown)
        self.assertTrue((self.home / ".claude/skills/mine").is_dir())
        self.assertFalse((self.home / ".claude/skills/caveman").exists())
        settings = json.loads((self.home / ".claude/settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["enabledPlugins"], {"other@x": True})
        project_md = (self.project / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertNotIn("grunt", project_md)
        self.assertIn("<!-- star-code:start -->", project_md)
        self.assertIn("keep", project_md)
        result = self.restore(done)
        self.assertEqual(result["summary"], "restored")
        self.assertEqual(self.snapshot(self.home, self.project), before)

    def test_an_earlier_star_code_is_replaced_and_can_be_brought_back(self):
        self.assertEqual(self.install()["summary"], "installed")
        changed = self.project / ".claude/skills/clean-code/SKILL.md"
        changed.write_text(changed.read_text(encoding="utf-8") + "\nmy edit\n", encoding="utf-8")
        before = self.snapshot(self.project)
        first = self.preview()
        self.assertEqual(first["summary"], "ready to replace")
        self.assertIn("Star Code 0.4 for this platform", first["needs_your_yes"][0])
        done = self.install(first["approval"])
        self.assertEqual(done["replaced"], "0.4")
        self.assertNotIn("my edit", changed.read_text(encoding="utf-8"))
        self.restore(done)
        self.assertEqual(self.snapshot(self.project), before)

    def test_old_hooks_are_listed_backed_up_removed_and_restored(self):
        old_star = 'python3 -B "$CLAUDE_PROJECT_DIR/.claude/shared/hooks.py" --host claude --event pre-tool'
        mine = "python3 ~/bin/my-own-check.py"
        (self.home / ".claude").mkdir(parents=True)
        (self.home / ".claude/settings.json").write_text(hook_settings(
            old_star, "node ~/.claude/plugins/superpowers/hooks/session.js", mine, model="opus"), encoding="utf-8")
        (self.project / ".claude").mkdir()
        (self.project / ".claude/settings.local.json").write_text(hook_settings(
            "bash .claude/hooks/caveman-mode.sh"), encoding="utf-8")
        (self.project / ".claude/settings.json").write_text(hook_settings(
            old_star.replace("pre-tool", "stop"), permissions={"allow": ["Bash(ls)"]}), encoding="utf-8")
        hooks = self.home / ".claude/hooks"
        hooks.mkdir()
        (hooks / "caveman-mode.sh").write_text("#!/bin/sh\necho grunt\n", encoding="utf-8")
        (hooks / "guard.sh").write_text("#!/bin/sh\nexec python3 shared/hooks.py --host claude\n", encoding="utf-8")
        (hooks / "mine.sh").write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
        before = self.snapshot(self.home, self.project)
        first, done = self.install_with_yes()
        shown = "\n".join(first["needs_your_yes"])
        for word in ("Star Code (earlier version) hook on PreToolUse in ~/.claude/settings.json",
                     "Superpowers hook on PreToolUse in ~/.claude/settings.json",
                     "Caveman hook on PreToolUse in .claude/settings.local.json",
                     "Star Code (earlier version) hook on PreToolUse in .claude/settings.json",
                     "~/.claude/hooks/caveman-mode.sh", "~/.claude/hooks/guard.sh"):
            self.assertIn(word, shown)
        self.assertNotIn("my-own-check", shown)
        self.assertNotIn("mine.sh", shown)
        self.assertEqual(hook_commands(self.home / ".claude/settings.json"), [mine])
        self.assertEqual(json.loads((self.home / ".claude/settings.json").read_text(encoding="utf-8"))["model"], "opus")
        self.assertFalse((hooks / "caveman-mode.sh").exists())
        self.assertTrue((hooks / "mine.sh").is_file())
        self.assertEqual(hook_commands(self.project / ".claude/settings.local.json"), [])
        project = json.loads((self.project / ".claude/settings.json").read_text(encoding="utf-8"))
        self.assertEqual(project["permissions"], {"allow": ["Bash(ls)"]})
        installed = hook_commands(self.project / ".claude/settings.json")
        self.assertNotIn(old_star.replace("pre-tool", "stop"), installed)
        self.assertEqual(len(installed), len(set(installed)))
        self.assertTrue(all("--host claude" in command for command in installed))
        self.restore(done)
        self.assertEqual(self.snapshot(self.home, self.project), before)

    def test_a_no_changes_nothing(self):
        skill(self.home / ".claude/skills/caveman", "caveman")
        before = self.snapshot(self.home, self.project)
        self.assertEqual(self.install()["summary"], "waiting for your yes")
        self.assertEqual(self.snapshot(self.home, self.project), before)


@platforms.only("chatgpt")
class CodexCleanInstall(Fixture):
    adapter = "chatgpt"

    def test_codex_skills_and_agents_md(self):
        skill(self.home / ".codex/skills/superpowers", "superpowers")
        skill(self.home / ".agents/skills/project-bounds", "project-bounds")
        (self.home / ".codex/AGENTS.md").write_text("# Me\nkeep\n\n## Karpathy guidelines\nold\n", encoding="utf-8")
        (self.project / "AGENTS.md").write_text("# Team\nkeep\n\n## All American Beta\nold\n", encoding="utf-8")
        skill(self.home / ".claude/skills/caveman", "caveman")  # Claude Code's: a Codex install leaves it alone.
        before = self.snapshot(self.home, self.project)
        first, done = self.install_with_yes()
        shown = "\n".join(first["needs_your_yes"])
        self.assertIn("~/.codex/skills/superpowers", shown)
        self.assertIn("~/.agents/skills/project-bounds (Star Tools)", shown)
        self.assertIn("~/.codex/AGENTS.md: ## Karpathy guidelines", shown)
        self.assertIn("AGENTS.md: ## All American Beta", shown)
        self.assertNotIn(".claude", shown)
        self.assertTrue((self.home / ".claude/skills/caveman").is_dir())
        self.restore(done)
        self.assertEqual(self.snapshot(self.home, self.project), before)

    def test_old_codex_hooks_are_removed_and_restored(self):
        (self.home / ".codex").mkdir(parents=True)
        mine = "python3 ~/bin/mine.py"
        (self.home / ".codex/hooks.json").write_text(hook_settings(
            'python3 -B "$PLUGIN_ROOT/shared/hooks.py" --host codex --event pre-tool', mine), encoding="utf-8")
        (self.project / ".codex").mkdir()
        (self.project / ".codex/hooks.json").write_text(hook_settings("ponytail check"), encoding="utf-8")
        before = self.snapshot(self.home, self.project)
        first, done = self.install_with_yes()
        shown = "\n".join(first["needs_your_yes"])
        self.assertIn("Star Code (earlier version) hook on PreToolUse in ~/.codex/hooks.json", shown)
        self.assertIn("Ponytail hook on PreToolUse in .codex/hooks.json", shown)
        self.assertEqual(hook_commands(self.home / ".codex/hooks.json"), [mine])
        self.assertEqual(hook_commands(self.project / ".codex/hooks.json"), [])
        self.restore(done)
        self.assertEqual(self.snapshot(self.home, self.project), before)


@platforms.only("opencode")
class OpenCodeCleanInstall(Fixture):
    adapter = "opencode"

    def test_opencode_plugins_and_config(self):
        config = self.home / ".config/opencode"
        skill(config / "skills/ponytail", "ponytail")
        config.mkdir(parents=True, exist_ok=True)
        (config / "opencode.json").write_text(json.dumps({"plugin": ["opencode-caveman", "mine"]}), encoding="utf-8")
        (self.project / ".opencode/command").mkdir(parents=True)
        (self.project / ".opencode/command/karpathy.md").write_text("Karpathy rules\n", encoding="utf-8")
        before = self.snapshot(self.home, self.project)
        first, done = self.install_with_yes()
        shown = "\n".join(first["needs_your_yes"])
        self.assertIn("~/.config/opencode/skills/ponytail", shown)
        self.assertIn("opencode-caveman in ~/.config/opencode/opencode.json", shown)
        self.assertIn(".opencode/command/karpathy.md", shown)
        self.assertEqual(json.loads((config / "opencode.json").read_text(encoding="utf-8"))["plugin"], ["mine"])
        self.restore(done)
        self.assertEqual(self.snapshot(self.home, self.project), before)


@platforms.only("antigravity")
class AntigravityCleanInstall(Fixture):
    adapter = "antigravity"

    def test_antigravity_skills_and_gemini_md(self):
        skill(self.home / ".gemini/antigravity/skills/claude-compression", "claude-compression")
        skill(self.project / ".agent/skills/superpowers-brainstorm", "superpowers-brainstorm")
        (self.home / ".gemini/GEMINI.md").write_text("# Me\nkeep\n\n## Star Code\nold\n", encoding="utf-8")
        before = self.snapshot(self.home, self.project)
        first, done = self.install_with_yes()
        shown = "\n".join(first["needs_your_yes"])
        self.assertIn("~/.gemini/antigravity/skills/claude-compression (Star Tools)", shown)
        self.assertIn(".agent/skills/superpowers-brainstorm", shown)
        self.assertIn("~/.gemini/GEMINI.md: ## Star Code", shown)
        self.restore(done)
        self.assertEqual(self.snapshot(self.home, self.project), before)

    def test_old_gemini_hooks_are_removed_and_restored(self):
        (self.home / ".gemini").mkdir(parents=True)
        mine = "python3 ~/bin/mine.py"
        (self.home / ".gemini/settings.json").write_text(hook_settings(
            "python3 -B shared/hooks.py --host antigravity --event pre-tool", "karpathy-guard", mine,
            theme="dark"), encoding="utf-8")
        before = self.snapshot(self.home, self.project)
        first, done = self.install_with_yes()
        shown = "\n".join(first["needs_your_yes"])
        self.assertIn("Star Code (earlier version) hook on PreToolUse in ~/.gemini/settings.json", shown)
        self.assertIn("Karpathy hook on PreToolUse in ~/.gemini/settings.json", shown)
        settings = json.loads((self.home / ".gemini/settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["theme"], "dark")
        self.assertEqual(hook_commands(self.home / ".gemini/settings.json"), [mine])
        self.restore(done)
        self.assertEqual(self.snapshot(self.home, self.project), before)


load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
