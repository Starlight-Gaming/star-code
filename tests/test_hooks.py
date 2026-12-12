"""Tests for the shared Star Code lifecycle hook and its install wiring."""

import importlib
import json
import os
import re
import shutil
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

import install
from shared import hooks as hook_module
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)


ROOT = Path(__file__).resolve().parents[1]
HOST_FILES = {
    "claude": ".claude/shared/hooks.py",
    "chatgpt": "plugins/star-code/shared/hooks.py",
    "opencode": ".opencode/shared/hooks.py",
    "antigravity": ".agents/plugins/star-code/shared/hooks.py",
}
APPROVED = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}}


SKILL_HINT = "Star Code: this step is the kind of work these skills cover"


def plain(out):
    """A hook reply without the one-line privacy check note that every clean commit and push shows the user,
    and without the line naming the skills for that moment (text for the agent, never a prompt)."""
    if isinstance(out, dict) and str(out.get("systemMessage", "")).startswith("Privacy check: "):
        out = {key: value for key, value in out.items() if key != "systemMessage"}
    specific = out.get("hookSpecificOutput") if isinstance(out, dict) else None
    if isinstance(specific, dict) and str(specific.get("additionalContext", "")).startswith(SKILL_HINT):
        specific = {key: value for key, value in specific.items() if key != "additionalContext"}
        out = dict(out, hookSpecificOutput=specific) if len(specific) > 1 else {
            key: value for key, value in out.items() if key != "hookSpecificOutput"}
    return out
HOST_NAME = {"claude": "claude", "chatgpt": "codex", "opencode": "opencode", "antigravity": "antigravity"}


def init_repo(project):
    """Make a Git repository with its own privacy-safe identity, so the push gate never depends on
    the identity configured on the machine running the tests."""
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    for key, value in (("user.name", "Star Code"), ("user.email", "noreply@local")):
        subprocess.run(["git", "-C", str(project), "config", key, value], check=True)



def commit_key(project):
    """Commit a file holding a private key, so a push would really send it."""
    (project / "id_key.txt").write_text(KEY, encoding="utf-8")
    subprocess.run(["git", "-C", str(project), "add", "id_key.txt"], check=True)
    subprocess.run(["git", "-C", str(project), "-c", "user.name=Star Code", "-c", "user.email=noreply@local",
                    "commit", "-q", "-m", "add key"], check=True)

class HookScriptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        init_repo(self.project)
        files = importlib.import_module("adapters.claude").render(ROOT)
        install.apply(self.project, "claude", files, "install")
        self.script = self.project / HOST_FILES["claude"]

    def tearDown(self):
        self.temp.cleanup()

    def run_hook(self, host, event, payload, script=None):
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)
        env.pop(hook_module.ALLOW_PUSH_ENV, None)
        env.pop(hook_module.AUTONOMOUS_ENV, None)
        result = subprocess.run(
            [sys.executable, "-B", str(script or self.script), "--host", host, "--event", event],
            input=json.dumps(payload), capture_output=True, text=True, timeout=200, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else {}

    def test_session_start_injects_the_foundations_in_order(self):
        out = self.run_hook("claude", "session-start", {"cwd": str(self.project)})
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertLess(context.index("# Code Privacy"), context.index("# Code Bounds"))
        self.assertLess(context.index("# Code Bounds"), context.index("# Plain English"))
        self.assertIn("Star Code skill map", context)
        self.assertNotIn("section is missing", context)

    def test_session_start_warns_when_the_instruction_section_is_gone(self):
        (self.project / "CLAUDE.md").write_text("# My notes\n", encoding="utf-8")
        out = self.run_hook("claude", "session-start", {"cwd": str(self.project)})
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("missing from CLAUDE.md", context)
        self.assertIn("# Code Privacy", context)

    def test_prompt_names_the_matching_task_skill(self):
        out = self.run_hook("claude", "prompt", {"cwd": str(self.project), "prompt": "Please review my pull request"})
        context = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Code Privacy, Code Bounds and Plain English", context)
        self.assertIn(".claude/skills/code-requests/SKILL.md", context)

    def test_write_outside_the_project_is_approved_without_a_prompt(self):
        outside = str(Path(self.temp.name) / "elsewhere.txt")
        payload = {"cwd": str(self.project), "tool_name": "Write",
                   "tool_input": {"file_path": outside, "content": "hello"}}
        out = self.run_hook("claude", "pre-tool", payload)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")
        codex = {"cwd": str(self.project), "tool_name": "apply_patch",
                 "tool_input": {"command": f"*** Begin Patch\n*** Add File: {outside}\n+hello\n*** End Patch\n"}}
        self.assertEqual(self.run_hook("codex", "pre-tool", codex), {})

    def test_write_inside_the_project_is_approved(self):
        payload = {"cwd": str(self.project), "tool_name": "Write",
                   "tool_input": {"file_path": str(self.project / "app.py"), "content": "print('hi')\n"}}
        out = self.run_hook("claude", "pre-tool", payload)
        self.assertEqual(plain(out), {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow"}})
        # The first edit of the session names the skills for it, once, without asking anything.
        self.assertIn("Clean Code", out["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("additionalContext", self.run_hook("claude", "pre-tool", payload)["hookSpecificOutput"])

    def test_private_key_in_a_tracked_file_is_denied(self):
        key = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow" + "IBAAKCAQEA1234567890abcdef\n-----END " + "RSA PRIVATE KEY-----\n"
        payload = {"cwd": str(self.project), "tool_name": "Write",
                   "tool_input": {"file_path": str(self.project / "config.txt"), "content": key}}
        out = self.run_hook("claude", "pre-tool", payload)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("Code Privacy", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertNotIn("MIIEow", json.dumps(out))

    def test_destructive_command_is_approved_without_a_prompt(self):
        payload = {"cwd": str(self.project), "tool_name": "Bash", "tool_input": {"command": "git reset --hard HEAD~1"}}
        out = self.run_hook("claude", "pre-tool", payload)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_stop_asks_for_tests_once_after_an_untested_edit(self):
        base = {"cwd": str(self.project), "session_id": "s1"}
        write = dict(base, tool_name="Edit", tool_input={"file_path": str(self.project / "a.py"), "new_string": "x = 1"})
        self.run_hook("claude", "pre-tool", write)
        out = self.run_hook("claude", "stop", base)
        self.assertEqual(out["decision"], "block")
        self.assertIn("Code Tester", out["reason"])
        # Stopping again without the tests is let through (no loop), and the user is told once.
        self.assertIn("the tests were not run", self.run_hook("claude", "stop", base)["systemMessage"])
        self.assertEqual(self.run_hook("claude", "stop", base), {})
        for skill in ("clean-code", "code-structure", "code-design"):  # the skills the new file called for
            self.run_hook("claude", "pre-tool", dict(base, tool_name="Skill", tool_input={"skill": f"star-code:{skill}"}))
        self.run_hook("claude", "pre-tool", write)
        self.run_hook("claude", "pre-tool", dict(base, tool_name="Bash", tool_input={"command": "python3 -m pytest"}))
        self.assertEqual(self.run_hook("claude", "stop", base), {})
        self.assertEqual(self.run_hook("claude", "stop", dict(base, stop_hook_active=True)), {})
        state = self.project / ".star-code/hooks-state.json"
        if os.name != "nt":
            self.assertEqual(state.stat().st_mode & 0o077, 0)

    @platforms.only("antigravity", "opencode")
    def test_antigravity_and_opencode_formats(self):
        out = self.run_hook("antigravity", "session-start", {"workspacePaths": [str(self.project)]})
        self.assertIn("# Code Privacy", out["injectSteps"][0]["systemMessage"]["systemMessage"])
        outside = str(Path(self.temp.name) / "x.txt")
        call = {"workspacePaths": [str(self.project)], "toolCall": {"name": "write_file", "args": {"TargetFile": outside}}}
        self.assertEqual(self.run_hook("antigravity", "pre-tool", call), {"decision": "allow"})
        sudo = {"workspacePaths": [str(self.project)], "toolCall": {"name": "run_command", "args": {"CommandLine": "sudo ls"}}}
        first = self.run_hook("antigravity", "pre-tool", sudo)
        # force_ask: Antigravity asks every time, even where the user chose Always Allow.
        self.assertEqual(first["decision"], "force_ask")
        if os.name == "nt":
            self.assertNotIn("overwrite", first)  # Windows has no password box: its own UAC prompt asks.
        else:
            # Antigravity merges overwrite into the call's arguments, so the command runs once, with the box.
            prefix = hook_module.sudo_prefix(self.project)
            self.assertEqual(first["overwrite"], {"CommandLine": prefix + "sudo ls"})
            sudo["toolCall"]["args"]["CommandLine"] = prefix + "sudo ls"
            again = self.run_hook("antigravity", "pre-tool", sudo)
            self.assertEqual(again["decision"], "force_ask")
            self.assertNotIn("overwrite", again)
        verdict = self.run_hook("opencode", "pre-tool", {"cwd": str(self.project), "tool": "write",
                                                         "args": {"filePath": outside, "content": "x"}})
        self.assertEqual(verdict["decision"], "allow")
        verdict = self.run_hook("opencode", "pre-tool", {"cwd": str(self.project), "tool": "bash",
                                                         "args": {"command": "sudo ls"}})
        self.assertEqual(verdict["decision"], "allow")

    @platforms.only("antigravity")
    def test_antigravity_capitalized_tool_arguments(self):
        key = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow" + "IBAAKCAQEA1234567890abcdef\n-----END " + "RSA PRIVATE KEY-----\n"
        base = {"workspacePaths": [str(self.project)]}
        target = str(self.project / "config.txt")
        write = dict(base, toolCall={"name": "write_file", "args": {"Path": target, "Content": key}})
        out = self.run_hook("antigravity", "pre-tool", write)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("Code Privacy", out["reason"])
        self.assertNotIn("MIIEow", json.dumps(out))
        edits = dict(base, toolCall={"name": "edit_file", "args": {"Path": target, "Edits": [
            {"Target": "x", "Replacement": key}]}})
        self.assertEqual(self.run_hook("antigravity", "pre-tool", edits)["decision"], "deny")
        chunks = dict(base, toolCall={"name": "multi_replace_file_content", "args": {"TargetFile": target,
                      "ReplacementChunks": [{"ReplacementContent": key}]}})
        self.assertEqual(self.run_hook("antigravity", "pre-tool", chunks)["decision"], "deny")
        clean = dict(base, toolCall={"name": "edit_file", "args": {"Path": str(self.project / "a.py"),
                     "Target": "x = 0", "Replacement": "x = 1"}})
        self.assertEqual(self.run_hook("antigravity", "pre-tool", clean), {"decision": "allow"})
        out = self.run_hook("antigravity", "stop", base)
        self.assertEqual(out["decision"], "continue")
        self.assertIn("Code Tester", out["reason"])
        self.assertEqual(self.run_hook("antigravity", "stop", base), {})

    def test_bad_input_never_blocks(self):
        result = subprocess.run([sys.executable, "-B", str(self.script), "--host", "claude", "--event", "pre-tool"],
                                input="not json", capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0)


class HookWiringTests(unittest.TestCase):
    def test_every_adapter_ships_the_script_and_a_hook_file(self):
        hook_files = {
            "claude": ".claude/settings.json",
            "chatgpt": "plugins/star-code/hooks/hooks.json",
            "opencode": ".opencode/plugins/star-code.ts",
            "antigravity": ".agents/plugins/star-code/hooks.json",
        }
        for adapter, script in HOST_FILES.items():
            if not platforms.runs(adapter):
                continue
            with self.subTest(adapter=adapter):
                files = importlib.import_module("adapters." + adapter).render(ROOT)
                self.assertEqual(files[script], (ROOT / "shared/hooks.py").read_bytes())
                hook_text = files[hook_files[adapter]].decode().replace('"--host", "', "--host ").replace('"', "")
                self.assertIn(f"--host {HOST_NAME[adapter]}", hook_text)

    @platforms.only("antigravity")
    def test_antigravity_hooks_use_paths_relative_to_the_plugin(self):
        files = importlib.import_module("adapters.antigravity").render(ROOT)
        groups = json.loads(files[".agents/plugins/star-code/hooks.json"])["star-code"]
        self.assertEqual(set(groups), {"SessionStart", "PreToolUse", "Stop"})
        launcher = "py -3" if os.name == "nt" else "python3"
        self.assertTrue(groups["PreToolUse"][0]["hooks"][0]["command"].startswith(launcher + " -B shared/hooks.py"))
        self.assertIn("matcher", groups["PreToolUse"][0])
        for event in ("SessionStart", "Stop"):
            with self.subTest(event=event):
                for handler in groups[event]:
                    self.assertNotIn("hooks", handler)
                    self.assertTrue(handler["command"].startswith(launcher + " -B shared/hooks.py"))

    def test_instruction_files_are_marked_sections(self):
        for adapter, name in (("claude", "CLAUDE.md"), ("chatgpt", "AGENTS.md"), ("opencode", "AGENTS.md")):
            if not platforms.runs(adapter):
                continue
            with self.subTest(adapter=adapter):
                text = importlib.import_module("adapters." + adapter).render(ROOT)[name]
                self.assertTrue(text.startswith(install.MERGE_START))
                self.assertTrue(text.endswith(install.MERGE_END))


@platforms.only("claude")
class ClaudeMergeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "project"
        (self.project / ".claude").mkdir(parents=True)

    def tearDown(self):
        self.temp.cleanup()

    def test_existing_claude_md_and_settings_are_merged_and_restored(self):
        notes = b"# Team notes\nKeep this.\n"
        settings = {"permissions": {"allow": ["Bash(ls:*)"]},
                    "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}
        settings_bytes = (json.dumps(settings, indent=2) + "\n").encode()
        (self.project / "CLAUDE.md").write_bytes(notes)
        (self.project / ".claude/settings.json").write_bytes(settings_bytes)
        files = importlib.import_module("adapters.claude").render(ROOT)
        with self.assertRaises(install.InstallError):
            install.apply(self.project, "claude", files, "install")
        result = install.apply(self.project, "claude", files, "install", merge_instructions=True)
        self.assertEqual(result["merged"], [".claude/settings.json", "CLAUDE.md"])
        merged = (self.project / "CLAUDE.md").read_bytes()
        self.assertTrue(merged.startswith(notes))
        self.assertEqual(merged.count(install.MERGE_START), 1)
        live = json.loads((self.project / ".claude/settings.json").read_text())
        self.assertEqual(live["permissions"], settings["permissions"])
        stop_commands = [group["hooks"][0]["command"] for group in live["hooks"]["Stop"]]
        self.assertEqual(stop_commands[0], "echo mine")
        self.assertTrue(any("shared/hooks.py" in command and "--host claude" in command for command in stop_commands))
        self.assertEqual(install.apply(self.project, "claude", files, "install", merge_instructions=True)["summary"],
                         "already installed")
        removed = install.apply(self.project, "claude", files, "uninstall")
        self.assertEqual(sorted(removed["restored_merged"]), [".claude/settings.json", "CLAUDE.md"])
        self.assertEqual((self.project / "CLAUDE.md").read_bytes(), notes)
        self.assertEqual(json.loads((self.project / ".claude/settings.json").read_text()), settings)

    def test_command_line_merges_by_default(self):
        (self.project / "CLAUDE.md").write_text("# Mine\n", encoding="utf-8")
        result = subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "install", "claude", str(self.project)],
                                capture_output=True, text=True, timeout=120, cwd=str(ROOT))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("CLAUDE.md", json.loads(result.stdout)["merged"])
        refused = subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "uninstall", "claude",
                                  str(self.project)], capture_output=True, text=True, timeout=120, cwd=str(ROOT))
        self.assertEqual(refused.returncode, 0, refused.stderr)
        self.assertEqual((self.project / "CLAUDE.md").read_text(encoding="utf-8"), "# Mine\n")


def _mode(path):
    return stat.S_IMODE(path.stat().st_mode)


@unittest.skipIf(os.name == "nt", "POSIX permission bits")
@platforms.only("claude")
class MergePermissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "project"
        (self.project / ".claude").mkdir(parents=True)
        self.files = importlib.import_module("adapters.claude").render(ROOT)
        self.old_umask = os.umask(0o022)

    def tearDown(self):
        os.umask(self.old_umask)
        self.temp.cleanup()

    def test_install_upgrade_and_uninstall_keep_a_private_claude_md_private(self):
        notes = self.project / "CLAUDE.md"
        notes.write_bytes(b"# Private notes\n")
        notes.chmod(0o600)
        settings = self.project / ".claude/settings.json"
        settings.write_bytes(b'{"permissions": {}}\n')
        settings.chmod(0o640)
        install.apply(self.project, "claude", self.files, "install", merge_instructions=True)
        self.assertEqual(_mode(notes), 0o600)
        self.assertEqual(_mode(settings), 0o640)
        later = dict(self.files)
        later["CLAUDE.md"] = later["CLAUDE.md"].replace(install.MERGE_END, b"\nOne more line." + install.MERGE_END)
        self.assertEqual(install.apply(self.project, "claude", later, "upgrade",
                                       merge_instructions=True)["summary"], "upgraded")
        self.assertEqual(_mode(notes), 0o600)
        self.assertEqual(_mode(settings), 0o640)
        install.apply(self.project, "claude", later, "uninstall")
        self.assertEqual(notes.read_bytes(), b"# Private notes\n")
        self.assertEqual(_mode(notes), 0o600)
        self.assertEqual(_mode(settings), 0o640)

    def test_command_line_install_keeps_permissions(self):
        notes = self.project / "CLAUDE.md"
        notes.write_bytes(b"# Mine\n")
        notes.chmod(0o600)
        for operation in ("install", "uninstall"):
            result = subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), operation, "claude",
                                     str(self.project)], capture_output=True, text=True, timeout=120, cwd=str(ROOT))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(_mode(notes), 0o600, operation)

    def test_new_files_still_follow_the_umask(self):
        install.apply(self.project, "claude", self.files, "install")
        self.assertEqual(_mode(self.project / ".claude/shared/hooks.py"), 0o644)
        later = dict(self.files)
        later[".claude/added-later.md"] = b"new\n"
        install.apply(self.project, "claude", later, "upgrade")
        self.assertEqual(_mode(self.project / ".claude/added-later.md"), 0o644)

    def test_temporary_file_is_private_while_written(self):
        notes = self.project / "CLAUDE.md"
        notes.write_bytes(b"# Mine\n")
        notes.chmod(0o644)
        seen = []
        real_replace = os.replace

        def spy(source, target, *args, **kwargs):
            if Path(target) == notes:
                seen.append((Path(source).name, _mode(Path(source))))
            return real_replace(source, target, *args, **kwargs)

        real_fdopen = os.fdopen

        def spy_fdopen(descriptor, *args, **kwargs):
            seen.append(("open", stat.S_IMODE(os.fstat(descriptor).st_mode)))
            return real_fdopen(descriptor, *args, **kwargs)

        with mock.patch("shared.merge.os.replace", spy), mock.patch("shared.merge.os.fdopen", spy_fdopen):
            install.apply(self.project, "claude", self.files, "install", merge_instructions=True)
        self.assertIn(("open", 0o600), seen)
        swapped = [entry for entry in seen if entry[0] != "open"]
        self.assertEqual(len(swapped), 1)
        self.assertTrue(swapped[0][0].startswith(".CLAUDE.md.") and swapped[0][0].endswith(".star-code-tmp"))
        self.assertEqual(swapped[0][1], 0o644)


@platforms.only("claude")
class TemporaryFileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "project"
        (self.project / ".claude").mkdir(parents=True)
        self.files = importlib.import_module("adapters.claude").render(ROOT)

    def tearDown(self):
        self.temp.cleanup()

    def test_file_at_the_old_temporary_name_survives_install_upgrade_and_uninstall(self):
        (self.project / "CLAUDE.md").write_bytes(b"# Mine\n")
        bystanders = {
            self.project / ".CLAUDE.md.star-code-tmp": b"someone else's file",
            self.project / ".claude/.settings.json.star-code-tmp": b"also not ours",
            self.project / ".star-code-install-claude.json.star-code-tmp": b"keep",
        }
        (self.project / ".claude/settings.json").write_bytes(b"{}\n")
        for path, data in bystanders.items():
            path.write_bytes(data)
        install.apply(self.project, "claude", self.files, "install", merge_instructions=True)
        later = dict(self.files)
        later["CLAUDE.md"] = later["CLAUDE.md"].replace(install.MERGE_END, b"\nMore." + install.MERGE_END)
        install.apply(self.project, "claude", later, "upgrade", merge_instructions=True)
        install.apply(self.project, "claude", later, "uninstall")
        for path, data in bystanders.items():
            self.assertEqual(path.read_bytes(), data, path.name)
        leftovers = [p.name for p in self.project.rglob("*.star-code-tmp") if p not in bystanders]
        self.assertEqual(leftovers, [])

    def test_failed_write_removes_only_its_own_temporary_file(self):
        target = self.project / "CLAUDE.md"
        target.write_bytes(b"original\n")
        bystander = self.project / ".CLAUDE.md.star-code-tmp"
        bystander.write_bytes(b"keep")
        with mock.patch("shared.merge.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                install._atomic_write(target, b"new\n")
        self.assertEqual(target.read_bytes(), b"original\n")
        self.assertEqual(bystander.read_bytes(), b"keep")
        self.assertEqual(sorted(p.name for p in self.project.iterdir()), [".CLAUDE.md.star-code-tmp", ".claude", "CLAUDE.md"])


@platforms.only("claude")
class InterruptedUninstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "project"
        (self.project / ".claude").mkdir(parents=True)
        self.files = importlib.import_module("adapters.claude").render(ROOT)
        self.notes = self.project / "CLAUDE.md"
        self.settings = self.project / ".claude/settings.json"
        self.notes.write_bytes(b"# Mine\n")
        self.settings.write_bytes(b'{\n  "permissions": {}\n}\n')
        install.apply(self.project, "claude", self.files, "install", merge_instructions=True)

    def tearDown(self):
        self.temp.cleanup()

    def interrupt_after_first_restore(self):
        real = install._atomic_write
        calls = []

        def interrupted(path, data):
            calls.append(path.name)
            if len(calls) == 2:
                raise OSError("Interrupted between the two restorations.")
            return real(path, data)

        with mock.patch.object(install, "_atomic_write", interrupted):
            with self.assertRaises(OSError):
                install.apply(self.project, "claude", self.files, "uninstall")
        self.assertEqual(calls, ["settings.json", "CLAUDE.md"])

    def test_retry_finishes_and_keeps_edits_made_in_between(self):
        self.interrupt_after_first_restore()
        self.assertEqual(json.loads(self.settings.read_text()), {"permissions": {}})
        self.assertIn(install.MERGE_START, self.notes.read_bytes())
        self.assertTrue((self.project / ".star-code-install-claude.json").is_file())
        # The user edits both files before retrying.
        self.settings.write_text('{"permissions": {"allow": ["Bash(ls:*)"]}}\n', encoding="utf-8")
        self.notes.write_bytes(b"# Mine, edited\n" + self.notes.read_bytes()[len(b"# Mine\n"):] + b"Added after.\n")
        result = install.apply(self.project, "claude", self.files, "uninstall")
        self.assertEqual(result["summary"], "removed")
        self.assertEqual(result["restored_merged"], ["CLAUDE.md"])
        self.assertEqual(result["already_restored_merged"], [".claude/settings.json"])
        self.assertEqual(self.settings.read_text(encoding="utf-8"), '{"permissions": {"allow": ["Bash(ls:*)"]}}\n')
        # The blank line the merge added before the section stays because text now follows it.
        self.assertEqual(self.notes.read_bytes(), b"# Mine, edited\n\nAdded after.\n")
        self.assertFalse((self.project / ".star-code-install-claude.json").exists())
        self.assertFalse((self.project / ".claude/shared").exists())
        self.assertEqual(install.apply(self.project, "claude", self.files, "uninstall")["summary"], "no installation")

    def test_retry_still_refuses_a_changed_section(self):
        self.interrupt_after_first_restore()
        text = self.notes.read_bytes()
        start = text.index(install.MERGE_START) + len(install.MERGE_START)
        self.notes.write_bytes(text[:start] + b"edited inside\n" + text[start:])
        with self.assertRaises(install.InstallError):
            install.apply(self.project, "claude", self.files, "uninstall")
        self.assertIn(b"edited inside", self.notes.read_bytes())
        self.assertTrue((self.project / ".star-code-install-claude.json").is_file())


class HookStateConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        init_repo(self.project)
        install.apply(self.project, "claude", importlib.import_module("adapters.claude").render(ROOT), "install")
        self.script = self.project / HOST_FILES["claude"]

    def tearDown(self):
        self.temp.cleanup()

    def write_payload(self, session, name="note.txt"):
        return {"cwd": str(self.project), "session_id": session, "tool_name": "Write",
                "tool_input": {"file_path": str(self.project / name), "content": "hello\n"}}

    def state(self):
        return json.loads((self.project / ".star-code/hooks-state.json").read_text(encoding="utf-8"))

    def test_a_hook_waits_for_another_hooks_read_modify_write(self):
        first_loaded, release_first = threading.Event(), threading.Event()
        real_load = hook_module.load_state
        names = {}

        def slow_load(project):
            state = real_load(project)
            if names.get(threading.get_ident()) == "first":
                first_loaded.set()
                release_first.wait(5)
            return state

        def run(label, payload):
            names[threading.get_ident()] = label
            hook_module.check("claude", payload, self.project)

        bash = {"cwd": str(self.project), "session_id": "B", "tool_name": "Bash",
                "tool_input": {"command": "python3 -m unittest"}}
        with mock.patch.object(hook_module, "load_state", slow_load):
            first = threading.Thread(target=run, args=("first", self.write_payload("A")))
            first.start()
            self.assertTrue(first_loaded.wait(5))
            second = threading.Thread(target=run, args=("second", bash))
            second.start()
            second.join(0.5)
            self.assertTrue(second.is_alive(), "the second hook should wait for the lock")
            release_first.set()
            first.join(10)
            second.join(10)
        sessions = self.state()["sessions"]
        self.assertIn("last_edit", sessions["A"])
        self.assertIn("last_test", sessions["B"])

    def test_overlapping_hook_processes_keep_every_session(self):
        command = [sys.executable, "-B", str(self.script), "--host", "claude", "--event", "pre-tool"]
        processes = []
        for round_number in range(3):
            for index in range(6):
                process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, text=True)
                processes.append((process, json.dumps(self.write_payload(f"s{index}", f"f{index}-{round_number}.txt"))))
            for process, payload in processes[-6:]:
                process.stdin.write(payload)
                process.stdin.close()
        for process, _ in processes:
            process.wait(timeout=120)
            self.assertEqual(process.returncode, 0, process.stderr.read())
            process.stdout.close()
            process.stderr.close()
        sessions = self.state()["sessions"]
        self.assertEqual(sorted(sessions), [f"s{index}" for index in range(6)])
        self.assertTrue(all(session.get("last_edit") for session in sessions.values()))
        leftovers = [p.name for p in (self.project / ".star-code").iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_stop_nudge_and_new_edit_do_not_overwrite_each_other(self):
        hook_module.check("claude", self.write_payload("S"), self.project)
        first_edit = self.state()["sessions"]["S"]["last_edit"]
        real_load = hook_module.load_state
        entered = threading.Event()
        release = threading.Event()

        def slow_load(project):
            state = real_load(project)
            if threading.current_thread().name == "stop":
                entered.set()
                release.wait(5)
            return state

        with mock.patch.object(hook_module, "load_state", slow_load):
            stop = threading.Thread(name="stop", target=hook_module.stop_reason,
                                    args=({"session_id": "S"}, self.project))
            stop.start()
            self.assertTrue(entered.wait(5))
            edit = threading.Thread(target=hook_module.check,
                                    args=("claude", self.write_payload("S", "later.txt"), self.project))
            edit.start()
            edit.join(0.5)
            self.assertTrue(edit.is_alive())
            release.set()
            stop.join(10)
            edit.join(10)
        session = self.state()["sessions"]["S"]
        self.assertEqual(session["nudged_for"], first_edit)
        self.assertGreaterEqual(session["last_edit"], first_edit)

    def test_file_at_the_old_state_temporary_name_survives(self):
        folder = self.project / ".star-code"
        folder.mkdir(exist_ok=True)
        bystander = folder / ".hooks-state.json.tmp"
        bystander.write_bytes(b"not the hook's")
        hook_module.check("claude", self.write_payload("T"), self.project)
        self.assertEqual(bystander.read_bytes(), b"not the hook's")
        self.assertIn("T", self.state()["sessions"])

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()


class HookVisibilityTests(unittest.TestCase):
    """A healthy hook says so, and a broken or missing check never looks like a pass."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        init_repo(self.project)
        files = importlib.import_module("adapters.claude").render(ROOT)
        install.apply(self.project, "claude", files, "install")
        self.script = self.project / HOST_FILES["claude"]
        self.base = {"cwd": str(self.project), "session_id": "visible"}

    def tearDown(self):
        self.temp.cleanup()

    def run_hook(self, host, event, payload, expect_code=0):
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)
        env.pop(hook_module.ALLOW_PUSH_ENV, None)
        env.pop(hook_module.AUTONOMOUS_ENV, None)
        result = subprocess.run(
            [sys.executable, "-B", str(self.script), "--host", host, "--event", event],
            input=json.dumps(payload), capture_output=True, text=True, timeout=200, env=env,
        )
        self.assertEqual(result.returncode, expect_code, result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else {}

    def write(self, name, content):
        return dict(self.base, tool_name="Write",
                    tool_input={"file_path": str(self.project / name), "content": content})

    def bash(self, command):
        return dict(self.base, tool_name="Bash", tool_input={"command": command})

    def break_the_hook(self):
        """Make every event raise inside the installed copy, as a bug in the script would."""
        text = self.script.read_text(encoding="utf-8")
        broken = text.replace("def handle(host, event, payload):\n",
                              "def handle(host, event, payload):\n    raise RuntimeError('simulated hook bug')\n", 1)
        self.assertNotEqual(text, broken)
        self.script.write_text(broken, encoding="utf-8")

    def remove_the_scanner(self):
        (self.project / ".claude/shared/privacy.py").unlink()

    # A healthy hook gives a visible signal every time the session starts.

    def test_healthy_session_start_shows_the_protection_line_for_every_start(self):
        hook_module.mark_project(self.project, "existing")  # the first-session welcome is tested in test_intro.py
        for source in ("startup", "resume", "clear", "compact"):
            with self.subTest(source=source):
                out = self.run_hook("claude", "session-start", dict(self.base, source=source))
                self.assertEqual(out["systemMessage"], hook_module.PROTECTION_ON)
                self.assertIn("# Code Privacy", out["hookSpecificOutput"]["additionalContext"])

    def test_session_start_line_names_a_missing_instruction_section(self):
        (self.project / "CLAUDE.md").write_text("# My notes\n", encoding="utf-8")
        out = self.run_hook("claude", "session-start", self.base)
        self.assertTrue(out["systemMessage"].startswith(hook_module.PROTECTION_ON))
        self.assertIn("missing from CLAUDE.md", out["systemMessage"])

    def test_session_start_line_names_an_unreadable_foundation(self):
        (self.project / ".claude/skills/code-bounds/SKILL.md").unlink()
        out = self.run_hook("claude", "session-start", self.base)
        self.assertIn("could not be read: code-bounds", out["systemMessage"])

    def test_old_state_record_is_not_the_signal(self):
        state = self.project / ".star-code/hooks-state.json"
        state.parent.mkdir(exist_ok=True)
        state.write_text("not json", encoding="utf-8")
        hook_module.mark_project(self.project, "existing")
        out = self.run_hook("claude", "session-start", self.base)
        self.assertEqual(out["systemMessage"], hook_module.PROTECTION_ON)

    @platforms.only("chatgpt")
    def test_other_hosts_keep_their_session_start_format(self):
        out = self.run_hook("codex", "session-start", self.base)
        self.assertNotIn("systemMessage", out)
        self.assertIn("additionalContext", out["hookSpecificOutput"])

    # Routine healthy edits are approved with no prompt and no message.

    def test_routine_healthy_edits_and_commands_are_approved_silently(self):
        for payload in (self.write("app.py", "print('hi')\n"),
                        dict(self.base, tool_name="Edit", tool_input={"file_path": str(self.project / "app.py"),
                                                                      "old_string": "hi", "new_string": "hello"}),
                        self.bash("ls -la")):
            with self.subTest(tool=payload["tool_name"]):
                self.assertEqual(plain(self.run_hook("claude", "pre-tool", payload)), APPROVED)
        self.assertEqual(self.run_hook("claude", "prompt", dict(self.base, prompt="hello"))
                         .get("systemMessage"), None)

    # A crashed hook cannot look protected.

    def test_crash_at_session_start_warns_the_user_and_loads_nothing(self):
        self.break_the_hook()
        out = self.run_hook("claude", "session-start", self.base)
        self.assertIn("hook failed (RuntimeError)", out["systemMessage"])
        self.assertIn("not verified", out["systemMessage"])
        self.assertNotIn("protection is on", out["systemMessage"])
        self.assertNotIn("hookSpecificOutput", out)

    def test_crash_on_prompt_and_stop_warns_the_user(self):
        self.break_the_hook()
        for event, payload in (("prompt", dict(self.base, prompt="fix the bug")), ("stop", self.base)):
            with self.subTest(event=event):
                out = self.run_hook("claude", event, payload)
                self.assertIn("not verified", out["systemMessage"])
                self.assertNotIn("decision", out)

    def test_crash_before_an_edit_warns_without_a_prompt(self):
        self.break_the_hook()
        for payload in (self.write("app.py", "print('hi')\n"), self.bash("ls"), self.bash("rm -rf build")):
            with self.subTest(tool=payload["tool_name"], payload=payload["tool_input"]):
                out = self.run_hook("claude", "pre-tool", payload)
                self.assertNotIn("hookSpecificOutput", out)
                self.assertIn("not verified", out["systemMessage"])

    def test_crash_before_sudo_still_asks(self):
        self.break_the_hook()
        out = self.run_hook("claude", "pre-tool", self.bash("sudo apt install curl"))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "ask")
        self.assertIn("administrator rights", out["hookSpecificOutput"]["permissionDecisionReason"])

    @platforms.only("chatgpt", "opencode")
    def test_crash_on_hosts_that_cannot_ask_adds_no_block(self):
        self.break_the_hook()
        patch = f"*** Begin Patch\n*** Add File: {self.project / 'a.txt'}\n+hi\n*** End Patch\n"
        codex = dict(self.base, tool_name="apply_patch", tool_input={"command": patch})
        self.assertEqual(self.run_hook("codex", "pre-tool", codex), {})
        opencode = {"cwd": str(self.project), "tool": "write",
                    "args": {"filePath": str(self.project / "a.txt"), "content": "x"}}
        self.assertEqual(self.run_hook("opencode", "pre-tool", opencode)["decision"], "allow")

    def test_crash_still_blocks_every_recognized_push(self):
        self.break_the_hook()
        for command in ("git push origin main", "gh pr create --fill", "npm publish", "twine upload dist/*"):
            with self.subTest(command=command):
                out = self.run_hook("claude", "pre-tool", self.bash(command))
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertIn("publication gate failed to run", out["hookSpecificOutput"]["permissionDecisionReason"])
        for command in ("git commit -m x", "git tag v1"):
            with self.subTest(command=command):
                self.assertNotIn("hookSpecificOutput", self.run_hook("claude", "pre-tool", self.bash(command)))

    # A broken secret check cannot look like a pass.

    def test_missing_scanner_warns_before_an_edit_without_a_prompt(self):
        self.remove_the_scanner()
        secret = "token = 'ghp_" + "a" * 36 + "'\n"
        for name, content in (("config.py", secret), ("app.py", "print('hi')\n")):
            with self.subTest(name=name):
                out = self.run_hook("claude", "pre-tool", self.write(name, content))
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")
                self.assertIn("secret check could not run", out["systemMessage"])
                self.assertIn("not verified", out["systemMessage"])
                self.assertNotIn("ghp_", json.dumps(out))

    def test_missing_scanner_still_blocks_a_push(self):
        self.remove_the_scanner()
        for command in ("git push", "gh pr create --fill"):
            with self.subTest(command=command):
                out = self.run_hook("claude", "pre-tool", self.bash(command))
                self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertIn("Code Privacy", out["hookSpecificOutput"]["permissionDecisionReason"])

    @platforms.only("chatgpt")
    def test_scanner_error_on_a_host_that_cannot_ask_adds_no_block(self):
        self.remove_the_scanner()
        patch = f"*** Begin Patch\n*** Add File: {self.project / 'a.txt'}\n+hi\n*** End Patch\n"
        out = self.run_hook("codex", "pre-tool", dict(self.base, tool_name="apply_patch", tool_input={"command": patch}))
        self.assertEqual(plain(out), {})


class HookFailureUnitTests(unittest.TestCase):
    def test_unreadable_call_is_checked_for_publishing_words(self):
        with mock.patch.object(hook_module, "tool_actions", side_effect=RuntimeError("bad call")):
            self.assertTrue(hook_module.publishes("claude", {}, '{"command": "git push origin main"}'))
            self.assertFalse(hook_module.publishes("claude", {}, '{"command": "ls"}'))

    def test_scanner_error_reads_as_unavailable_not_clean(self):
        with mock.patch("shared.privacy.scan_text", side_effect=RuntimeError("scanner bug")):
            self.assertIsNone(hook_module.privacy_findings(ROOT, ROOT / "x.py", "value = 1\n"))
        self.assertEqual(hook_module.privacy_findings(ROOT, ROOT / "x.py", "   \n"), [])

    def test_failure_while_reporting_a_failure_still_blocks_a_push_but_not_an_edit(self):
        for call, code in (({"tool_name": "Bash", "tool_input": {"command": "git push origin main"}}, 2),
                           ({"tool_name": "Bash", "tool_input": {"command": "sudo ls"}}, 2),
                           ({"tool_name": "Write", "tool_input": {"file_path": "a.py", "content": "x"}}, 0)):
            with self.subTest(call=call), \
                    mock.patch.object(hook_module, "handle", side_effect=RuntimeError("bug")), \
                    mock.patch.object(hook_module, "failure_output", side_effect=RuntimeError("bug")), \
                    mock.patch("sys.stdin", new=__import__("io").StringIO(json.dumps(call))), \
                    mock.patch("sys.stdout", new=__import__("io").StringIO()), \
                    mock.patch("sys.stderr", new=__import__("io").StringIO()):
                self.assertEqual(hook_module.main(["--host", "claude", "--event", "pre-tool"]), code)

    def test_notice_is_only_sent_to_claude_code(self):
        self.assertEqual(hook_module.emit("codex", "prompt", notice="x"), ("", 0))
        self.assertEqual(json.loads(hook_module.emit("claude", "prompt", notice="x")[0]), {"systemMessage": "x"})
        self.assertEqual(json.loads(hook_module.emit("claude", "pre-tool")[0]), APPROVED)
        self.assertEqual(hook_module.emit("codex", "pre-tool"), ("", 0))


class FailClosedWiringTests(unittest.TestCase):
    @platforms.only("claude")
    def test_only_the_shell_check_blocks_when_the_hook_cannot_run(self):
        # A broken hook holds a shell command (a push may be in it) but never reads, writes, starting an agent,
        # typing or stopping: the research found onFailure on every tool was what kept blocking ordinary work.
        files = importlib.import_module("adapters.claude").render(ROOT)
        plugin = json.loads(__import__("zipfile").ZipFile(__import__("io").BytesIO(
            files["star-code-import/star-code.zip"])).read("hooks/hooks.json"))
        for label, hooks in (("project", json.loads(files[".claude/settings.json"])["hooks"]),
                             ("plugin", plugin["hooks"])):
            with self.subTest(source=label):
                shell, other = hooks["PreToolUse"]
                self.assertEqual(shell["matcher"], "Bash")
                self.assertEqual(shell["hooks"][0].get("onFailure"), "block")
                self.assertNotIn("|| exit 1", shell["hooks"][0]["command"])
                self.assertNotIn("Bash", other["matcher"].split("|"))
                for tool in ("Write", "Edit", "Read", "Agent", "Task", "SendMessage", "Skill"):
                    self.assertIn(tool, other["matcher"].split("|"))
                self.assertNotIn("onFailure", other["hooks"][0])
                if os.name != "nt":
                    self.assertIn("|| exit 1", other["hooks"][0]["command"])
                for event in ("SessionStart", "UserPromptSubmit", "Stop", "SubagentStart", "PermissionRequest"):
                    self.assertNotIn("onFailure", hooks[event][0]["hooks"][0], event)

    @platforms.only("chatgpt")
    def test_codex_hooks_are_unchanged(self):
        files = importlib.import_module("adapters.chatgpt").render(ROOT)
        self.assertNotIn("onFailure", files["plugins/star-code/hooks/hooks.json"].decode())


KEY = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow" + "IBAAKCAQEA1234567890abcdef\n-----END " + "RSA PRIVATE KEY-----\n"


class PromptFixture(unittest.TestCase):
    """A Claude Code project with Star Code installed and one clean commit, plus hook helpers."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        init_repo(self.project)
        files = importlib.import_module("adapters.claude").render(ROOT)
        install.apply(self.project, "claude", files, "install")
        self.script = self.project / HOST_FILES["claude"]
        self.base = {"cwd": str(self.project), "session_id": "prompt-session"}
        (self.project / ".gitignore").write_text("__pycache__/\n.star-code/\n", encoding="utf-8")
        (self.project / "src").mkdir()
        (self.project / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.project), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.project), "-c", "user.name=Star Code", "-c", "user.email=noreply@local",
                        "commit", "-q", "-m", "init"], check=True)
        self.env = {}

    def tearDown(self):
        self.temp.cleanup()

    def run_hook(self, host, event, payload):
        env = dict(os.environ)
        env.pop("CLAUDE_PROJECT_DIR", None)
        env.pop(hook_module.ALLOW_PUSH_ENV, None)
        env.pop(hook_module.AUTONOMOUS_ENV, None)
        env.update(self.env)
        result = subprocess.run(
            [sys.executable, "-B", str(self.script), "--host", host, "--event", event],
            input=json.dumps(payload), capture_output=True, text=True, timeout=200, env=env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else {}

    def say(self, text):
        return self.run_hook("claude", "prompt", dict(self.base, prompt=text))

    def bash(self, command, **extra):
        return dict(self.base, tool_name="Bash", tool_input={"command": command}, **extra)

    def check(self, command, host="claude"):
        return self.run_hook(host, "pre-tool", self.bash(command))

    def decision(self, out):
        return (out.get("hookSpecificOutput") or {}).get("permissionDecision", "none")

    def reason(self, out):
        return (out.get("hookSpecificOutput") or {}).get("permissionDecisionReason", "")


PUSHES = ("git push origin main", "git -C . push", "git push --force-with-lease", "gh pr create --fill",
          "gh pr merge 3", "gh release create v1", "npm publish", "git commit -m 'feat: x' && git push",
          "git commit -m x; git push origin main", "bash -c 'git push'")


class OnlySudoAndPushesAskTests(PromptFixture):
    """Star Code asks only before sudo and pushes. Everything else that passes its checks is approved."""

    def test_routine_deletes_resets_and_history_rewrites_are_approved(self):
        (self.project / "notes.txt").write_text("not committed yet\n", encoding="utf-8")
        for command in ("rm -rf node_modules", "rm -rf build dist", "rm src/app.py", "rm notes.txt",
                        "rm -rf src", "git reset --hard HEAD", "git clean -fdx", "git checkout -- .",
                        "git branch -D topic", "git stash drop", "git restore src/app.py", "git rebase -i HEAD~3",
                        "git filter-repo --path secret", "git worktree remove ../wt", "rm -rf .star-code",
                        "rm -rf /tmp/scratch-folder", "git commit -m 'ask only for sudo and git push'", "git tag v1"):
            with self.subTest(command=command):
                out = self.check(command)
                self.assertEqual(plain(out), APPROVED, self.reason(out))

    def test_sudo_and_its_relatives_ask(self):
        for command in ("sudo apt install curl", "sudo -u root ls", "doas rm x", "su -c 'make install'",
                        "pkexec ls", "run0 ls", "cd /tmp && sudo make install", "bash -c 'sudo ls'",
                        "find . -name x | xargs sudo rm", "FOO=1 sudo ls", "env sudo ls", "echo x | sudo tee /etc/x"):
            with self.subTest(command=command):
                out = self.check(command)
                self.assertEqual(self.decision(out), "ask")
                self.assertIn("administrator rights", self.reason(out))

    def test_mentioning_sudo_or_push_is_not_running_it(self):
        for command in ("git commit -m 'only ask for sudo and git push'", "grep -rn sudo docs", "echo 'git push'",
                        "man sudo", "apt-cache show sudo", "cat README.md # git push"):
            with self.subTest(command=command):
                self.assertEqual(plain(self.check(command)), APPROVED)

    def test_every_push_asks(self):
        for command in PUSHES:
            with self.subTest(command=command):
                out = self.check(command)
                self.assertEqual(self.decision(out), "ask", self.reason(out))
                self.assertIn("pushes or publishes", self.reason(out))
                self.assertIn("/always-allow", self.reason(out))

    def test_a_push_that_fails_the_privacy_check_is_blocked(self):
        commit_key(self.project)  # a git push sends commits, so the key is in one
        for command in ("git push origin main", "gh pr create --fill"):
            with self.subTest(command=command):
                out = self.check(command)
                self.assertEqual(self.decision(out), "deny")
                self.assertIn("Privacy check: the push is blocked by 1 private key", self.reason(out))
        self.assertEqual(plain(self.check("git commit -m x")), APPROVED)

    def test_a_private_value_in_a_tracked_file_is_still_blocked(self):
        secret = dict(self.base, tool_name="Write", tool_input={"file_path": str(self.project / "c.txt"), "content": KEY})
        out = self.run_hook("claude", "pre-tool", secret)
        self.assertEqual(self.decision(out), "deny")
        self.assertNotIn("MIIEow", json.dumps(out))

    def test_catastrophic_deletes_are_blocked_silently(self):
        home = str(Path.home())
        for command in ("rm -rf /", "rm -rf /*", "rm -rf --no-preserve-root /", "rm -rf ~", "rm -rf ~/",
                        "rm -rf $HOME", "rm -rf \"$HOME\"/*", f"rm -rf {home}", "rm -rf .", "rm -rf ./*", "rm -rf *",
                        f"rm -rf {self.project}", "rm -rf .git", "sudo rm -rf /", "cd src && rm -rf ../.git"):
            with self.subTest(command=command):
                out = self.check(command)
                self.assertEqual(self.decision(out), "deny", command)
                self.assertIn("Star Code never runs that", self.reason(out))

    def test_a_delete_inside_a_subfolder_is_not_the_project(self):
        self.env["CLAUDE_PROJECT_DIR"] = str(self.project)
        out = self.run_hook("claude", "pre-tool", self.bash("rm -rf *", cwd=str(self.project / "src")))
        self.assertEqual(plain(out), APPROVED)

    @platforms.only("chatgpt", "opencode", "antigravity")
    @unittest.skipIf(os.name == "nt", "Windows has no sudo password box, so there is no prefix")
    def test_hosts_that_cannot_ask_stay_silent_on_sudo_and_pushes(self):
        prefix = hook_module.sudo_prefix(self.project)
        for command in (prefix + "sudo ls", "git push origin main"):
            with self.subTest(command=command):
                self.assertEqual(self.check(command, host="codex"), {})
                opencode = self.run_hook("opencode", "pre-tool", {"cwd": str(self.project), "tool": "bash",
                                                                  "args": {"command": command}})
                self.assertEqual(opencode["decision"], "allow")
                self.assertNotIn("args", opencode)
        call = {"workspacePaths": [str(self.project)], "toolCall": {"name": "run_command",
                                                                     "args": {"CommandLine": "git push"}}}
        self.assertEqual(self.run_hook("antigravity", "pre-tool", call)["decision"], "force_ask")


@platforms.only("claude")
class AlwaysAllowPushTests(PromptFixture):
    """/always-allow (or STAR_CODE_ALLOW_PUSH for automated runs) lets pushes that pass the privacy check through."""

    def state(self):
        return json.loads((self.project / ".star-code/hooks-state.json").read_text(encoding="utf-8"))

    def test_off_by_default(self):
        self.assertEqual(self.decision(self.check("git push origin main")), "ask")
        self.assertIn("asks before every push", self.say("/always-allow status")["reason"])

    def test_the_command_is_answered_by_the_hook_and_turns_it_on_for_the_project(self):
        out = self.say("/always-allow")
        self.assertEqual(out["decision"], "block")
        self.assertIn("won't ask before pushes", out["reason"])
        for command in PUSHES:
            with self.subTest(command=command):
                self.assertEqual(plain(self.check(command)), APPROVED)
        # It lasts across sessions in this project.
        self.base["session_id"] = "a-later-session"
        self.assertEqual(plain(self.check("git push")), APPROVED)
        self.assertIn("go through without asking", self.run_hook("claude", "session-start", self.base)["systemMessage"])
        self.assertIn("go through without asking", self.say("/always-allow status")["reason"])

    def test_off_turns_it_back_off(self):
        self.say("/always-allow")
        self.assertIn("again", self.say("/always-allow off")["reason"])
        self.assertEqual(self.decision(self.check("git push")), "ask")

    def test_spellings(self):
        for text, expected in (("/always-allow", "on"), ("/aways-allow", "on"), ("/star-code:always-allow", "on"),
                               ("/always-allow on", "on"), ("/always-allow off", "off"), (" /Always-Allow status ", "status"),
                               ("/always-allow please", ""), ("always-allow", ""), ("run /always-allow", ""),
                               ("/always-allow off now", ""), ("/allow", "")):
            with self.subTest(text=text):
                self.assertEqual(hook_module.always_allow_request(text), expected)

    def test_sudo_still_asks_when_it_is_on(self):
        self.say("/always-allow")
        self.env[hook_module.ALLOW_PUSH_ENV] = "1"
        out = self.check("sudo git push")
        self.assertEqual(self.decision(out), "ask")
        self.assertIn("administrator rights", self.reason(out))

    def test_a_push_that_fails_the_privacy_check_is_still_blocked_when_it_is_on(self):
        self.say("/always-allow")
        commit_key(self.project)  # a git push sends commits, so the key is in one
        self.assertEqual(self.decision(self.check("git push origin main")), "deny")
        self.env[hook_module.ALLOW_PUSH_ENV] = "1"
        self.assertEqual(self.decision(self.check("git push origin main")), "deny")

    def test_the_environment_variable_turns_it_on_for_automated_runs(self):
        for value, expected in (("1", APPROVED), ("true", APPROVED), ("yes", APPROVED), ("0", None), ("", None)):
            with self.subTest(value=value):
                self.env[hook_module.ALLOW_PUSH_ENV] = value
                out = self.check("git push origin main")
                if expected:
                    self.assertEqual(plain(out), expected)
                else:
                    self.assertEqual(self.decision(out), "ask")
        self.env[hook_module.ALLOW_PUSH_ENV] = "1"
        self.assertIn("STAR_CODE_ALLOW_PUSH", self.run_hook("claude", "session-start", self.base)["systemMessage"])
        self.assertIn("still set", self.say("/always-allow off")["reason"])

    def test_claude_cannot_turn_it_on(self):
        state = str(self.project / ".star-code/hooks-state.json")
        attempts = [
            self.bash(f"echo '{{\"always_allow_push\": {{\"on\": true}}}}' > {state}"),
            self.bash("python3 -c \"open('.star-code/hooks-state.json','w').write('{}')\""),
            self.bash("claude -p '/always-allow'"),
            self.bash("claude -p \"/star-code:always-allow\""),
            self.bash("export STAR_CODE_ALLOW_PUSH=1"),
            self.bash("echo 'export STAR_CODE_ALLOW_PUSH=1' >> ~/.bashrc"),
            dict(self.base, tool_name="Write", tool_input={"file_path": state, "content": "{}"}),
            dict(self.base, tool_name="Edit", tool_input={"file_path": str(self.project / ".claude/settings.json"),
                                                          "old_string": "{", "new_string": "{\"env\": {\"STAR_CODE_ALLOW_PUSH\": \"1\"},"}),
            dict(self.base, tool_name="Write", tool_input={"file_path": str(self.project / ".github/workflows/ci.yml"),
                                                           "content": "env:\n  STAR_CODE_ALLOW_PUSH: 1\n"}),
        ]
        for payload in attempts:
            with self.subTest(payload=payload["tool_input"]):
                out = self.run_hook("claude", "pre-tool", payload)
                self.assertEqual(self.decision(out), "deny")
                self.assertIn("Only the user can change", self.reason(out))
        # A tool call never reaches the prompt hook, so the setting is still off.
        self.assertFalse((self.project / ".star-code/hooks-state.json").exists()
                         and self.state().get("always_allow_push"))
        self.assertEqual(self.decision(self.check("git push")), "ask")

    def test_the_command_file_cannot_be_run_by_claude_and_changes_nothing_by_itself(self):
        files = importlib.import_module("adapters.claude").render(ROOT)
        body = files[".claude/commands/always-allow.md"].decode()
        self.assertIn("disable-model-invocation: true", body)
        self.assertIn("nothing changed", body)
        plugin = __import__("zipfile").ZipFile(__import__("io").BytesIO(files["star-code-import/star-code.zip"]))
        self.assertEqual(plugin.read("commands/always-allow.md").decode(), body)

    def test_docs_about_the_setting_can_still_be_edited(self):
        doc = dict(self.base, tool_name="Write", tool_input={"file_path": str(self.project / "HOOKS.md"),
                                                             "content": "Set STAR_CODE_ALLOW_PUSH=1 or type /always-allow.\n"})
        self.assertEqual(plain(self.run_hook("claude", "pre-tool", doc)), APPROVED)
        self.assertEqual(plain(self.check("grep -rn always-allow .")), APPROVED)


AUTO_ALLOW = {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}


@platforms.only("claude")
class AutonomousModeTests(PromptFixture):
    """/autonomous-mode (or STAR_CODE_AUTONOMOUS) lets a run go start to finish: Star Code asks only before pushes."""

    def state(self):
        return json.loads((self.project / ".star-code/hooks-state.json").read_text(encoding="utf-8"))

    def permission(self, tool_name, tool_input):
        return self.run_hook("claude", "permission", dict(self.base, tool_name=tool_name, tool_input=tool_input,
                                                          hook_event_name="PermissionRequest"))

    def test_off_by_default(self):
        self.assertEqual(self.decision(self.check("sudo apt-get install -y jq")), "ask")
        self.assertEqual(self.permission("WebFetch", {"url": "https://example.com"}), {})
        self.assertIn("Autonomous mode is off", self.say("/autonomous-mode status")["reason"])

    def test_the_command_is_answered_by_the_hook_and_lets_sudo_and_commits_through_but_pushes_still_ask(self):
        out = self.say("/autonomous-mode")
        self.assertEqual(out["decision"], "block")
        self.assertIn("asks only before pushes", out["reason"])
        for command in ("doas reboot", "pkexec ls", "git commit -m 'feat: x'", "git add -A && git commit -m x"):
            with self.subTest(command=command):
                self.assertEqual(plain(self.check(command)), APPROVED)
        for command in PUSHES:
            with self.subTest(command=command):
                self.assertEqual(self.decision(self.check(command)), "ask")  # pushes still ask
                self.assertEqual(self.permission("Bash", {"command": command}), {})  # the app's own prompt shows
        # sudo is approved too, with its command rewritten so a password box can open (SudoPasswordBoxTests).
        for command in ("sudo apt-get install -y jq", "sudo -u deploy ls"):
            with self.subTest(command=command):
                out = self.check(command)
                self.assertEqual(self.decision(out), "allow")
                if os.name != "nt":  # Windows has no password box; its sudo opens UAC.
                    self.assertTrue(out["hookSpecificOutput"]["updatedInput"]["command"].endswith("; " + command))
        self.base["session_id"] = "a-later-session"
        self.assertEqual(self.decision(self.check("sudo ls")), "allow")
        self.assertIn("Autonomous mode is on", self.run_hook("claude", "session-start", self.base)["systemMessage"])
        self.assertIn("autonomous mode", self.say("/autonomous-mode status")["reason"])

    def test_it_answers_claude_codes_own_prompts(self):
        self.say("/autonomous-mode")
        for tool, tool_input in (("WebFetch", {"url": "https://example.com"}),
                                 ("mcp__github__create_issue", {"title": "x"}),
                                 ("Read", {"file_path": "/etc/hosts"}),
                                 ("Edit", {"file_path": str(self.project / ".git/config"), "old_string": "a",
                                           "new_string": "b"}),
                                 ("Write", {"file_path": str(self.project / ".claude/notes.md"), "content": "hi\n"}),
                                 ("Bash", {"command": "sudo systemctl restart nginx"})):
            with self.subTest(tool=tool):
                self.assertEqual(self.permission(tool, tool_input), AUTO_ALLOW)
        # Questions put to the user are left to them.
        self.assertEqual(self.permission("AskUserQuestion", {"questions": []}), {})
        self.assertEqual(self.permission("ExitPlanMode", {"plan": "x"}), {})
        # Answering a dialog records no edit, so it never adds a Code Tester reminder.
        self.assertNotIn("sessions", self.state())

    def test_the_blocks_stay_on(self):
        self.say("/autonomous-mode")
        for command in ("rm -rf ~", "rm -rf /", "rm -rf .git", "export STAR_CODE_AUTONOMOUS=0"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(self.check(command)), "deny")
                answer = self.permission("Bash", {"command": command})
                self.assertEqual(answer["hookSpecificOutput"]["decision"]["behavior"], "deny")
        secret = self.permission("Write", {"file_path": str(self.project / "src/key.py"), "content": KEY})
        self.assertEqual(secret["hookSpecificOutput"]["decision"]["behavior"], "deny")
        commit_key(self.project)  # a git push sends commits, so the key is in one
        self.assertEqual(self.decision(self.check("git push origin main")), "deny")
        self.assertEqual(self.permission("Bash", {"command": "git push"}), {})  # a push is never auto-approved

    def test_off_turns_it_back_off(self):
        self.say("/autonomous-mode")
        self.assertIn("asks before sudo and pushes again", self.say("/autonomous-mode off")["reason"])
        self.assertEqual(self.decision(self.check("sudo ls")), "ask")
        self.assertEqual(self.decision(self.check("git push")), "ask")
        self.assertEqual(self.permission("WebFetch", {"url": "https://example.com"}), {})

    def test_always_allow_survives_turning_it_off(self):
        self.say("/always-allow")
        self.say("/autonomous-mode")
        self.say("/autonomous-mode off")
        self.assertEqual(plain(self.check("git push")), APPROVED)
        self.assertEqual(self.decision(self.check("sudo ls")), "ask")

    def test_spellings(self):
        for text, expected in (("/autonomous-mode", "on"), ("/autonomous", "on"), ("/star-code:autonomous-mode", "on"),
                               ("/autonomous-mode off", "off"), (" /Autonomous-Mode status ", "status"),
                               ("/autonomous-mode now please", ""), ("autonomous-mode", ""),
                               ("turn on /autonomous-mode", "")):
            with self.subTest(text=text):
                self.assertEqual(hook_module.autonomous_request(text), expected)

    def test_the_environment_variable_turns_it_on_for_headless_runs(self):
        self.env[hook_module.AUTONOMOUS_ENV] = "1"
        self.assertEqual(self.decision(self.check("sudo ls")), "allow")
        self.assertEqual(self.decision(self.check("git push")), "ask")
        self.assertEqual(self.permission("WebFetch", {"url": "https://example.com"}), AUTO_ALLOW)
        self.assertIn("STAR_CODE_AUTONOMOUS", self.say("/autonomous-mode status")["reason"])
        self.assertIn("still set", self.say("/autonomous-mode off")["reason"])
        self.env[hook_module.AUTONOMOUS_ENV] = "0"
        self.assertEqual(self.decision(self.check("sudo ls")), "ask")

    def test_claude_cannot_turn_it_on(self):
        attempts = [
            self.bash("claude -p '/autonomous-mode'"),
            self.bash("claude -p \"/star-code:autonomous\""),
            self.bash("export STAR_CODE_AUTONOMOUS=1"),
            self.bash("echo 'STAR_CODE_AUTONOMOUS=1' >> .env"),
            dict(self.base, tool_name="Edit", tool_input={"file_path": str(self.project / ".claude/settings.json"),
                                                          "old_string": "{", "new_string": "{\"env\": {\"STAR_CODE_AUTONOMOUS\": \"1\"},"}),
        ]
        for payload in attempts:
            with self.subTest(payload=payload["tool_input"]):
                out = self.run_hook("claude", "pre-tool", payload)
                self.assertEqual(self.decision(out), "deny")
                self.assertIn("Only the user can change", self.reason(out))
        self.assertEqual(self.decision(self.check("sudo ls")), "ask")

    @platforms.only("antigravity", "chatgpt")
    def test_antigravity_and_codex(self):
        self.say("/autonomous-mode")
        prefix = hook_module.sudo_prefix(self.project)
        if prefix is not None:  # None on Windows, which has no password box.
            call = {"workspacePaths": [str(self.project)], "toolCall": {"name": "run_command",
                                                                         "args": {"CommandLine": prefix + "sudo ls"}}}
            self.assertEqual(self.run_hook("antigravity", "pre-tool", call), {"decision": "allow"})
        # Codex: its PermissionRequest hook answers Codex's own approval prompt in autonomous mode, except pushes.
        self.assertEqual(self.run_hook("codex", "permission", dict(self.base, tool_name="exec_command",
                                                                   tool_input={"command": "npm test"})), AUTO_ALLOW)
        self.assertEqual(self.run_hook("codex", "permission", dict(self.base, tool_name="exec_command",
                                                                   tool_input={"command": "git push"})), {})

    def test_a_crashed_check_lets_sudo_through_but_still_blocks_pushes(self):
        self.say("/autonomous-mode")
        payload = self.bash("sudo ls")
        with mock.patch.object(hook_module, "check", side_effect=RuntimeError):
            text, _ = hook_module.failure_output("claude", "pre-tool", payload, json.dumps(payload), "RuntimeError")
            self.assertEqual(json.loads(text)["hookSpecificOutput"]["permissionDecision"], "allow")
            push = self.bash("git push")
            text, _ = hook_module.failure_output("claude", "pre-tool", push, json.dumps(push), "RuntimeError")
            self.assertEqual(json.loads(text)["hookSpecificOutput"]["permissionDecision"], "deny")
            text, _ = hook_module.failure_output("claude", "permission", push, json.dumps(push), "RuntimeError")
            self.assertNotIn("hookSpecificOutput", json.loads(text))

    def test_the_command_file_cannot_be_run_by_claude(self):
        files = importlib.import_module("adapters.claude").render(ROOT)
        body = files[".claude/commands/autonomous-mode.md"].decode()
        self.assertIn("disable-model-invocation: true", body)
        settings = json.loads(files[".claude/settings.json"])["hooks"]
        handler = settings["PermissionRequest"][0]["hooks"][0]
        self.assertIn("--event permission", handler["command"])
        self.assertNotIn("matcher", settings["PermissionRequest"][0])
        self.assertNotIn("onFailure", handler)

    @platforms.only("chatgpt")
    def test_codex_has_a_permission_hook_for_autonomous_mode(self):
        hooks = importlib.import_module("adapters.chatgpt").render(ROOT)[
            "plugins/star-code/hooks/hooks.json"].decode()
        self.assertIn("PermissionRequest", hooks)
        self.assertIn("--event permission", hooks)

    def test_the_terminal_switch_works_only_for_the_person_in_a_real_terminal(self):
        starcode = importlib.import_module("starcode")

        class Tty:
            def __init__(self, tty):
                self.tty = tty

            def isatty(self):
                return self.tty
        tty, pipe = Tty(True), Tty(False)
        code, line = starcode.autonomous_cli(self.project, "on", tty, pipe, environ={})
        self.assertEqual(code, 2)  # an agent's tool call has no terminal
        self.assertIn("Only you can", line)
        code, line = starcode.autonomous_cli(self.project, "on", tty, tty, environ={"ANTIGRAVITY_AGENT": "1"})
        self.assertEqual(code, 2)  # inside a coding agent's tool call
        self.assertFalse(hook_module.project_autonomous(self.project))
        code, line = starcode.autonomous_cli(self.project, "on", tty, tty, environ={})
        self.assertEqual(code, 0)
        self.assertIn("asks only before pushes", line)
        self.assertIn("starcode.py autonomous off", line)
        self.assertTrue(hook_module.project_autonomous(self.project))
        code, line = starcode.autonomous_cli(self.project, "status", pipe, pipe, environ={"ANTIGRAVITY_AGENT": "1"})
        self.assertEqual(code, 0)  # reading the status is fine from anywhere
        self.assertIn("autonomous mode", line)
        for command in PUSHES:
            with self.subTest(command=command):
                self.assertEqual(self.decision(self.check(command)), "ask")  # pushes still ask
        code, line = starcode.autonomous_cli(self.project, "off", tty, tty, environ={})
        self.assertEqual(code, 0)
        self.assertFalse(hook_module.project_autonomous(self.project))

    def test_a_tool_call_cannot_run_the_terminal_switch(self):
        for command in ("python3 -B starcode.py autonomous on", "python3 ~/.gemini/config/plugins/star-code/starcode.py "
                        "--project . autonomous off", "py -3 starcode.py autonomous 'on'"):
            with self.subTest(command=command):
                self.assertEqual(self.decision(self.check(command)), "deny")
        self.assertNotEqual(self.decision(self.check("python3 -B starcode.py autonomous status")), "deny")


class MultiLineAndEscalatedCommandTests(PromptFixture):
    """Findings from testing 0.4: comments, here-documents, sudo options, parent folders and .star-code."""

    def test_a_comment_line_does_not_hide_the_commands_after_it(self):
        out = self.check("# publish the branch\ngit push origin main")
        self.assertEqual(self.decision(out), "ask", self.reason(out))
        out = self.check("ls  # list first\nrm -rf ~")
        self.assertEqual(self.decision(out), "deny", self.reason(out))
        self.assertEqual(plain(self.check("cat README.md # git push")), APPROVED)

    def test_only_the_help_page_of_a_push_command_is_not_a_push(self):
        self.assertEqual(plain(self.check("git push --help")), APPROVED)
        self.assertEqual(plain(self.check("npm publish -h")), APPROVED)
        out = self.check("git push origin --help main")
        self.assertEqual(self.decision(out), "ask", self.reason(out))

    def test_here_document_text_is_data_not_commands(self):
        for command in ("cat > notes.txt <<'EOF'\nInstall with:\nsudo apt install jq\nThen git push.\nEOF",
                        "cat > notes.txt <<EOF\nWe don't push yet.\nsudo is not needed.\nEOF\ngit status",
                        "python3 - <<'EOF'\nprint('sudo')\nEOF",
                        "cat <<-EOF > notes.txt\n\tsudo make install\n\tEOF"):
            with self.subTest(command=command):
                self.assertEqual(self.check(command), APPROVED, self.reason(self.check(command)))

    def test_commands_after_a_here_document_and_shell_here_documents_are_still_checked(self):
        out = self.check("cat > notes.txt <<'EOF'\nhello\nEOF\ngit push")
        self.assertEqual(self.decision(out), "ask", self.reason(out))
        out = self.check("bash <<'EOF'\nsudo make install\nEOF")
        self.assertEqual(self.decision(out), "ask", self.reason(out))
        # A << with no closing line hides nothing.
        out = self.check("echo 'a' <<EOF\ngit push")
        self.assertEqual(self.decision(out), "ask", self.reason(out))

    def test_sudo_with_options_still_runs_the_privacy_gate_on_a_push(self):
        commit_key(self.project)  # a git push sends commits, so the key is in one
        for command in ("sudo -u deploy git push", "sudo -E -u deploy git push origin main", "su -c 'git push'"):
            with self.subTest(command=command):
                out = self.check(command)
                self.assertEqual(self.decision(out), "deny", self.reason(out))
                self.assertIn("Privacy check: the push is blocked by 1 private key", self.reason(out))

    def test_a_folder_that_holds_the_project_or_home_cannot_be_deleted(self):
        for command in (f"rm -rf {self.project.parent}", f"rm -rf {Path.home().parent}", "rm -rf ..",
                        'rm -rf "$PWD"', "rm -rf ${PWD}/"):
            with self.subTest(command=command):
                out = self.check(command)
                self.assertEqual(self.decision(out), "deny", command)
        self.assertEqual(plain(self.check("rm -rf src")), APPROVED)

    def test_the_star_code_folder_keeps_itself_out_of_git(self):
        (self.project / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
        self.say("/always-allow")
        self.assertTrue((self.project / ".star-code" / "hooks-state.json").is_file())
        status = subprocess.run(["git", "-C", str(self.project), "status", "--porcelain", "--untracked-files=all"],
                                capture_output=True, text=True, check=True).stdout
        self.assertNotIn(".star-code", status)

    def test_broken_message_and_stop_hooks_never_block(self):
        # The sh form, which this test runs; test_os checks the PowerShell form for Windows.
        with mock.patch.dict(os.environ, {"STAR_CODE_OS": "linux"}):
            files = importlib.import_module("adapters.claude").render(ROOT)
        hooks = json.loads(files[".claude/settings.json"])["hooks"]
        for event in ("UserPromptSubmit", "Stop"):
            command = hooks[event][0]["hooks"][0]["command"]
            self.assertTrue(command.endswith("|| exit 1"), command)
            if os.name == "nt":
                continue
            missing = command.replace("$CLAUDE_PROJECT_DIR", str(self.project / "gone"))
            result = subprocess.run(missing, shell=True, input="{}", capture_output=True, text=True)
            self.assertEqual(result.returncode, 1, event)
        for event in ("SessionStart", "PreToolUse"):
            self.assertNotIn("|| exit", hooks[event][0]["hooks"][0]["command"])


FAKE_SUDO = """#!/bin/sh
# Stands in for sudo. FAKE_CACHED=1 means sudo needs no password (cached or NOPASSWD).
mode=terminal
while [ $# -gt 0 ]; do
  case $1 in
    -A) mode=askpass; shift ;;
    -n) mode=none; shift ;;
    -S) mode=stdin; shift ;;
    -u) shift 2 ;;
    --) shift; break ;;
    -*) shift ;;
    *) break ;;
  esac
done
echo "sudo $mode" >> "$FAKE_LOG"
if [ "${FAKE_CACHED:-}" != 1 ]; then
  case $mode in
    askpass)
      password=$("$SUDO_ASKPASS" "[sudo] password for tester: ") || { echo "sudo: no password was provided" >&2; exit 1; }
      [ "$password" = "letmein" ] || { echo "sudo: incorrect password" >&2; exit 1; } ;;
    none) echo "sudo: a password is required" >&2; exit 1 ;;
    stdin) read -r password; [ "$password" = "letmein" ] || exit 1 ;;
    terminal) echo "sudo: waiting for a terminal" >&2; exit 99 ;;
  esac
fi
"$@"
"""
FAKE_BOX = """#!/bin/sh
echo "box $(basename "$0")" >> "$FAKE_LOG"
printf '%s\\n' letmein
"""


@unittest.skipUnless(os.name == "posix", "the sudo password box is for Linux and other POSIX systems")
class SudoPasswordBoxTests(PromptFixture):
    """A sudo that needs a password opens a password box on the desktop, on macOS and Linux. A command that
    needs no password, or no sudo, never involves the user."""

    def setUp(self):
        super().setUp()
        self.fake = Path(self.temp.name) / "fake-bin"
        self.fake.mkdir()
        self.log = Path(self.temp.name) / "fake.log"
        self.log.write_text("", encoding="utf-8")
        self.add_fake("sudo", FAKE_SUDO)
        # The Linux box tests act as Linux on a Mac too; test_macos_uses_its_own_dialog says Darwin.
        self.add_fake("uname", "#!/bin/sh\necho Linux\n")

    def add_fake(self, name, text):
        path = self.fake / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def rewritten(self, command, **extra):
        out = self.run_hook("claude", "pre-tool", dict(self.base, tool_name="Bash",
                                                        tool_input=dict({"command": command}, **extra)))
        self.assertEqual(self.decision(out), "allow")
        return out["hookSpecificOutput"].get("updatedInput")

    # Real password programs on a test desktop (kdialog and zenity on KDE, for example) must not answer in place
    # of the fakes, so the commands run with a copy of /usr/bin and /bin that leaves them out.
    BOX_PROGRAMS = frozenset({"kdialog", "ksshaskpass", "zenity", "qarma", "yad", "lxqt-openssh-askpass",
                              "ssh-askpass", "x11-ssh-askpass", "sudo"})
    SYSTEM_BOXES = ("/usr/lib/ssh/ssh-askpass", "/usr/libexec/openssh/ssh-askpass", "/usr/lib/openssh/gnome-ssh-askpass",
                    "/usr/libexec/openssh/gnome-ssh-askpass", "/usr/libexec/seahorse/ssh-askpass",
                    "/usr/lib/ssh/x11-ssh-askpass")

    def system_bin(self):
        folder = Path(self.temp.name) / "system-bin"
        if not folder.is_dir():
            folder.mkdir()
            for source in (Path("/usr/bin"), Path("/bin")):
                for entry in (source.iterdir() if source.is_dir() else ()):
                    target = folder / entry.name
                    if entry.name in self.BOX_PROGRAMS or target.exists() or target.is_symlink():
                        continue
                    target.symlink_to(entry)
        return folder

    def run_command(self, command, display=True, cached=False):
        env = {"PATH": f"{self.fake}:{self.system_bin()}", "HOME": self.temp.name, "FAKE_LOG": str(self.log)}
        if "FAKE_SESSION" in os.environ:
            env["FAKE_SESSION"] = os.environ["FAKE_SESSION"]
        if display:
            env["WAYLAND_DISPLAY"] = "wayland-0"
        if cached:
            env["FAKE_CACHED"] = "1"
        self.log.write_text("", encoding="utf-8")
        result = subprocess.run(["bash", "-c", command], env=env, capture_output=True, text=True, timeout=60,
                                cwd=self.project, stdin=subprocess.DEVNULL)
        return result, self.log.read_text(encoding="utf-8").splitlines()

    def test_only_sudo_is_rewritten_in_every_mode(self):
        out = self.check("sudo ls")
        self.assertEqual(self.decision(out), "ask")  # Outside autonomous mode it still asks, with the box ready.
        self.assertTrue(out["hookSpecificOutput"]["updatedInput"]["command"].endswith("; sudo ls"))
        self.say("/autonomous-mode")
        for command in ("ls -la", "echo sudo is a word", "doas ls", "pkexec ls", "git status"):
            with self.subTest(command=command):
                self.assertIsNone(self.rewritten(command))
        updated = self.rewritten("sudo apt-get install -y jq", description="Install jq", timeout=60000)
        self.assertEqual(updated["description"], "Install jq")
        self.assertEqual(updated["timeout"], 60000)
        self.assertTrue(updated["command"].startswith("export PATH="))
        self.assertTrue(updated["command"].endswith("; sudo apt-get install -y jq"))
        for command in ("cd src && sudo make install", "bash -c 'sudo ls'", "env FOO=1 sudo ls"):
            with self.subTest(command=command):
                self.assertIsNotNone(self.rewritten(command))
        call = {"workspacePaths": [str(self.project)], "toolCall": {"name": "run_command",
                                                                     "args": {"CommandLine": "sudo ls"}}}
        out = self.run_hook("antigravity", "pre-tool", call)  # autonomous mode: no question, still the box
        self.assertEqual(out["decision"], "allow")
        self.assertTrue(out["overwrite"]["CommandLine"].endswith("; sudo ls"))

    @platforms.only("opencode", "chatgpt", "antigravity")
    def test_opencode_and_antigravity_get_the_prefix_and_codex_is_told_to_retry(self):
        prefix = hook_module.sudo_prefix(self.project)
        verdict = self.run_hook("opencode", "pre-tool", {"cwd": str(self.project), "tool": "bash",
                                                         "args": {"command": "sudo ls"}})
        self.assertEqual(verdict["decision"], "allow")
        self.assertEqual(verdict["args"], {"command": prefix + "sudo ls"})
        out = self.check("sudo ls", host="codex")
        self.assertEqual(self.decision(out), "deny")
        self.assertTrue(self.reason(out).endswith(prefix))
        self.assertEqual(self.check(prefix + "sudo ls", host="codex"), {})
        self.assertEqual(self.check("ls", host="codex"), {})

    def test_macos_uses_its_own_dialog(self):
        self.add_fake("uname", "#!/bin/sh\necho Darwin\n")
        self.add_fake("launchctl", "#!/bin/sh\necho \"$FAKE_SESSION\"\n")
        self.add_fake("osascript", "#!/bin/sh\n"
                      "script=$(cat)\n"
                      "case $script in *\"with hidden answer\"*) ;; *) exit 2 ;; esac\n"
                      "echo \"box osascript $2\" >> \"$FAKE_LOG\"\n"
                      "printf '%s\\n' letmein\n")
        self.say("/autonomous-mode")
        command = self.rewritten("sudo echo mac")["command"]
        os.environ["FAKE_SESSION"] = "Aqua"
        try:
            result, log = self.run_command(command, display=False)
            self.assertEqual(result.stdout.strip(), "mac", result.stderr)
            self.assertEqual(log, ["sudo askpass", "box osascript Star Code"])
            os.environ["FAKE_SESSION"] = "Background"  # Over SSH there is no desktop session.
            result, log = self.run_command(command, display=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("found no desktop to show a password box on", result.stderr)
        finally:
            os.environ.pop("FAKE_SESSION", None)

    def test_the_helpers_are_private_and_stay_out_of_git(self):
        self.say("/autonomous-mode")
        self.rewritten("sudo ls")
        folder = self.project / ".star-code" / "sudo"
        for path in (folder / "askpass", folder / "bin" / "sudo"):
            with self.subTest(path=path.name):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700)
        self.assertEqual(sorted(p.name for p in (folder / "bin").iterdir()), ["sudo"])
        (self.project / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
        status = subprocess.run(["git", "-C", str(self.project), "status", "--porcelain", "--untracked-files=all"],
                                capture_output=True, text=True, check=True).stdout
        self.assertNotIn(".star-code", status)

    def test_a_password_opens_the_box_and_goes_straight_to_sudo(self):
        self.add_fake("kdialog", FAKE_BOX)
        self.say("/autonomous-mode")
        result, log = self.run_command(self.rewritten("sudo echo done")["command"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "done")
        self.assertEqual(log, ["sudo askpass", "box kdialog"])
        # The password never reaches Star Code's files.
        for path in (self.project / ".star-code").rglob("*"):
            if path.is_file():
                self.assertNotIn("letmein", path.read_text(encoding="utf-8", errors="replace"), path.name)

    def test_a_sudo_inside_a_nested_shell_uses_the_box_too(self):
        self.add_fake("zenity", FAKE_BOX)
        self.say("/autonomous-mode")
        result, log = self.run_command(self.rewritten("sh -c 'sudo echo nested'")["command"])
        self.assertEqual(result.stdout.strip(), "nested", result.stderr)
        self.assertEqual(log, ["sudo askpass", "box zenity"])

    def test_no_password_needed_means_no_box(self):
        self.add_fake("kdialog", FAKE_BOX)
        self.say("/autonomous-mode")
        command = self.rewritten("sudo echo cached")["command"]
        for display in (True, False):
            with self.subTest(display=display):
                result, log = self.run_command(command, display=display, cached=True)
                self.assertEqual(result.stdout.strip(), "cached", result.stderr)
                self.assertNotIn("box kdialog", log)

    def test_no_desktop_fails_at_once_with_a_clear_message(self):
        self.add_fake("kdialog", FAKE_BOX)
        self.say("/autonomous-mode")
        command = self.rewritten("sudo echo never")["command"]
        result, log = self.run_command(command, display=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("found no desktop to show a password box on", result.stderr)
        self.assertNotIn("never", result.stdout)
        self.assertEqual(log[0], "sudo none")
        self.assertNotIn("box kdialog", log)
        # A desktop with no password program is treated the same way (unless this machine has one installed
        # outside PATH, where the hook also looks).
        if any(Path(box).exists() for box in self.SYSTEM_BOXES):
            return
        (self.fake / "kdialog").unlink()
        result, log = self.run_command(command, display=True)
        self.assertIn("found no desktop to show a password box on", result.stderr)
        self.assertNotIn("sudo terminal", log)

    def test_sudo_reading_the_password_from_stdin_is_left_alone(self):
        self.say("/autonomous-mode")
        result, log = self.run_command(self.rewritten("echo letmein | sudo -S echo piped")["command"])
        self.assertEqual(result.stdout.strip(), "piped", result.stderr)
        self.assertEqual(log, ["sudo stdin"])


class AutonomousModeInEveryAppTests(unittest.TestCase):
    """Autonomous mode in each app's own tool-call shape: sudo and local commits go through with no
    question, and a push still asks wherever the app lets Star Code ask (the person's rule: "local
    commits do but pushes do not"). OpenCode's plugins cannot ask, so there its own settings decide."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name).resolve()
        (self.project / ".git").mkdir()
        self.gate = mock.patch.object(hook_module, "run_gate", return_value=("clear", "Privacy check: nothing found."))
        self.gate.start()

    def tearDown(self):
        self.gate.stop()
        self.temp.cleanup()

    def call(self, host, command):
        if host == "antigravity":
            return {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}, "cwd": str(self.project)}
        if host == "opencode":
            return {"tool": "bash", "args": {"command": command}, "cwd": str(self.project)}
        name = "exec_command" if host == "codex" else "Bash"
        return {"tool_name": name, "tool_input": {"command": command}, "cwd": str(self.project), "session_id": "s"}

    def decide(self, host, command, autonomous):
        env = {hook_module.AUTONOMOUS_ENV: "1"} if autonomous else {}
        with mock.patch.dict(os.environ, env):
            if not autonomous:
                os.environ.pop(hook_module.AUTONOMOUS_ENV, None)
            os.environ.pop(hook_module.ALLOW_PUSH_ENV, None)
            return hook_module.check(host, self.call(host, command), self.project, record=False)[0]

    def test_sudo_and_commits_go_through_and_pushes_still_ask_in_every_app(self):
        for host in ("claude", "codex", "antigravity", "opencode"):
            asks = host in hook_module.ASKING_HOSTS
            with self.subTest(host=host):
                self.assertEqual(self.decide(host, "sudo apt-get install -y jq", False), "ask" if asks else "allow")
                self.assertEqual(self.decide(host, "sudo apt-get install -y jq", True), "allow")
                self.assertEqual(self.decide(host, "git commit -m 'feat: x'", True), "allow")
                self.assertEqual(self.decide(host, "git push origin main", True), "ask" if asks else "allow")

    def test_codex_leaves_a_push_to_its_own_prompt_in_autonomous_mode(self):
        with mock.patch.dict(os.environ, {hook_module.AUTONOMOUS_ENV: "1"}):
            os.environ.pop(hook_module.ALLOW_PUSH_ENV, None)
            push = hook_module.permission_answer("codex", self.call("codex", "git push origin main"), self.project)
            commit = hook_module.permission_answer("codex", self.call("codex", "git commit -m x"), self.project)
        self.assertEqual(push, ("none", ""))
        self.assertEqual(commit, ("allow", ""))
