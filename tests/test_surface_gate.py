"""Build-time surface consistency, MIT licensing, startup footprint, and privacy gate tests."""

import importlib
import io
import json
import os
import re
from pathlib import Path
import unittest
from unittest import mock
from zipfile import ZipFile

import pack
import starcode
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)

ROOT = Path(__file__).resolve().parents[1]


class SurfaceGateTests(unittest.TestCase):
    def test_mit_license_ships_in_bundle_and_every_adapter(self):
        license_bytes = (ROOT / "LICENSE").read_bytes()
        self.assertIn(b"MIT License", license_bytes)
        self.assertIn(b"Permission is hereby granted, free of charge", license_bytes)

        members = pack.source(ROOT)
        self.assertIn("LICENSE", members)
        self.assertEqual(members["LICENSE"], license_bytes)
        manifest = json.loads(members["plugin.json"])
        self.assertEqual(manifest.get("license"), "MIT")

        registry = json.loads((ROOT / "adapters/registry.json").read_bytes())["adapters"]
        for adapter in (name for name in registry if name in platforms.adapters()):
            with self.subTest(adapter=adapter):
                files = importlib.import_module("adapters." + adapter).render(ROOT)
                license_paths = [p for p in files if p.endswith("/LICENSE") or p == "LICENSE"]
                self.assertTrue(license_paths, f"Adapter {adapter} must ship LICENSE")
                for lp in license_paths:
                    self.assertEqual(files[lp], license_bytes)
                if adapter == "claude":
                    with ZipFile(io.BytesIO(files["star-code-import/star-code.zip"])) as zf:
                        self.assertEqual(zf.read("LICENSE"), license_bytes)
                        c_manifest = json.loads(zf.read(".claude-plugin/plugin.json"))
                        self.assertEqual(c_manifest.get("license"), "MIT")

    def test_startup_rule_footprints_stay_compact(self):
        budgets = {
            ("antigravity", ".agents/plugins/star-code/rules/AGENTS.md"): 8700,
            ("claude", ".claude/rules/star-code.md"): 8900,
            ("chatgpt", "AGENTS.md"): 10200,
            ("opencode", "AGENTS.md"): 8800,
        }
        for (adapter, target), limit in ((key, value) for key, value in budgets.items() if platforms.runs(key[0])):
            # Rendered as on each system: Windows adds a line about `py -3` and PowerShell.
            for system in ("linux", "mac", "windows"):
                with self.subTest(adapter=adapter, system=system), mock.patch.dict(os.environ, {"STAR_CODE_OS": system}):
                    files = importlib.import_module("adapters." + adapter).render(ROOT)
                    size = len(files[target])
                    # Every app is told to show Star Code's welcome screen and self-test lines word for word.
                    self.assertIn(b"SHOW EXACTLY or has show_first, show the person that text word for word",
                                  files[target])
                    self.assertLessEqual(
                        size, limit,
                        f"{adapter} startup rule {target} is {size} bytes on {system}, exceeding budget {limit} bytes",
                    )

    def test_documented_starcode_subcommands_exist_in_parser(self):
        parser = starcode.parser_for(starcode.command_registry())
        subparsers = next(a for a in parser._actions if hasattr(a, "choices") and isinstance(a.choices, dict))
        valid_commands = set(subparsers.choices)
        wf_parser = subparsers.choices["workflow"]
        wf_sub = next(a for a in wf_parser._actions if hasattr(a, "choices") and isinstance(a.choices, dict))
        valid_wf = set(wf_sub.choices)
        priv_parser = subparsers.choices["privacy"]
        priv_sub = next(a for a in priv_parser._actions if hasattr(a, "choices") and isinstance(a.choices, dict))
        valid_priv = set(priv_sub.choices)
        audit_parser = subparsers.choices["audit"]
        valid_audit = set(next(a for a in audit_parser._actions if a.dest == "target").choices)

        docs = [
            ROOT / "README.md",
            ROOT / "API_MAP.md",
            ROOT / "CODE_MAP.md",
            ROOT / "PRIVACY.md",
            ROOT / "shared/protocol.md",
            *sorted((ROOT / "skills").rglob("*.md")),
            *sorted((ROOT / "adapters").glob("*.md")),
        ]
        cmd_re = re.compile(r"starcode\.py\s+(?:--project\s+\S+\s+)?([a-z][a-z-]*)(?:\s+([a-z][a-z-]*))?")
        for doc in docs:
            text = doc.read_text(encoding="utf-8")
            for match in cmd_re.finditer(text):
                cmd, sub = match.group(1), match.group(2)
                if cmd in {"--help"}:
                    continue
                self.assertIn(cmd, valid_commands, f"Unknown starcode.py command {cmd!r} in {doc.relative_to(ROOT)}")
                if cmd == "workflow" and sub and not sub.startswith(("<", "-")):
                    self.assertIn(sub, valid_wf, f"Unknown workflow subcommand {sub!r} in {doc.relative_to(ROOT)}")
                if cmd == "privacy" and sub and not sub.startswith(("<", "-")):
                    self.assertIn(sub, valid_priv, f"Unknown privacy subcommand {sub!r} in {doc.relative_to(ROOT)}")
                if cmd == "audit" and sub and not sub.startswith(("<", "-")):
                    self.assertIn(sub, valid_audit, f"Unknown audit target {sub!r} in {doc.relative_to(ROOT)}")

    def test_all_skill_markdown_links_resolve_inside_skill(self):
        for skill_md in sorted((ROOT / "skills").glob("*/SKILL.md")):
            text = skill_md.read_text(encoding="utf-8")
            for link in re.findall(r"\]\(([^)#\s]+)\)", text):
                if "://" in link:
                    continue
                target = skill_md.parent / link
                self.assertTrue(target.is_file(), f"Broken link {link!r} in {skill_md.relative_to(ROOT)}")

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
