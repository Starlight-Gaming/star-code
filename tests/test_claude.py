import io
import json
import os
from pathlib import Path
import unittest
from zipfile import ZipFile

from adapters.claude import render
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)
PLATFORM = "claude"  # this module is this platform's own tests


class ClaudeAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.files = render(cls.root)
        cls.registry = json.loads((cls.root / "shared/commands.json").read_text())

    def test_upload_archive_matches_project_skills_and_routes(self):
        with ZipFile(io.BytesIO(self.files["star-code-import/star-code.zip"])) as archive:
            self.assertIsNone(archive.testzip())
            manifest = json.loads(archive.read(".claude-plugin/plugin.json"))
            self.assertEqual(manifest["name"], "star-code")
            self.assertEqual(manifest["author"], {"name": "Star Code"})
            self.assertEqual(archive.read("PROJECT-INSTRUCTIONS.txt"),
                             self.files["star-code-import/project-instructions.txt"])
            self.assertEqual(manifest["version"], self.registry["version"])
            for name, skill in self.registry["commands"].items():
                command = archive.read(f"commands/{name}.md")
                self.assertIn("star-code:code-privacy", command.decode())
                self.assertIn("star-code:code-bounds", command.decode())
                local_cmd = "starcode-pass.md" if name == "starcode-pass" else f"star-{name}.md"
                self.assertIn(f".claude/commands/{local_cmd}", self.files)
                if skill not in ("quality", "status", "starcode-pass"):
                    path = f"skills/{skill}/SKILL.md"
                    self.assertEqual(archive.read(path), (self.root / path).read_bytes())
                    self.assertEqual(archive.read(path), self.files[f".claude/{path}"])
                    self.assertIn(f"star-code:{skill}".encode(), command)
            self.assertFalse(any(key.startswith("bin/") for key in archive.namelist()))
            plugin_hooks = json.loads(archive.read("hooks/hooks.json"))["hooks"]
            self.assertEqual(set(plugin_hooks), {"SessionStart", "UserPromptSubmit", "PreToolUse", "Stop", "PermissionRequest", "SubagentStart"})
            for groups in plugin_hooks.values():
                command = groups[0]["hooks"][0]["command"]
                # Written for this system: sh on macOS and Linux, PowerShell on Windows.
                expected = ('"$env:CLAUDE_PLUGIN_ROOT/shared/hooks.py"' if os.name == "nt"
                            else "${CLAUDE_PLUGIN_ROOT}/shared/hooks.py")
                self.assertIn(expected, command)
            self.assertIn("shared/hooks.py", archive.namelist())
            self.assertEqual(self.files["star-code-import/star-code.zip"],
                             render(self.root)["star-code-import/star-code.zip"])

    def test_standing_rule_points_to_installed_sources_without_path_filters(self):
        rule = self.files[".claude/rules/star-code.md"].decode()
        self.assertFalse(rule.startswith("---"))
        for name in ("code-privacy", "code-bounds", "plain-english"):
            path = f".claude/skills/{name}/SKILL.md"
            self.assertIn(path, rule)
            self.assertIn(path, self.files)
            skill = self.files[path].decode().split("\n---\n", 1)[1]
            first_paragraph = skill.strip().split("\n\n", 2)[1]
            self.assertIn(first_paragraph, rule)
            self.assertIn(first_paragraph, self.files["star-code-import/project-instructions.txt"].decode())
        self.assertLess(rule.index("# Code Privacy"), rule.index("# Code Bounds"))
        self.assertLess(rule.index("# Code Bounds"), rule.index("# Plain English"))

    def test_onboarding_tool_and_start_menu_are_present_in_both_surfaces(self):
        with ZipFile(io.BytesIO(self.files["star-code-import/star-code.zip"])) as archive:
            account_rule = archive.read("PROJECT-INSTRUCTIONS.txt").decode()
            account_start = archive.read("commands/start.md").decode()
        local_rule = self.files[".claude/rules/star-code.md"].decode()
        local_start = self.files[".claude/commands/star-start.md"].decode()
        for rule in (account_rule, local_rule, local_start, account_start):
            self.assertIn("Call `AskUserQuestion`", rule)
            self.assertIn("That's completely okay. We can do this together.", rule)
        for start in (local_start, account_start):
            self.assertTrue(start.startswith("---\ndescription: Start a project"))
            self.assertIn('argument-hint: "[your idea]"', start.split("\n---\n")[0])
        self.assertIn(".claude/starcode.py --project . profile", local_rule)
        self.assertIn("star-code:cross-code", account_rule)
        self.assertNotIn(".claude/starcode.py", account_rule)

    def test_never_coded_welcome_is_bound_to_the_first_native_question(self):
        with ZipFile(io.BytesIO(self.files["star-code-import/star-code.zip"])) as archive:
            account_start = archive.read("commands/start.md")
        prefix = ("That's completely okay. We can do this together. "
                  "You can select code from your project and ask me to explain what it does.")
        for source in (self.files[".claude/rules/star-code.md"],
                       self.files[".claude/commands/star-start.md"],
                       self.files["star-code-import/project-instructions.txt"], account_start):
            instructions = source.decode()
            self.assertIn(f"begin `questions[0].question` with this exact prefix: {prefix}", instructions)
            self.assertIn("Append the first unanswered onboarding question in that same field.", instructions)
            self.assertIn("Show the welcome only once", instructions)

    def test_quality_command_schema_links_resolve_from_the_command_folder(self):
        local = self.files[".claude/commands/star-quality.md"].decode()
        with ZipFile(io.BytesIO(self.files["star-code-import/star-code.zip"])) as archive:
            account = archive.read("commands/quality.md").decode()
            members = set(archive.namelist())
        for schema in ("scope", "evidence", "handoff"):
            name = f"{schema}.schema.json"
            self.assertIn(f"](.claude/shared/{name})", local)
            self.assertIn(f".claude/shared/{name}", self.files)
            self.assertIn(f"](../shared/{name})", account)
            self.assertIn(f"shared/{name}", members)
        for text in (local, account):
            for schema in ("scope", "evidence", "handoff"):
                self.assertNotIn(f"]({schema}.schema.json)", text)

load_tests = platforms.load_tests
