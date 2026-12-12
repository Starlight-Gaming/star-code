"""API_MAP.md and CODE_MAP.md account for everything Star Code ships.

The two maps are read together. A test fails when one of these is missing from them:

- a top-level starcode.py command, a workflow, trash or audit action, a privacy subcommand or a
  privacy terms action (all read from the command-line parser, so a new one fails until it is mapped);
- a hook event the hook engine handles, a host it answers, and each host's own name for an event
  (read from shared/hooks.py and the adapters' hook files);
- a module in shared/ or adapters/, a Python file at the root, or a guide at the root listed in
  package-files.json.

It also fails when a path the maps write in backticks does not exist on disk, the same check
starcode.py map-index makes.
"""

import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import starcode  # noqa: E402
from adapters import antigravity as antigravity_adapter  # noqa: E402
from adapters import common as adapter_common  # noqa: E402
from shared import efficiency  # noqa: E402
from shared import hooks  # noqa: E402

MAPS = ("API_MAP.md", "CODE_MAP.md")


def map_text() -> str:
    return "\n".join((ROOT / name).read_text(encoding="utf-8") for name in MAPS)


def code_spans(text: str) -> list[str]:
    """Every piece of text written in backticks."""
    return re.findall(r"`([^`\n]+)`", text)


def word(name: str) -> str:
    """A pattern for name as a whole word, where letters, digits, _ and - count as part of a word."""
    return rf"(?<![\w-]){re.escape(name)}(?![\w-])"


def subcommands(parser) -> dict:
    """The subcommand parsers of one argparse parser, by name (empty when it has none)."""
    for action in parser._actions:
        if isinstance(getattr(action, "choices", None), dict):
            return dict(action.choices)
    return {}


def positional_choices(parser, dest: str) -> tuple:
    return tuple(next(a for a in parser._actions if a.dest == dest).choices)


class MapCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = map_text()
        cls.spans = code_spans(cls.text)
        cls.commands = subcommands(starcode.parser_for(starcode.command_registry()))

    def assert_in_code(self, name, pattern=None, what="name"):
        found = any(re.search(pattern or word(name), span) for span in self.spans)
        self.assertTrue(found, f"{what} {name!r} is not named in backticks in API_MAP.md or CODE_MAP.md")

    def assert_named(self, name, what="file"):
        pattern = rf"(?<![\w/.-]){re.escape(name)}(?![\w-])"
        self.assertRegex(self.text, pattern, f"{what} {name} is not named in API_MAP.md or CODE_MAP.md")

    def test_every_top_level_command_is_mapped(self):
        self.assertGreater(len(self.commands), 10)
        registry = json.loads((ROOT / "shared/commands.json").read_text(encoding="utf-8"))["commands"]
        self.assertLessEqual(set(registry), set(self.commands))
        for name in sorted(self.commands):
            self.assert_in_code(name, what="starcode.py command")

    def test_every_workflow_trash_and_audit_action_is_mapped(self):
        for parent in ("workflow", "trash"):
            actions = subcommands(self.commands[parent])
            self.assertTrue(actions, parent)
            for name in sorted(actions):
                self.assert_in_code(name, what=f"{parent} action")
        for name in positional_choices(self.commands["audit"], "target"):
            self.assert_in_code(name, what="audit target")

    def test_every_privacy_subcommand_and_terms_action_is_mapped(self):
        privacy = subcommands(self.commands["privacy"])
        self.assertTrue({"status", "test", "terms", "remove-terms", "gate"} <= set(privacy))
        for name in sorted(privacy):
            self.assert_in_code(name, rf"\bprivacy\s+{re.escape(name)}(?![\w-])", "privacy subcommand")
        actions = positional_choices(privacy["terms"], "terms_action")
        self.assertTrue(actions)
        for name in actions:
            self.assert_in_code(name, rf"\bprivacy\s+terms\s+{re.escape(name)}(?![\w-])", "privacy terms action")

    def test_every_hook_event_and_host_is_mapped(self):
        self.assertTrue(hooks.EVENTS)
        for name in hooks.EVENTS:
            self.assert_in_code(name, what="hook event")
        for name in hooks.HOSTS:
            self.assert_in_code(name, what="hook host")
        host_names = set(adapter_common.claude_style_hooks("claude", "CLAUDE_PROJECT_DIR", "shared/hooks.py"))
        for blocks in antigravity_adapter.antigravity_hooks().values():
            host_names |= set(blocks)
        self.assertIn("PreToolUse", host_names)
        for name in sorted(host_names):
            self.assert_in_code(name, what="host hook name")

    def test_every_shared_and_adapter_module_is_mapped(self):
        modules = sorted([*ROOT.glob("shared/*.py"), *ROOT.glob("shared/*.json"), *ROOT.glob("adapters/*.py")])
        self.assertGreater(len(modules), 10)
        for path in modules:
            if path.name == "__init__.py":
                continue
            self.assert_named(path.relative_to(ROOT).as_posix(), "module")

    def test_every_root_python_file_and_root_guide_is_mapped(self):
        for path in sorted(ROOT.glob("*.py")):
            self.assert_named(path.name, "root Python file")
        listed = json.loads((ROOT / "package-files.json").read_text(encoding="utf-8"))
        guides = [name for name in listed if "/" not in name and name.endswith(".md")]
        self.assertIn("README.md", guides)
        for name in guides:
            self.assert_named(name, "root guide")

    def test_paths_written_in_the_maps_exist(self):
        index = efficiency.map_index(ROOT, ROOT, verify_paths=True)
        self.assertEqual(index["status"], "ok")
        self.assertEqual(sorted(index["maps_checked"]), sorted(MAPS))
        stale = index["stale_paths"]
        if platforms.RELEASE_PACKAGE:
            # The release ZIP leaves out the repository's site, tools and CI files; every path it ships must exist.
            shipped = set(json.loads((ROOT / "package-files.json").read_text(encoding="utf-8")))
            stale = [path for path in stale if path in shipped or not path.startswith(("docs/", "tools/", ".github/"))]
        self.assertEqual(stale, [], "API_MAP.md or CODE_MAP.md names paths that do not exist")


load_tests = platforms.load_tests


if __name__ == "__main__":
    unittest.main()
