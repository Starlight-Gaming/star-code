import importlib
import io
import json
import re
from pathlib import Path
import tempfile
import unittest
import zipfile

import install
import pack
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)


ROOT = Path(__file__).resolve().parents[1]


class DistributionTests(unittest.TestCase):
    def test_archive_rebuilds_and_rejects_membership_changes(self):
        members = pack.source(ROOT)
        candidate = pack.archive_bytes(members)
        pack.verify(candidate, members)
        self.assertEqual(candidate, pack.archive_bytes(members))
        different = dict(members)
        different["extra.md"] = b"extra"
        with self.assertRaises(ValueError):
            pack.verify(pack.archive_bytes(different), members)
        different.pop("extra.md")
        different["README.md"] += b"changed"
        with self.assertRaises(ValueError):
            pack.verify(pack.archive_bytes(different), members)

    def test_expected_skills_and_references_ship(self):
        members = pack.source(ROOT)
        routes = json.loads(members["shared/commands.json"])
        self.assertEqual(set(routes["commands"]), set(
            "privacy start design structure clean test review bounds explain hygiene compression quality status starcode-pass update upgrade versions".split()
        ))
        self.assertEqual(routes["foundations"], ["code-privacy", "code-bounds", "plain-english"])
        manifest = json.loads(members["plugin.json"])
        self.assertEqual(manifest["version"], routes["version"])
        self.assertNotIn("author", manifest)
        expected = set(routes["commands"].values()) - {"quality", "status", "starcode-pass"}
        self.assertEqual(len(expected), 11)
        self.assertEqual({p.split("/")[1] for p in members if p.startswith("skills/")}, expected)
        for skill in expected:
            with self.subTest(skill=skill):
                entry = members[f"skills/{skill}/SKILL.md"].decode()
                header = entry.split("\n---\n", 1)[0]
                self.assertIn("\nname: " + skill + "\n", header)
                self.assertIn('version: "' + manifest["version"] + '"', header)
                self.assertIn("maturity: \"beta\"", header)
                self.assertIn(f"skills/{skill}/CHANGELOG.md", members)
                for ref in re.findall(r"\]\((references/[^)]+)\)", entry):
                    self.assertIn(f"skills/{skill}/{ref}", members)

    def test_every_adapter_installs_then_removes_its_own_files(self):
        registry = json.loads((ROOT / "adapters/registry.json").read_bytes())["adapters"]
        self.assertEqual(len(registry), len(set(registry)))
        for adapter in (name for name in registry if name in platforms.adapters()):
            with self.subTest(adapter=adapter), tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
                project = Path(tmp)
                sample = project / "count.py"
                sample.write_bytes((ROOT / "examples/count.py").read_bytes())
                renderer = importlib.import_module("adapters." + adapter).render
                files = renderer(ROOT)
                self.assertEqual(files, renderer(ROOT))
                self.assertEqual(install.apply(project, adapter, files, "preview")["summary"], "ready to install")
                self.assertEqual(set(project.iterdir()), {sample})
                self.assertEqual(install.apply(project, adapter, files, "install")["summary"], "installed")
                for name, content in files.items():
                    self.assertEqual((project / name).read_bytes(), content)
                    self.audit_rendered(name, content)
                self.assertEqual(install.apply(project, adapter, files, "install")["summary"], "already installed")
                self.assertEqual(install.apply(project, adapter, files, "uninstall")["summary"], "removed")
                self.assertEqual(set(project.iterdir()), {sample})
                self.assertEqual(sample.read_bytes(), (ROOT / "examples/count.py").read_bytes())

    def audit_rendered(self, name, content):
        pack.inspect_text(name, name.encode(), ())
        if zipfile.is_zipfile(io.BytesIO(content)):
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                self.assertEqual(archive.comment, b"")
                self.assertEqual(len(archive.namelist()), len(set(archive.namelist())))
                for info in archive.infolist():
                    pack.member_name(info.filename)
                    self.assertFalse(info.comment or info.extra)
                    self.audit_rendered(info.filename, archive.read(info))
            return
        content.decode("utf-8")
        pack.inspect_text(name, content, ())
        if name.endswith("plugin.json"):
            manifest = json.loads(content)
            self.assertFalse({"authors", "email", "repository"}.intersection(manifest))
            if "author" in manifest:
                self.assertEqual(manifest["author"], {"name": "Star Code"})

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
