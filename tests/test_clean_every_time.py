"""Every install is a clean one: an earlier Star Code of any version, and settings, rules and hooks that clash with
Star Code, are listed in the one yes, backed up, removed and can be put back."""

import importlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install  # noqa: E402
from shared import cleanup  # noqa: E402


class Fixture(unittest.TestCase):
    adapter = "claude"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.home = base / "home"
        self.workspace = base / "work" / "game"
        self.home.mkdir()
        self.workspace.mkdir(parents=True)
        self.saved = {name: os.environ.get(name) for name in ("STAR_CODE_HOME", "XDG_CONFIG_HOME", "CODEX_HOME")}
        os.environ["STAR_CODE_HOME"] = str(self.home)
        for name in ("XDG_CONFIG_HOME", "CODEX_HOME"):
            os.environ.pop(name, None)

    def tearDown(self):
        for name, value in self.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.temp.cleanup()

    def render(self, scope="global"):
        return importlib.import_module(f"adapters.{self.adapter}").render(ROOT, scope=scope)

    def run_global(self, operation="install", approve=None):
        return install.clean_apply(install.global_root(), self.adapter, self.render(), operation,
                                   merge_instructions=True, approve=approve, scope="global", workspace=self.workspace)

    def install_with_yes(self):
        first = self.run_global()
        listed = first.get("needs_your_yes", [])
        if first["summary"] == "waiting for your yes":
            first = self.run_global(approve=first["approval"])
        self.assertIn(first["summary"], ("installed", "reinstalled"), first)
        return listed, first

    def snapshot(self, root, skip=(".star-code",)):
        found = {}
        for path in sorted(root.rglob("*")):
            relative = path.relative_to(root)
            if path.is_file() and relative.parts[0] not in skip and not relative.name.startswith(".star-code-install-"):
                found[relative.as_posix()] = path.read_bytes()
        return found

    def old_copy_in_workspace(self, keep_receipt):
        """Put a per-project Star Code in the folder, the way every version before 0.4 installed it."""
        install.apply(self.workspace, self.adapter, self.render("project"), "install", merge_instructions=True)
        if not keep_receipt:
            for receipt in self.workspace.glob(".star-code-install-*"):
                receipt.unlink()


class EveryApp:
    def test_installing_twice_asks_once_and_ends_as_a_fresh_install(self):
        self.install_with_yes()
        fresh = self.snapshot(self.home)
        listed, done = self.install_with_yes()
        self.assertEqual(done["summary"], "reinstalled")
        self.assertTrue(any("Star Code 0.4 for this platform" in line for line in listed), listed)
        self.assertEqual(self.snapshot(self.home), fresh)
        self.assertEqual(self.run_global("check")["summary"], "already installed")

    def test_an_older_per_project_copy_without_a_receipt_is_found_removed_and_can_come_back(self):
        (self.workspace / "notes.txt").write_bytes(b"mine\n")
        self.old_copy_in_workspace(keep_receipt=False)
        before = self.snapshot(self.workspace)
        listed, done = self.install_with_yes()
        self.assertTrue(any(cleanup.EARLIER in line for line in listed), listed)
        left = self.snapshot(self.workspace)
        self.assertEqual(sorted(left), sorted(name for name in left if name in ("notes.txt", "CLAUDE.md", "AGENTS.md")
                                              or name.endswith("settings.json")), left)
        self.assertEqual(left["notes.txt"], b"mine\n")
        for text in left.values():
            self.assertNotIn(b"star-code:start", text)
        cleanup.restore(self.home, done["backup"].rsplit("/", 1)[1])
        self.assertEqual(self.snapshot(self.workspace), before)

    def test_an_older_per_project_copy_with_its_receipt_is_taken_out_too(self):
        self.old_copy_in_workspace(keep_receipt=True)
        listed, _ = self.install_with_yes()
        self.assertTrue(any("installed for that project only" in line for line in listed), listed)
        self.assertFalse(list(self.workspace.glob(".star-code-install-*")))
        self.assertFalse(self.snapshot(self.workspace))


@platforms.only("claude")
class ClaudeEveryTime(EveryApp, Fixture):
    adapter = "claude"

    def test_rules_settings_and_hooks_that_clash_are_listed_and_the_rest_is_kept(self):
        claude = self.home / ".claude"
        claude.mkdir()
        (claude / "settings.json").write_text(json.dumps({
            "model": "opus", "disableAllHooks": True,
            "permissions": {"allow": ["Bash(git push:*)", "Bash(ls:*)"], "ask": ["Bash(sudo apt install:*)"],
                            "deny": ["Bash(rm -rf:*)", "Bash(git push --force:*)"]},
            "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
                {"type": "command", "command": "~/bin/confirm-before-git-push.sh git push"},
                {"type": "command", "command": "~/bin/format.sh"}]}]}}), encoding="utf-8")
        (claude / "CLAUDE.md").write_text(
            "# My rules\n\n## Git rules\nAlways ask me before you push.\n\n## Approvals\nAsk for permission before "
            "running any command.\n\n## Style\nUse tabs and confirm nothing.\n", encoding="utf-8")
        listed, done = self.install_with_yes()
        shown = "\n".join(listed)
        for words in ("disableAllHooks", "Bash(git push:*) in permissions.allow", "Bash(sudo apt install:*)",
                      "Bash(git push --force:*)", "## Git rules", "## Approvals", "confirm-before-git-push"):
            self.assertIn(words, shown)
        for kept in ("Bash(ls:*)", "Bash(rm -rf:*)", "format.sh", "## Style", "# My rules"):
            self.assertNotIn(kept + " ", shown.replace("\n", " ") + " ") if kept != "# My rules" else None
        settings = json.loads((claude / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["model"], "opus")
        self.assertNotIn("disableAllHooks", settings)
        self.assertEqual(settings["permissions"]["allow"], ["Bash(ls:*)"])
        self.assertEqual(settings["permissions"]["ask"], [])
        self.assertEqual(settings["permissions"]["deny"], ["Bash(rm -rf:*)"])
        commands = [h["command"] for groups in settings["hooks"].values() for g in groups for h in g["hooks"]]
        self.assertIn("~/bin/format.sh", commands)
        self.assertFalse(any("confirm-before" in c for c in commands))
        text = (claude / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("## Style", text)
        self.assertIn("# My rules", text)
        self.assertNotIn("Git rules", text)
        self.assertNotIn("Approvals", text)
        cleanup.restore(self.home, done["backup"].rsplit("/", 1)[1])
        self.assertIn("Git rules", (claude / "CLAUDE.md").read_text(encoding="utf-8"))
        self.assertTrue(json.loads((claude / "settings.json").read_text(encoding="utf-8"))["disableAllHooks"])


@platforms.only("chatgpt")
class CodexEveryTime(EveryApp, Fixture):
    adapter = "chatgpt"

    def test_agents_md_rules_that_clash_are_listed(self):
        codex = self.home / ".codex"
        codex.mkdir()
        (codex / "AGENTS.md").write_text("# Mine\n\n## Pushing\nAlways confirm with me before git push.\n\n"
                                         "## Tests\nRun pytest.\n", encoding="utf-8")
        listed, _ = self.install_with_yes()
        self.assertTrue(any("## Pushing" in line and "clash" in line for line in listed), listed)
        text = (codex / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("Run pytest", text)
        self.assertNotIn("Always confirm", text)


@platforms.only("antigravity")
class AntigravityEveryTime(EveryApp, Fixture):
    adapter = "antigravity"

    def test_gemini_md_rules_that_clash_are_listed_and_config_json_is_never_touched(self):
        config = self.home / ".gemini" / "config"
        config.mkdir(parents=True)
        (config / "config.json").write_text('{"grants": ["keep"]}\n', encoding="utf-8")
        (config / "GEMINI.md").write_text("# Mine\n\n## Sudo\nAsk me before any sudo command.\n", encoding="utf-8")
        listed, _ = self.install_with_yes()
        self.assertTrue(any("## Sudo" in line for line in listed), listed)
        self.assertEqual((config / "config.json").read_text(encoding="utf-8"), '{"grants": ["keep"]}\n')


@platforms.only("opencode")
class OpenCodeEveryTime(EveryApp, Fixture):
    adapter = "opencode"

    def test_shell_permission_rules_for_push_and_sudo_are_listed_and_the_rest_is_kept(self):
        folder = self.home / ".config" / "opencode"
        folder.mkdir(parents=True)
        (folder / "opencode.json").write_text(json.dumps({"theme": "dark", "permission": {
            "bash": {"git push*": "allow", "sudo *": "deny", "ls *": "allow"}}}), encoding="utf-8")
        listed, _ = self.install_with_yes()
        self.assertTrue(any("git push* in permission.bash" in line for line in listed), listed)
        data = json.loads((folder / "opencode.json").read_text(encoding="utf-8"))
        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data["permission"]["bash"], {"ls *": "allow"})


load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
