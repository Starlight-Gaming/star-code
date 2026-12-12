import json
from pathlib import Path
import re
import unittest

from adapters.antigravity import PLUGIN, render
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)
PLATFORM = "antigravity"  # this module is this platform's own tests


BUNDLE = Path(__file__).resolve().parents[1]


class AntigravityPluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = render(BUNDLE)
        cls.registry = json.loads((BUNDLE / "shared/commands.json").read_bytes())

    def test_manifest_and_native_skill_discovery_layout(self):
        manifest = json.loads(self.files[f"{PLUGIN}/plugin.json"])
        self.assertEqual(manifest["name"], "star-code")
        self.assertEqual(manifest["version"], self.registry["version"])
        self.assertEqual(manifest["suggestedPrompts"][0], "Start a project")
        self.assertLessEqual(len(manifest["suggestedPrompts"]), 3)
        for key in ("author", "repository", "homepage"):
            self.assertNotIn(key, manifest)
        discovered = {
            path.split("/")[-2] for path in self.files
            if path.startswith(f"{PLUGIN}/skills/") and path.endswith("/SKILL.md")
        }
        canonical = set(self.registry["commands"].values()) - {"quality", "status", "starcode-pass"}
        self.assertEqual(discovered, canonical | {"star-code"})
        for skill in canonical:
            name = f"skills/{skill}/SKILL.md"
            self.assertEqual(self.files[f"{PLUGIN}/{name}"], (BUNDLE / name).read_bytes())

    def test_every_dispatch_target_resolves_in_plugin(self):
        dispatcher = self.files[f"{PLUGIN}/skills/star-code/SKILL.md"].decode()
        targets = dict(re.findall(r"^- `([a-z-]+)` — [^\n]*?`([^`]+)`", dispatcher, re.M))
        self.assertEqual(set(targets), set(self.registry["commands"]))
        for command, target in targets.items():
            owner = self.registry["commands"][command]
            suffix = {
                "quality": "shared/protocol.md",
                "status": "shared/workflow.py",
                "starcode-pass": "shared/protocol.md",
            }.get(owner, f"skills/{owner}/SKILL.md")
            self.assertEqual(target, f"{PLUGIN}/{suffix}")
            self.assertIn(target, self.files)

    def test_startup_rule_is_independent_of_slash_dispatch(self):
        guidance = self.files[f"{PLUGIN}/rules/AGENTS.md"].decode()
        for skill in ("code-privacy", "code-bounds", "plain-english"):
            path = f"{PLUGIN}/skills/{skill}/SKILL.md"
            self.assertIn(f"`{path}`", guidance)
            self.assertIn(path, self.files)
            body = self.files[path].decode().split("\n---\n", 1)[1].strip()
            installed_body = body.replace("(references/", f"({PLUGIN}/skills/{skill}/references/")
            self.assertIn(installed_body, guidance)
        self.assertLess(guidance.index("# Code Privacy"), guidance.index("# Code Bounds"))
        self.assertLess(guidance.index("# Code Bounds"), guidance.index("# Plain English"))
        self.assertIn("ask_question", guidance)
        self.assertIn("choices in chat", guidance)

    def test_first_project_has_a_selectable_platform_and_scoped_profile_route(self):
        rule = self.files[f"{PLUGIN}/rules/AGENTS.md"].decode()
        self.assertIn("Call `ask_question`", rule)
        self.assertIn("is_multi_select", rule)
        self.assertIn(f"{PLUGIN}/starcode.py --project . profile", rule)
        self.assertIn("That's completely okay. We can do this together.", rule)
        dispatcher = self.files[f"{PLUGIN}/skills/star-code/SKILL.md"].decode()
        start_row = next(row for row in dispatcher.splitlines() if row.startswith("- `start`"))
        self.assertIn("first-project instructions", start_row)
        self.assertIn(f"{PLUGIN}/rules/AGENTS.md", dispatcher)

load_tests = platforms.load_tests
