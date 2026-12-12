import json
from pathlib import Path
import re
import unittest

from adapters import chatgpt
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)
PLATFORM = "chatgpt"  # this module is this platform's own tests


BUNDLE = Path(__file__).resolve().parents[1]


class DesktopPluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = chatgpt.render(BUNDLE)
        cls.catalog = json.loads(cls.files[chatgpt.CATALOG])
        cls.root = cls.catalog["plugins"][0]["source"]["path"].removeprefix("./")

    def test_marketplace_resolves_the_canonical_plugin(self):
        entry, = self.catalog["plugins"]
        self.assertEqual(entry["source"]["source"], "local")
        self.assertEqual(entry["policy"]["installation"], "AVAILABLE")
        manifest = json.loads(self.files[f"{self.root}/plugin.json"])
        canonical = json.loads((BUNDLE / "plugin.json").read_bytes())
        self.assertEqual(entry["name"], canonical["name"])
        for key, value in canonical.items():
            self.assertEqual(manifest[key], value)

    def test_setup_resolves_to_actual_cross_code_skill(self):
        manifest = json.loads(self.files[f"{self.root}/plugin.json"])
        path = manifest["extensions"]["com.openai"]["onboardingSkill"]
        self.assertEqual(path, "./skills/cross-code/SKILL.md")
        self.assertEqual(self.files[f"{self.root}/{path[2:]}"],
                         (BUNDLE / path[2:]).read_bytes())

    def test_starter_prompt_and_ordinary_project_idea_use_native_input(self):
        extension = json.loads(self.files[f"{self.root}/plugin.json"])["extensions"]["com.openai"]
        self.assertEqual(extension["interface"]["defaultPrompt"], ["Start a project with Star Code."])
        startup = self.files["AGENTS.md"].decode().split("When the user names a Star Code command")[0]
        self.assertIn(f"{self.root}/skills/cross-code/SKILL.md", startup)
        self.assertIn("first visible interaction", startup)
        self.assertIn("routine maintenance", startup)
        self.assertIn("Call request_user_input_async", startup)
        self.assertIn("request_user_input if the active mode supports it", startup)
        self.assertIn("Wait for the user's submitted answers", startup)
        self.assertIn("short options as text", startup)
        self.assertIn(f"{self.root}/starcode.py --project . profile", startup)
        self.assertIn("Only after permission to remember", startup)
        self.assertIn("--save", startup)

    def test_project_instructions_resolve_every_route_and_all_three_foundations(self):
        guidance = self.files["AGENTS.md"].decode()
        for foundation in ("code-privacy", "code-bounds", "plain-english"):
            path = f"{self.root}/skills/{foundation}/SKILL.md"
            self.assertIn(f"`{path}`", guidance.split("\n- ")[0])
            canonical = (BUNDLE / f"skills/{foundation}/SKILL.md").read_bytes()
            self.assertEqual(self.files[path], canonical)
            body = canonical.decode().split("\n---\n", 1)[1].strip()
            local_guidance = guidance.replace(f"]({self.root}/skills/{foundation}/references/", "](references/")
            self.assertIn(body, local_guidance)
        self.assertLess(guidance.index("# Code Privacy"), guidance.index("# Code Bounds"))
        self.assertLess(guidance.index("# Code Bounds"), guidance.index("# Plain English"))
        self.assertIn(f"{self.root}/starcode.py --project . start", guidance)
        self.assertIn(f"{self.root}/starcode.py --project . status", guidance)
        routes = dict(re.findall(r"^- `Star Code ([a-z-]+)` → `([^`]+)`$", guidance, re.M))
        registry = json.loads((BUNDLE / "shared/commands.json").read_bytes())
        self.assertEqual(set(routes), set(registry["commands"]))
        for name, owner in registry["commands"].items():
            expected = (
                "shared/protocol.md"
                if owner in {"quality", "status", "starcode-pass"}
                else f"skills/{owner}/SKILL.md"
            )
            self.assertEqual(routes[name], f"{self.root}/{expected}")
            self.assertEqual(self.files[routes[name]], (BUNDLE / expected).read_bytes())

load_tests = platforms.load_tests
