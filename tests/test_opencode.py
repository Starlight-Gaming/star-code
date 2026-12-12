import json
from pathlib import Path
import unittest

from adapters.opencode import render
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)
PLATFORM = "opencode"  # this module is this platform's own tests


class OpenCodeFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = Path(__file__).resolve().parents[1]
        cls.files = render(cls.bundle)
        cls.commands = json.loads((cls.bundle / "shared/commands.json").read_bytes())["commands"]

    def test_native_command_names_and_skill_resolution(self):
        actual = {p for p in self.files if p.startswith(".opencode/commands/")}
        expected = {
            f".opencode/commands/{'starcode-pass.md' if name == 'starcode-pass' else f'star-{name}.md'}"
            for name in self.commands
        }
        self.assertEqual(actual, expected)
        for command, skill in self.commands.items():
            with self.subTest(command=command):
                cmd_file = "starcode-pass.md" if command == "starcode-pass" else f"star-{command}.md"
                body = self.files[f".opencode/commands/{cmd_file}"].decode()
                self.assertEqual(body.count("$ARGUMENTS"), 1)
                self.assertNotIn("!`", body)
                if command in {"quality", "status", "starcode-pass"}:
                    resource = "starcode.py" if command == "status" else "shared/protocol.md"
                    self.assertIn(f".opencode/{resource}", body)
                    self.assertIn(f".opencode/{resource}", self.files)
                else:
                    self.assertIn(f"load {skill}.", body)
                    path = f"skills/{skill}/SKILL.md"
                    self.assertEqual(self.files[f".opencode/{path}"], (self.bundle / path).read_bytes())

    def test_startup_is_independent_of_commands(self):
        startup = self.files["AGENTS.md"].decode()
        for skill in ["code-privacy", "code-bounds", "plain-english"]:
            path = f".opencode/skills/{skill}/SKILL.md"
            self.assertIn(path, startup)
            body = self.files[path].decode().split("\n---\n", 1)[1].strip()
            installed_body = body.replace("](references/", f"](.opencode/skills/{skill}/references/")
            self.assertIn(installed_body, startup)
        self.assertLess(startup.index("# Code Privacy"), startup.index("# Code Bounds"))
        self.assertLess(startup.index("# Code Bounds"), startup.index("# Plain English"))
        self.assertIn(".opencode/starcode.py --project . start", startup)
        self.assertIn("ordinary", startup)
        self.assertNotIn(".opencode/opencode.json", self.files)
        self.assertNotIn("opencode.json", self.files)

    def test_onboarding_form_and_text_are_available_in_prompt(self):
        command = self.files[".opencode/commands/star-start.md"].decode()
        self.assertIn("description: Start a project with Star Code", command.split("---", 2)[1])
        for source in (command, self.files["AGENTS.md"].decode()):
            with self.subTest(source="command" if source == command else "startup"):
                self.assertIn("Call the question tool", source)
                self.assertIn("A dismissed form leaves those choices open", source)
                self.assertIn("short options as text", source)
                self.assertIn("first visible interaction", source)
                self.assertIn("routine maintenance", source)
                self.assertIn("That's completely okay. We can do this together.", source)
                self.assertIn(".opencode/starcode.py --project . profile", source)
                self.assertIn("Only after permission to remember", source)
                self.assertIn("--save", source)

load_tests = platforms.load_tests
