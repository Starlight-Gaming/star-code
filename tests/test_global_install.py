"""The global install: one install in each app's home folders that serves every project.

Covers where each app's files land, that your own settings, hooks, instructions and plugin-list entries
stay through install and uninstall, that a reinstall lists nothing of its own, that the hooks find the open
project and step aside for a project's own install, the Antigravity rules (config.json untouched, overlaps in
~/.gemini/config, a clashing workspace copy), and the Antigravity hook replies (force_ask, overwrite, no edit
time for a blocked write).
"""

import hashlib
import importlib
import json
import os
import subprocess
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
from shared import hooks as starhooks  # noqa: E402
from shared import releases  # noqa: E402

GIT_ENV = {"GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "Star Code",
           "GIT_CONFIG_KEY_1": "user.email", "GIT_CONFIG_VALUE_1": "noreply@local"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class GlobalFixture(unittest.TestCase):
    adapter = "claude"

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name).resolve()
        self.home = base / "home"
        self.project = base / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.saved = {name: os.environ.get(name) for name in ("STAR_CODE_HOME", "XDG_CONFIG_HOME", "CODEX_HOME")}
        os.environ["STAR_CODE_HOME"] = str(self.home)
        os.environ.pop("XDG_CONFIG_HOME", None)
        os.environ.pop("CODEX_HOME", None)
        self.saved_cwd = os.getcwd()
        os.chdir(self.project)

    def tearDown(self):
        os.chdir(self.saved_cwd)
        for name, value in self.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.temp.cleanup()

    def files(self, adapter=None, scope="global"):
        return importlib.import_module(f"adapters.{adapter or self.adapter}").render(ROOT, scope=scope)

    def run_global(self, operation, approve=None, adapter=None):
        adapter = adapter or self.adapter
        return install.clean_apply(install.global_root(), adapter, self.files(adapter), operation,
                                   merge_instructions=True, approve=approve, scope="global")

    def install_global(self, adapter=None):
        first = self.run_global("install", adapter=adapter)
        if first.get("summary") == "waiting for your yes":
            first = self.run_global("install", approve=first["approval"], adapter=adapter)
        self.assertEqual(first["summary"], "installed", first)
        return first

    def snapshot(self):
        """Every file in the home folder; JSON files by their content, since a merge may re-indent them."""
        found = {}
        for path in sorted(self.home.rglob("*")):
            if path.is_file():
                data = path.read_bytes()
                found[path.relative_to(self.home).as_posix()] = json.loads(data) if path.suffix == ".json" else data
        return found


@platforms.only("claude")
class ClaudeGlobal(GlobalFixture):
    adapter = "claude"

    def test_installs_into_home_claude_folder_and_keeps_your_settings(self):
        claude = self.home / ".claude"
        claude.mkdir()
        (claude / "CLAUDE.md").write_text("# My notes\nkeep me\n", encoding="utf-8")
        (claude / "settings.json").write_text(json.dumps({"model": "opus", "hooks": {"Stop": [
            {"hooks": [{"type": "command", "command": "echo mine"}]}]}}), encoding="utf-8")
        before = self.snapshot()
        self.install_global()
        self.assertTrue((claude / "skills" / "code-privacy" / "SKILL.md").is_file())
        self.assertTrue((claude / "shared" / "hooks.py").is_file())
        self.assertTrue((self.home / ".star-code-install-claude.json").is_file())
        self.assertFalse(any(self.project.iterdir()), "a global install writes nothing into the open folder")
        settings = json.loads((claude / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(settings["model"], "opus")
        commands = [h["command"] for groups in settings["hooks"].values() for g in groups for h in g["hooks"]]
        self.assertIn("echo mine", commands)
        ours = [c for c in commands if "hooks.py" in c]
        self.assertTrue(ours)
        variable = "$env:USERPROFILE" if os.name == "nt" else "$HOME"
        self.assertTrue(all(variable in c and ".claude/shared/hooks.py" in c for c in ours), ours)
        text = (claude / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("keep me", text)
        self.assertIn("<!-- star-code:start -->", text)
        self.assertIn("~/.claude/", text)
        self.assertEqual(self.run_global("check")["summary"], "already installed")
        self.assertNotIn("needs_your_yes", self.run_global("check"))
        install.apply(install.global_root(), "claude", self.files(), "uninstall", merge_instructions=True,
                      scope="global")
        after = {name: data for name, data in self.snapshot().items() if not name.startswith(".star-code/")}
        self.assertEqual(after, before)

    def test_project_install_beside_global_lists_nothing_of_the_global_one(self):
        self.install_global()
        files = importlib.import_module("adapters.claude").render(ROOT)
        out = install.clean_apply(self.project, "claude", files, "install", merge_instructions=True)
        self.assertEqual(out["summary"], "installed", out.get("needs_your_yes"))

    def test_global_hooks_find_the_project_and_step_aside_for_its_own_install(self):
        self.install_global()
        script = self.home / ".claude" / "shared" / "hooks.py"
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.project), HOME=str(self.home), **GIT_ENV)
        env.pop("CLAUDECODE", None)
        payload = json.dumps({"session_id": "s", "cwd": str(self.project), "prompt": "hi"})
        ran = subprocess.run([sys.executable, "-B", str(script), "--host", "claude", "--event", "prompt"],
                             input=payload, capture_output=True, text=True, env=env, cwd=self.project, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("Code Privacy", ran.stdout)
        write = json.dumps({"session_id": "s", "cwd": str(self.project), "tool_name": "Write",
                            "tool_input": {"file_path": str(self.project / "a.py"), "content": "x = 1\n"}})
        subprocess.run([sys.executable, "-B", str(script), "--host", "claude", "--event", "pre-tool"],
                       input=write, capture_output=True, text=True, env=env, cwd=self.project, timeout=60)
        self.assertTrue((self.project / ".star-code" / "hooks-state.json").is_file(),
                        "the global hook keeps the open project's state in that project")
        files = importlib.import_module("adapters.claude").render(ROOT)
        install.clean_apply(self.project, "claude", files, "install", merge_instructions=True)
        ran = subprocess.run([sys.executable, "-B", str(script), "--host", "claude", "--event", "prompt"],
                             input=payload, capture_output=True, text=True, env=env, cwd=self.project, timeout=60)
        self.assertEqual((ran.returncode, ran.stdout.strip()), (0, ""))

    def test_updates_find_the_global_install(self):
        self.install_global()
        self.assertEqual(releases.install_root(self.project, "claude"), (self.home.absolute(), "claude"))
        (self.project / ".star-code-install-claude.json").write_text("{}", encoding="utf-8")
        self.assertEqual(releases.install_root(self.project, "claude")[0], self.project.absolute())

    def test_command_line_installs_globally_without_a_project(self):
        env = dict(os.environ, STAR_CODE_HOME=str(self.home))
        ran = subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "preview", "claude"],
                             capture_output=True, text=True, env=env, cwd=self.project, timeout=120)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(json.loads(ran.stdout)["scope"], "global")
        ran = subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "preview", "claude", str(self.home)],
                             capture_output=True, text=True, env=env, cwd=self.project, timeout=120)
        self.assertNotEqual(ran.returncode, 0, "a per-project install into the home folder is refused")


@platforms.only("chatgpt")
class CodexGlobal(GlobalFixture):
    adapter = "chatgpt"

    def test_personal_plugin_list_keeps_your_entries(self):
        catalog = self.home / ".agents" / "plugins" / "marketplace.json"
        catalog.parent.mkdir(parents=True)
        mine = {"name": "my-stuff", "interface": {"displayName": "Mine"},
                "plugins": [{"name": "other", "source": {"source": "local", "path": "./x"}}]}
        catalog.write_text(json.dumps(mine), encoding="utf-8")
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "AGENTS.md").write_text("codex notes\n", encoding="utf-8")
        before = self.snapshot()
        self.install_global()
        data = json.loads(catalog.read_text(encoding="utf-8"))
        self.assertEqual(data["name"], "my-stuff")
        self.assertEqual([p["name"] for p in data["plugins"]], ["other", "star-code"])
        self.assertEqual(data["plugins"][1]["source"]["path"], "./.codex/plugins/star-code")
        self.assertTrue((self.home / ".codex" / "plugins" / "star-code" / "hooks" / "hooks.json").is_file())
        self.assertIn("codex notes", (self.home / ".codex" / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(self.run_global("check")["summary"], "already installed")
        install.apply(install.global_root(), "chatgpt", self.files(), "uninstall", merge_instructions=True,
                      scope="global")
        after = {name: data for name, data in self.snapshot().items() if not name.startswith(".star-code/")}
        self.assertEqual(after, before)


@platforms.only("opencode")
class OpenCodeGlobal(GlobalFixture):
    adapter = "opencode"

    def test_installs_into_config_opencode(self):
        self.install_global()
        root = self.home / ".config" / "opencode"
        self.assertTrue((root / "plugins" / "star-code.ts").is_file())
        self.assertTrue((root / "skills" / "code-privacy" / "SKILL.md").is_file())
        self.assertIn("~/.config/opencode/", (root / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(self.run_global("check")["summary"], "already installed")


@platforms.only("antigravity")
class AntigravityGlobal(GlobalFixture):
    adapter = "antigravity"

    def test_global_plugin_paths_and_config_json_untouched(self):
        config = self.home / ".gemini" / "config"
        config.mkdir(parents=True)
        settings = config / "config.json"
        settings.write_text('{"userSettings": {}}', encoding="utf-8")
        if os.name != "nt":
            settings.chmod(0o600)
        mode, before = settings.stat().st_mode, digest(settings)
        self.install_global()
        plugin = config / "plugins" / "star-code"
        self.assertEqual((digest(settings), settings.stat().st_mode), (before, mode))
        rules = (plugin / "rules" / "AGENTS.md").read_text(encoding="utf-8")
        router = (plugin / "skills" / "star-code" / "SKILL.md").read_text(encoding="utf-8")
        for text in (rules, router):
            self.assertIn("~/.gemini/config/plugins/star-code/", text)
            self.assertNotIn(".agents/plugins/star-code", text)
        self.assertIn("starcode.py --project . ", router)
        hooks = (plugin / "hooks.json").read_text(encoding="utf-8")
        self.assertIn("shared/hooks.py --host antigravity", hooks)
        self.assertNotIn("~", hooks)
        self.assertTrue((self.home / ".star-code-install-antigravity.json").is_file())
        self.assertFalse(any(self.project.iterdir()))

    def test_overlaps_in_gemini_config_are_listed_and_others_stay(self):
        config = self.home / ".gemini" / "config"
        for folder in ("plugins/superpowers", "plugins/code-simplifier", "plugins/gdocs", "skills/code-tester"):
            (config / folder).mkdir(parents=True)
        (self.home / ".agents" / "skills" / "clean-code").mkdir(parents=True)
        (config / "GEMINI.md").write_text("# Mine\nkeep\n\n## Superpowers\nold\n", encoding="utf-8")
        (config / "hooks.json").write_text(json.dumps({
            "caveman": {"PreToolUse": [{"type": "command", "command": "caveman-hook"}]},
            "mine": {"Stop": [{"type": "command", "command": "echo hi"}]}}), encoding="utf-8")
        (config / "config.json").write_text("{}", encoding="utf-8")
        listed = "\n".join(self.run_global("preview")["needs_your_yes"])
        for word in ("plugins/superpowers", "plugins/code-simplifier", "config/skills/code-tester",
                     ".agents/skills/clean-code", "caveman-hook", "GEMINI.md: ## Superpowers"):
            self.assertIn(word, listed)
        self.assertNotIn("gdocs", listed)
        self.assertNotIn("config.json", listed)
        self.install_global()
        self.assertTrue((config / "plugins" / "gdocs").is_dir())
        self.assertFalse((config / "plugins" / "superpowers").exists())
        self.assertEqual(json.loads((config / "hooks.json").read_text(encoding="utf-8")),
                         {"mine": {"Stop": [{"type": "command", "command": "echo hi"}]}})
        self.assertEqual((config / "GEMINI.md").read_text(encoding="utf-8").strip(), "# Mine\nkeep")
        self.assertEqual(self.run_global("check")["summary"], "already installed")

    def test_a_workspace_copy_in_the_open_folder_is_offered_for_removal(self):
        files = importlib.import_module("adapters.antigravity").render(ROOT)
        out = install.clean_apply(self.project, "antigravity", files, "install", merge_instructions=True)
        self.assertEqual(out["summary"], "installed")
        listed = "\n".join(self.run_global("preview")["needs_your_yes"])
        self.assertIn("clash with the global one", listed)
        self.install_global()
        self.assertFalse((self.project / ".agents" / "plugins" / "star-code").exists())
        self.assertFalse((self.project / ".star-code-install-antigravity.json").exists())


    def test_the_setup_helper_names_the_folder_it_runs_from(self):
        # The helper runs install.py inside a temporary bundle, so it passes the open folder with --workspace.
        files = importlib.import_module("adapters.antigravity").render(ROOT)
        install.clean_apply(self.project, "antigravity", files, "install", merge_instructions=True)
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir()
        env = dict(os.environ, STAR_CODE_HOME=str(self.home))
        ran = subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "preview", "antigravity", "--global",
                              "--workspace", str(self.project)],
                             capture_output=True, text=True, env=env, cwd=elsewhere, timeout=120)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("clash with the global one", "\n".join(json.loads(ran.stdout)["needs_your_yes"]))
        if not platforms.RELEASE_PACKAGE:  # the setup helper is on the web site, not in the release ZIP
            helper = (ROOT / "docs" / "install-star-code.py").read_text(encoding="utf-8")
            self.assertIn('"--workspace", str(Path.cwd())', helper)

@platforms.only("antigravity")
class AntigravityReplies(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name).resolve()
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.saved = {name: os.environ.get(name) for name in (*GIT_ENV, starhooks.AUTONOMOUS_ENV)}
        os.environ.update(GIT_ENV)
        os.environ.pop(starhooks.AUTONOMOUS_ENV, None)

    def tearDown(self):
        for name, value in self.saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.temp.cleanup()

    def reply(self, decision="ask", updated=None):
        text, code = starhooks.emit("antigravity", "pre-tool", decision=decision, reason="why", updated_input=updated)
        self.assertEqual(code, 0)
        return json.loads(text)

    def test_ask_becomes_force_ask_and_allow_stays_allow(self):
        self.assertEqual(self.reply("ask")["decision"], "force_ask")
        self.assertEqual(self.reply("allow")["decision"], "allow")
        self.assertEqual(self.reply("deny")["decision"], "deny")
        self.assertNotIn("overwrite", self.reply("deny", {"CommandLine": "x"}))

    def test_push_asks_with_force_ask(self):
        payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": "echo hi"}}}
        decision, _, _ = starhooks.check("antigravity", payload, self.project)
        self.assertEqual(decision, "allow")
        with unittest.mock.patch.object(starhooks, "run_gate", return_value=("clear", "")):
            payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin main"}}}
            decision, reason, _ = starhooks.check("antigravity", payload, self.project)
        self.assertEqual(decision, "ask")
        self.assertEqual(self.reply(decision)["decision"], "force_ask")

    @unittest.skipIf(os.name != "posix", "the sudo password box is for macOS and Linux")
    def test_sudo_gets_its_password_box_through_overwrite(self):
        payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": "sudo true", "Cwd": "."}}}
        box = starhooks.sudo_password_box("antigravity", payload, self.project)
        self.assertEqual(box[0], "rewrite")
        self.assertEqual(list(box[1]), ["CommandLine"])
        self.assertTrue(box[1]["CommandLine"].endswith("sudo true"))
        self.assertIn("SUDO_ASKPASS=", box[1]["CommandLine"])
        body = self.reply("ask", box[1])
        self.assertEqual(body["decision"], "force_ask")
        self.assertEqual(body["overwrite"], box[1])

    def test_blocked_write_records_no_edit_and_no_state_folder(self):
        secret = ("-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow" + "IBAAKCAQEA1234567890abcdef\n-----END "
                  + "RSA PRIVATE KEY-----\n")
        payload = {"toolCall": {"name": "write_file", "args": {"Path": str(self.project / "app.py"),
                                                                "Content": secret}}}
        decision, _, _ = starhooks.check("antigravity", payload, self.project)
        self.assertEqual(decision, "deny")
        self.assertFalse((self.project / ".star-code").exists())
        self.assertEqual(starhooks.stop_reason({}, self.project), ("", ""))

    def test_write_outside_the_project_records_no_edit(self):
        outside = Path(self.temp.name).resolve().parent / "elsewhere.txt"
        payload = {"toolCall": {"name": "write_file", "args": {"Path": str(outside), "Content": "x"}}}
        starhooks.check("antigravity", payload, self.project)
        self.assertFalse((self.project / ".star-code" / "hooks-state.json").exists())

    def test_allowed_project_write_still_records_an_edit(self):
        payload = {"toolCall": {"name": "write_file", "args": {"Path": str(self.project / "a.py"), "Content": "x = 1\n"}}}
        self.assertEqual(starhooks.check("antigravity", payload, self.project)[0], "allow")
        self.assertTrue((self.project / ".star-code" / "hooks-state.json").is_file())


import unittest.mock  # noqa: E402  (used above through unittest.mock)

load_tests = platforms.load_tests


if __name__ == "__main__":
    unittest.main()
