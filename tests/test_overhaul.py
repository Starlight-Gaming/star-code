"""Tests for Phase 1 & Phase 2 foundation fixes, upgrade/merge, workflow CLI, and read-only audits."""

import importlib
import io
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile

import install
import pack
import starcode
from shared.workflow import run as wf_run
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)

ROOT = Path(__file__).resolve().parents[1]


def _run_cli(cwd, *args):
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(cwd), *args],
        cwd=ROOT, capture_output=True, text=True,
    )


class PackCrossPlatformTests(unittest.TestCase):
    def test_verify_separates_logical_content_from_zlib_bytes(self):
        members = pack.source(ROOT)
        # Simulate another OS/zlib runtime by compressing identical members with level 6 instead of 9.
        alt = io.BytesIO()
        with zipfile.ZipFile(alt, "w") as zf:
            for name, data in sorted(members.items()):
                info = zipfile.ZipInfo(name, pack.STAMP)
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                zf.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        alt_bytes = alt.getvalue()
        self.assertNotEqual(alt_bytes, pack.archive_bytes(members))

        # Logical verification passes across compression runtimes.
        pack.verify(alt_bytes, members, strict_repro=False)
        # Strict same-runtime byte reproduction catches the compressor difference.
        with self.assertRaises(ValueError):
            pack.verify(alt_bytes, members, strict_repro=True)

        # Any 1-byte content mutation still fails default logical verification.
        tampered = dict(members)
        tampered["README.md"] = tampered["README.md"] + b" "
        with self.assertRaises(ValueError):
            pack.verify(pack.archive_bytes(tampered), members, strict_repro=False)


class DeferredSignoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="defer-", dir=ROOT / "tests")
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)
        wf_run(self.project, "init", dict(run_id="r1", target="demo", revision="rev-1", source_owner="builder"))

    def apply(self, kind, **fields):
        seq = wf_run(self.project, "status")["sequence"]
        return wf_run(self.project, "apply", dict(kind=kind, expected_sequence=seq, **fields))

    def test_deferred_finding_allows_transparent_signoff_and_reopens_on_new_report(self):
        self.apply("criterion", revision="rev-1", id="c1", expectation="Works.", method="executed", owner="tester", paths=["app.py"])
        self.apply("check", revision="rev-1", id="chk1", criterion="c1", source="executed", outcome="passed",
                   observer="reviewer", procedure="run", observation="ok", limits=[], exit_code=0)
        self.apply("finding", revision="rev-1", cause="minor-perf", report="rep-1", owner="builder",
                   expected="Fast", observed="Slightly slow", impact="Low", severity="low", confidence="medium",
                   paths=["app.py"], criterion="c1", source="executed", observer="reviewer")
        # Open finding still blocks signoff.
        with self.assertRaises(ValueError):
            self.apply("signoff", revision="rev-1", reviewer="reviewer", reviewed=["c1"], statement="Ok")
        # Accepted finding still blocks signoff.
        self.apply("disposition", revision="rev-1", cause="minor-perf", status="accepted", reason="Will schedule.", reviewer="reviewer")
        with self.assertRaises(ValueError):
            self.apply("signoff", revision="rev-1", reviewer="reviewer", reviewed=["c1"], statement="Ok")
        # Deferred finding allows signoff while recording deferred_findings transparently.
        self.apply("disposition", revision="rev-1", cause="minor-perf", status="deferred",
                   reason="Deferred until dataset exceeds 10k rows.", reviewer="reviewer")
        self.apply("signoff", revision="rev-1", reviewer="reviewer", reviewed=["c1"], statement="Signed off with deferral.")
        snap = wf_run(self.project, "status")
        self.assertIn("minor-perf", snap["signoff"]["deferred_findings"])
        self.assertIn("10k rows", snap["signoff"]["deferred_findings"]["minor-perf"]["reason"])

        # A fresh finding report on the same deferred cause reopens it and clears signoff.
        self.apply("finding", revision="rev-1", cause="minor-perf", report="rep-2", owner="builder",
                   expected="Fast", observed="Now hits 12k rows", impact="High", severity="high", confidence="high",
                   paths=["app.py"], criterion="c1", source="executed", observer="reviewer")
        reopened = wf_run(self.project, "status")
        self.assertEqual(reopened["findings"]["minor-perf"]["status"], "open")
        self.assertIsNone(reopened["signoff"])


class StackAndPrivacyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="stack-", dir=ROOT / "tests")
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)

    def test_broadened_manifest_detection_and_deduplication(self):
        cases = [
            ("CMakeLists.txt", "C/C++ (CMake)"),
            ("meson.build", "C/C++ (Meson)"),
            ("Makefile", "a Make-based build"),
            ("pom.xml", "Java (Maven)"),
            ("build.gradle", "a Gradle build"),
            ("requirements.txt", "Python"),
            ("Gemfile", "Ruby"),
            ("composer.json", "PHP"),
            ("Sample.csproj", "C# (.NET)"),
            ("Sample.sln", "C# (.NET)"),
        ]
        for filename, expected in cases:
            with self.subTest(filename=filename):
                sub = self.project / filename.replace(".", "_")
                sub.mkdir()
                (sub / filename).write_text("placeholder\n", encoding="utf-8")
                self.assertIn(expected, starcode.existing_stack(sub))
        # Deduplication when multiple Python manifests exist.
        py = self.project / "py_multi"
        py.mkdir()
        (py / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
        (py / "requirements.txt").write_text("pytest\n", encoding="utf-8")
        self.assertEqual(starcode.existing_stack(py), ["Python"])

    def test_explain_refuses_private_filenames_and_inline_synthetic_tokens(self):
        for fname in (".npmrc", "server.key", "cert.pem", "id_ed25519"):
            (self.project / fname).write_text("placeholder=1\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                starcode.source_selection(self.project, fname, 1, 1)
        # Harmless synthetic strings matching token structure, constructed dynamically.
        synthetic_tokens = [
            "ghp_" + "A" * 24,
            "github_pat_" + "B" * 24,
            "AKIA" + "0123456789ABCDEF",
            "sk-" + "C" * 24,
            "xoxb-" + "1234567890-abcdef",
        ]
        for idx, tok in enumerate(synthetic_tokens):
            f = self.project / f"cfg_{idx}.py"
            f.write_bytes(f"safe_line = 1\nTOKEN = '{tok}'\n".encode("utf-8"))
            # Safe line works cleanly.
            self.assertEqual(starcode.source_selection(self.project, f.name, 1, 1), b"safe_line = 1\n")
            # Line with synthetic token is refused.
            with self.assertRaises(ValueError):
                starcode.source_selection(self.project, f.name, 2, 2)


class InstallerUpgradeAndMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="upg-", dir=ROOT / "tests")
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)

    @platforms.only("opencode")
    def test_upgrade_and_cross_bundle_uninstall_with_merged_agents_md(self):
        original_agents = b"# Existing Project Rules\nKeep this untouched."
        (self.project / "AGENTS.md").write_bytes(original_agents)

        v1 = {
            "AGENTS.md": b"Star Code v1 instructions.\n",
            "star/core.md": b"v1 core\n",
            "star/legacy.md": b"v1 legacy\n",
        }
        # Default install without --merge-instructions still refuses collision.
        with self.assertRaises(install.InstallError):
            install.apply(self.project, "opencode", v1, "install")
        self.assertEqual((self.project / "AGENTS.md").read_bytes(), original_agents)

        # Install with merge_instructions preserves original text outside markers.
        res = install.apply(self.project, "opencode", v1, "install", merge_instructions=True)
        self.assertEqual(res["summary"], "installed")
        self.assertEqual(res["merged"], ["AGENTS.md"])
        merged_v1 = (self.project / "AGENTS.md").read_bytes()
        self.assertTrue(merged_v1.startswith(original_agents))
        self.assertIn(b"Star Code v1 instructions.", merged_v1)

        # Upgrade to v2 (updates core, adds new, removes legacy, updates AGENTS.md block).
        v2 = {
            "AGENTS.md": b"Star Code v2 instructions.\n",
            "star/core.md": b"v2 core\n",
            "star/new.md": b"v2 new\n",
        }
        up = install.apply(self.project, "opencode", v2, "upgrade", merge_instructions=True)
        self.assertEqual(up["summary"], "upgraded")
        self.assertEqual(up["updated"], ["star/core.md"])
        self.assertEqual(up["added"], ["star/new.md"])
        self.assertEqual(up["removed"], ["star/legacy.md"])
        self.assertFalse((self.project / "star/legacy.md").exists())
        merged_v2 = (self.project / "AGENTS.md").read_bytes()
        self.assertTrue(merged_v2.startswith(original_agents))
        self.assertIn(b"Star Code v2 instructions.", merged_v2)
        self.assertNotIn(b"Star Code v1 instructions.", merged_v2)

        # Cross-bundle uninstall (passing unrelated v3 files) succeeds using receipt integrity
        # and restores AGENTS.md byte-for-byte.
        # First confirm upgrade refuses if a managed file was locally modified.
        edited = self.project / "star/core.md"
        edited.write_bytes(b"owner edit\n")
        with self.assertRaises(install.InstallError):
            install.apply(self.project, "opencode", v2, "upgrade", merge_instructions=True)
        self.assertEqual(edited.read_bytes(), b"owner edit\n")
        edited.write_bytes(v2["star/core.md"])

        v3 = {"AGENTS.md": b"Star Code v3\n", "star/other.md": b"v3\n"}
        rem = install.apply(self.project, "opencode", v3, "uninstall")
        self.assertEqual(rem["summary"], "removed")
        self.assertEqual(rem["restored_merged"], ["AGENTS.md"])
        self.assertEqual((self.project / "AGENTS.md").read_bytes(), original_agents)
        self.assertFalse((self.project / "star").exists())

    def test_all_adapters_install_upgrade_uninstall_roundtrip(self):
        registry = json.loads((ROOT / "adapters/registry.json").read_bytes())["adapters"]
        for adapter in (name for name in registry if name in platforms.adapters()):
            with self.subTest(adapter=adapter):
                proj = self.project / adapter
                proj.mkdir()
                if adapter in {"chatgpt", "opencode"}:
                    (proj / "AGENTS.md").write_bytes(b"# Pre-existing user rules\n")
                files = importlib.import_module("adapters." + adapter).render(ROOT)
                res = install.apply(proj, adapter, files, "install", merge_instructions=True)
                self.assertEqual(res["summary"], "installed")
                # Simulated minor update on README/protocol triggers clean upgrade.
                updated = dict(files)
                first_key = sorted(k for k in updated if k.endswith("protocol.md"))[0]
                updated[first_key] = updated[first_key] + b"\n"
                up = install.apply(proj, adapter, updated, "upgrade", merge_instructions=True)
                self.assertEqual(up["summary"], "upgraded")
                rem = install.apply(proj, adapter, files, "uninstall")
                self.assertEqual(rem["summary"], "removed")
                if adapter in {"chatgpt", "opencode"}:
                    self.assertEqual((proj / "AGENTS.md").read_bytes(), b"# Pre-existing user rules\n")


class WorkflowCliAndAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wfcli-", dir=ROOT / "tests")
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)

    def test_ergonomic_workflow_cli_end_to_end(self):
        steps = [
            ("workflow", "init", "--run-id", "run-cli", "--target", "demo", "--revision", "r1", "--source-owner", "builder"),
            ("workflow", "privacy-init", "--owner", "tester"),
            ("workflow", "grant", "--decision", "Test counter", "--instruction", "rules-1",
             "--task", "t1", "--root", "src", "--action", "read", "--action", "test"),
            ("workflow", "task", "--id", "t1", "--owner", "tester", "--root", "src", "--action", "read", "--action", "test"),
            ("workflow", "admit", "--instruction", "rules-1", "--task", "t1", "--owner", "tester",
             "--action", "test", "--path", "src/app.py", "--controls", "--contained"),
            ("workflow", "criterion", "--id", "c1", "--expectation", "Zero returns 0", "--method", "executed",
             "--owner", "tester", "--path", "src/app.py"),
            ("workflow", "check", "--id", "chk1", "--criterion", "c1", "--source", "executed", "--outcome", "passed",
             "--observer", "reviewer", "--procedure", "pytest", "--observation", "1 passed", "--exit-code", "0"),
            ("workflow", "finish", "--task", "t1", "--owner", "tester"),
            ("workflow", "signoff", "--reviewer", "reviewer", "--statement", "All criteria passed."),
            ("workflow", "handoff", "--skill", "code-tester", "--next-owner", "reviewer"),
            ("workflow", "morning"),
        ]
        for step in steps:
            proc = _run_cli(self.project, *step)
            self.assertEqual(proc.returncode, 0, f"Step {step} failed: {proc.stderr}")
        morning = json.loads(_run_cli(self.project, "workflow", "morning").stdout)
        self.assertEqual(morning["completed_tasks"], ["t1"])
        self.assertEqual(morning["scope_status"], "complete")

    def test_read_only_audit_instructions_and_shortcuts(self):
        dup = "This is a deliberately long repeated instruction paragraph exceeding eighty characters for testing duplicate detection."
        (self.project / "AGENTS.md").write_text(f"# Rules\n\n{dup}\n\nSee [missing](docs/missing.md).\n", encoding="utf-8")
        (self.project / "CLAUDE.md").write_text(f"# Claude\n\n{dup}\n", encoding="utf-8")
        (self.project / "app.py").write_text(
            "def f():\n"
            "    # shortcut: linear scan up to 500 items, switch to dict index above 500\n"
            "    # shortcut: in-memory cache only\n"
            "    return 1\n",
            encoding="utf-8",
        )
        inst = json.loads(_run_cli(self.project, "audit", "instructions").stdout)
        self.assertEqual(inst["mode"], "read-only")
        self.assertTrue(inst["competing_files"])
        self.assertEqual(len(inst["duplicate_paragraphs"]), 1)
        self.assertEqual(len(inst["broken_references"]), 1)

        sc = json.loads(_run_cli(self.project, "audit", "shortcuts").stdout)
        self.assertEqual(sc["mode"], "read-only")
        self.assertEqual(sc["count"], 2)
        self.assertEqual(sc["no_trigger"], 1)

    def test_audit_instructions_resolves_dot_relative_links_and_rejects_escapes(self):
        rules_dir = self.project / ".claude/rules"
        shared_dir = self.project / ".claude/shared"
        rules_dir.mkdir(parents=True)
        shared_dir.mkdir(parents=True)
        (rules_dir / "helper.md").write_text("# Helper\n", encoding="utf-8")
        (shared_dir / "proto.md").write_text("# Proto\n", encoding="utf-8")
        (rules_dir / "main.md").write_text(
            "# Main\n\nSee [helper](./helper.md), [proto](../shared/proto.md), and [escape](../../../outside.md).\n",
            encoding="utf-8",
        )
        inst = json.loads(_run_cli(self.project, "audit", "instructions").stdout)
        self.assertEqual(
            inst["broken_references"],
            [{"file": ".claude/rules/main.md", "reference": "../../../outside.md"}],
        )

        # Installed Claude adapter rules also pass audit instructions with zero broken references
        installed = self.project / "claude_proj"
        installed.mkdir()
        files = importlib.import_module("adapters.claude").render(ROOT)
        install.apply(installed, "claude", files, "install")
        claude_inst = json.loads(_run_cli(installed, "audit", "instructions").stdout)
        self.assertEqual(claude_inst["broken_references"], [])

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
