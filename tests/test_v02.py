"""Tests for v0.2: systems depth references, optional learning game, and version management."""

from __future__ import annotations

import importlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import urllib.error

import install
import pack
import starcode
from shared import releases
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)

ROOT = Path(__file__).resolve().parents[1]


def _cli(project: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(project), *args],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _build_synthetic_release_zip(version: str, *, extra_file: tuple[str, bytes] | None = None) -> bytes:
    """Build a valid, verifiable Star Code archive with a chosen version for disposable fixture tests."""
    members = pack.source(ROOT)
    cmds = json.loads(members["shared/commands.json"].decode("utf-8"))
    cmds["version"] = version
    members["shared/commands.json"] = (json.dumps(cmds, indent=2) + "\n").encode("utf-8")
    manifest = json.loads(members["plugin.json"].decode("utf-8"))
    manifest["version"] = version
    members["plugin.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    for name in list(members):
        if name.startswith("skills/") and name.endswith("/SKILL.md"):
            text = members[name].decode("utf-8")
            members[name] = re.sub(r'version: "[^"]+"', f'version: "{version}"', text, count=1).encode("utf-8")
    if extra_file is not None:
        rel, data = extra_file
        members[rel] = data
        listed = json.loads(members["package-files.json"].decode("utf-8"))
        if rel not in listed:
            listed = sorted([*listed, rel])
            members["package-files.json"] = (json.dumps(listed, indent=2) + "\n").encode("utf-8")
    members.pop(pack.CHECKSUMS, None)
    listed = json.loads(members["package-files.json"].decode("utf-8"))
    members[pack.CHECKSUMS] = "".join(f"{pack.digest(members[n])}  {n}\n" for n in listed).encode("utf-8")
    return pack.archive_bytes(members)


class SystemsDepthReferenceTests(unittest.TestCase):
    def test_clean_code_and_code_tester_restore_focused_on_demand_references(self):
        expected_refs = {
            "skills/clean-code/references/api-and-systems.md": [
                "Typed handles",
                "Ownership and lifetime",
                "Stable Core",
                "3 or more sites",
                "Hot-path copy, allocation and lock hygiene",
                "Self-contained public declarations",
                "DEVELOPMENT.md",
                "API_MAP.md",
                "CODE_MAP.md",
            ],
            "skills/code-tester/references/systems-verification.md": [
                "AddressSanitizer",
                "blocked",
                "Handle and resource lifecycle churn",
                "Deterministic seeded stress",
                "Observable rollback under failure injection",
                "Determinism and state roundtrip",
            ],
            "skills/code-tester/references/invariants-and-maps.md": [
                "Symmetry and sign invariance",
                "Conservation and bounded drift",
                "Resting equilibrium",
                "Standalone strict compilation",
                "offsetof",
                "Mechanical bidirectional map drift audit",
            ],
            "skills/code-tester/references/recheck.md": [
                "Public API & headers",
                "Hot-path helpers / builders",
                "Never invoke Clean Code again automatically",
            ],
        }
        for rel, phrases in expected_refs.items():
            text = (ROOT / rel).read_text(encoding="utf-8")
            for phrase in phrases:
                self.assertIn(phrase, text, f"Missing {phrase!r} in {rel}")

        registry = json.loads((ROOT / "adapters/registry.json").read_bytes())["adapters"]
        for adapter in (name for name in registry if name in platforms.adapters()):
            files = importlib.import_module("adapters." + adapter).render(ROOT)
            for rel in expected_refs:
                self.assertTrue(
                    any(path.endswith(rel) for path in files),
                    f"Adapter {adapter} did not ship {rel}",
                )


class LearningGameTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(dir=ROOT / "tests")
        self.addCleanup(self._tmp.cleanup)
        self.project = Path(self._tmp.name)

    def test_auto_pick_right_wrong_and_skip_stay_read_only_and_ungraded(self):
        sample = self.project / "hello.py"
        original = 'def greet(name):\n    print(f"Hello, {name}!")\n'
        sample.write_text(original, encoding="utf-8")

        ready = _cli(self.project, "learn", "--form")
        self.assertEqual(ready.returncode, 0, ready.stderr)
        data = json.loads(ready.stdout)
        self.assertEqual(data["mode"], "read-only")
        self.assertTrue(data["optional"])
        self.assertFalse(data["graded"])
        self.assertTrue(data["available"])
        self.assertFalse(data["observed_execution"])
        self.assertEqual(data["file"], "hello.py")
        self.assertEqual(data["options"][-1], "Skip for now")
        self.assertEqual(len(data["options"]), 4)

        # Right guess
        right_choice = next(opt for opt in data["options"] if "Shows or prints" in opt)
        right = json.loads(_cli(self.project, "learn", "hello.py", "--form", "--guess", right_choice).stdout)
        self.assertEqual(right["status"], "answered")
        self.assertTrue(right["matched_expected"])
        self.assertFalse(right["graded"])
        self.assertIn("without running", right["explanation"])

        # Wrong guess gets warm, non-judgmental explanation
        wrong_choice = next(opt for opt in data["options"] if opt != right_choice and opt != "Skip for now")
        wrong = json.loads(_cli(self.project, "learn", "hello.py", "--form", "--guess", wrong_choice).stdout)
        self.assertEqual(wrong["status"], "answered")
        self.assertFalse(wrong["matched_expected"])
        self.assertIn("Good guess", wrong["feedback"])
        self.assertFalse(wrong["graded"])

        # Skip cleanly
        skipped = json.loads(_cli(self.project, "learn", "hello.py", "--form", "--skip").stdout)
        self.assertEqual(skipped["status"], "skipped")
        self.assertIn("/explain", skipped["feedback"])

        # Direct /explain remains immediate and read-only
        explained = _cli(self.project, "explain", "hello.py", "1", "2")
        self.assertEqual(explained.returncode, 0, explained.stderr)
        self.assertTrue(explained.stdout.startswith(original))

        # Project remains completely untouched
        self.assertEqual(sample.read_text(encoding="utf-8"), original)
        self.assertEqual(list(self.project.iterdir()), [sample])

    def test_empty_project_and_secret_files_handled_safely(self):
        empty = json.loads(_cli(self.project, "learn", "--form").stdout)
        self.assertFalse(empty["available"])
        self.assertEqual(empty["status"], "no-source")

        env_file = self.project / ".env"
        env_file.write_text("SECRET_KEY=topsecret\n", encoding="utf-8")
        refused = _cli(self.project, "learn", ".env", "--form")
        self.assertNotEqual(refused.returncode, 0)
        self.assertNotIn("topsecret", refused.stdout + refused.stderr)

        token_file = self.project / "leak.py"
        token_file.write_text('TOKEN = "ghp_' + 'A' * 30 + '"\n', encoding="utf-8")
        auto_after_secret = json.loads(_cli(self.project, "learn", "--form").stdout)
        self.assertFalse(auto_after_secret["available"])
        self.assertNotIn("ghp_", json.dumps(auto_after_secret))


class VersionManagementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._catalog_tmp = tempfile.TemporaryDirectory(dir=ROOT / "tests")
        cls.cat_dir = Path(cls._catalog_tmp.name)
        cls.zip_old = _build_synthetic_release_zip("0.1.0-beta.3")
        cls.zip_new = _build_synthetic_release_zip("0.2.0")
        (cls.cat_dir / "star-code-0.1.0-beta.3.zip").write_bytes(cls.zip_old)
        (cls.cat_dir / "star-code-0.2.0.zip").write_bytes(cls.zip_new)
        (cls.cat_dir / "tampered.zip").write_bytes(cls.zip_new + b"extra")
        cls.catalog_data = {
            "format": 1,
            "latest": "0.2.0",
            "releases": [
                {
                    "version": "0.2.0",
                    "tag": "v0.2.0",
                    "date": "2026-12-04",
                    "channel": "release",
                    "url": "star-code-0.2.0.zip",
                    "sha256": releases._digest(cls.zip_new),
                    "bytes": len(cls.zip_new),
                    "min_python": "3.9",
                    "schema_version": 1,
                    "adapters": ["antigravity", "chatgpt", "claude", "manual", "opencode"],
                    "changelog": ["Added /update, /upgrade, /versions, learning game, and deeper references."],
                    "known_limitations": [],
                },
                {
                    "version": "0.1.0-beta.3",
                    "tag": "v0.1.0-beta.3",
                    "date": "2026-12-04",
                    "channel": "prerelease",
                    "url": "star-code-0.1.0-beta.3.zip",
                    "sha256": releases._digest(cls.zip_old),
                    "bytes": len(cls.zip_old),
                    "min_python": "3.9",
                    "schema_version": 1,
                    "adapters": ["antigravity", "chatgpt", "claude", "manual", "opencode"],
                    "changelog": ["Earlier beta.3 release."],
                    "known_limitations": ["Predates v0.2 version commands and learning game."],
                },
                {
                    "version": "0.1.0-beta.1",
                    "tag": "v0.1.0-beta.1",
                    "date": "2026-12-03",
                    "channel": "prerelease",
                    "url": "star-code-0.1.0-beta.3.zip",
                    "sha256": releases._digest(cls.zip_old),
                    "bytes": len(cls.zip_old),
                    "min_python": "3.9",
                    "schema_version": 0,
                    "workflow_schema_compatible": False,
                    "adapters": ["antigravity", "chatgpt", "claude", "manual", "opencode"],
                    "changelog": ["Legacy incompatible schema release."],
                    "known_limitations": ["Incompatible with current workflow database schema."],
                },
                {
                    "version": "9.9.9",
                    "tag": "v9.9.9",
                    "date": "2099-01-01",
                    "channel": "release",
                    "url": "star-code-0.2.0.zip",
                    "sha256": releases._digest(cls.zip_new),
                    "bytes": len(cls.zip_new),
                    "min_python": "99.0",
                    "schema_version": 1,
                    "adapters": ["antigravity", "chatgpt", "claude", "manual", "opencode"],
                    "changelog": ["Future incompatible Python requirement."],
                    "known_limitations": [],
                },
            ],
        }
        cls.catalog_path = cls.cat_dir / "releases.json"
        cls.catalog_path.write_text(json.dumps(cls.catalog_data, indent=2), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._catalog_tmp.cleanup()

    def _install_old_adapter(self, project: Path, adapter: str, *, merge: bool = False):
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            bundle = Path(tmp)
            releases._verify_and_extract_archive(self.zip_old, self.catalog_data["releases"][1], bundle)
            files = releases._render_target_files(bundle, adapter)
            install.apply(project, adapter, files, "install", merge_instructions=merge)

    def test_upgrade_does_not_select_an_older_release(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            project = Path(tmp)
            files = importlib.import_module("adapters.manual").render(ROOT)
            install.apply(project, "manual", files, "install")
            receipt = project / ".star-code-install-manual.json"
            before = receipt.read_bytes()
            catalog = self.cat_dir / "older-only.json"
            catalog.write_text(json.dumps({
                "format": 1, "releases": [self.catalog_data["releases"][1]],
            }), encoding="utf-8")
            for flags in ((), ("--apply",)):
                with self.subTest(flags=flags):
                    result = _cli(project, "upgrade", "--catalog", str(catalog), "--json", *flags)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    report = json.loads(result.stdout)
                    current_ver = json.loads((ROOT / "plugin.json").read_bytes())["version"]
                    self.assertEqual(report["status"], "no-newer-release")
                    self.assertEqual(report["installed_version"], current_ver)
                    self.assertEqual(report["latest_version"], "0.1.0-beta.3")
                    self.assertFalse(report["changed"])
                    self.assertIn("versions --select", report["message"])
                    self.assertEqual(receipt.read_bytes(), before)

    def test_upgrade_holds_if_the_installation_changes_before_the_lock(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            project = Path(tmp)
            self._install_old_adapter(project, "manual")
            later = importlib.import_module("adapters.manual").render(ROOT)
            version_file = "star-code/shared/commands.json"
            registry = json.loads(later[version_file])
            registry["version"] = "0.3.0"
            later[version_file] = json.dumps(registry).encode("utf-8")
            locked = releases._project_lock

            def concurrent_install(target):
                # Simulate another writer completing before the lock is acquired.
                install.apply(target, "manual", later, "upgrade")
                return locked(target)

            with mock.patch.object(releases, "_project_lock", side_effect=concurrent_install):
                result = releases.change_version(project, catalog=self.catalog_path, approve=True)
            self.assertEqual(result["status"], "conflict")
            self.assertFalse(result["changed"])
            self.assertEqual(releases.detect_installations(project)[0]["version"], "0.3.0")

    def test_version_commands_require_the_installation_root_as_scope(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            project = Path(tmp)
            self._install_old_adapter(project, "manual")
            (project / "component").mkdir()
            before = {p: pack.digest(p.read_bytes()) for p in project.rglob("*") if p.is_file()}
            for args in (("update",), ("versions", "--form"), ("upgrade", "--apply")):
                with self.subTest(command=args[0]):
                    result = _cli(project, "--scope", "component", *args,
                                  "--catalog", str(self.catalog_path))
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("installation root", result.stderr)
                    self.assertEqual(result.stdout, "")
            self.assertEqual({p: pack.digest(p.read_bytes()) for p in project.rglob("*") if p.is_file()}, before)

    def test_full_lifecycle_upgrade_downgrade_and_preservation_across_all_adapters(self):
        for adapter in platforms.adapters():
            with self.subTest(adapter=adapter), tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
                project = Path(tmp)
                user_code = project / "app.py"
                user_code.write_text("print('keep me')\n", encoding="utf-8")
                foreign = project / "other-plugin.txt"
                foreign.write_text("unrelated plugin state\n", encoding="utf-8")
                merge = adapter in {"chatgpt", "opencode"}
                if merge:
                    (project / "AGENTS.md").write_text("# My own rules\nKeep this untouched.\n", encoding="utf-8")

                # Install older 0.1.0-beta.3 + save profile & workflow records
                self._install_old_adapter(project, adapter, merge=merge)
                # Patch receipt version back to 0.1.0-beta.3 (simulate real beta.3 install)
                receipt_path = project / f".star-code-install-{adapter}.json"
                rec = json.loads(receipt_path.read_bytes())
                rec.pop("integrity")
                rec.pop("version", None)
                signed = dict(rec, integrity=install.digest(install.encode_record(rec)))
                receipt_path.write_bytes(install.encode_record(signed))

                _cli(project, "start", "A small web tool", "--platform", "web", "--experience", "never", "--language", "Python", "--save")
                _cli(project, "workflow", "init", "--run-id", "r1", "--target", "app", "--revision", "rev1", "--source-owner", "lead")
                profile_before = (project / ".star-code/profile.sqlite3").read_bytes()
                workflow_before = (project / ".star-code/workflow.sqlite3").read_bytes()

                # 1. Read-only /update detects 0.1.0-beta.3 -> 0.2.0 without modifying files
                upd = releases.check_update(project, catalog=self.catalog_path)
                self.assertEqual(upd["status"], "update-available")
                self.assertEqual(upd["installed_version"], "0.1.0-beta.3")
                self.assertEqual(upd["latest_version"], "0.2.0")
                self.assertFalse(upd["changed"])

                # 2. /versions lists compatible versions and accurate adapter capabilities
                vers = releases.list_versions(project, catalog=self.catalog_path)
                self.assertEqual(vers["status"], "ok")
                self.assertEqual([v["version"] for v in vers["compatible"]], ["0.2.0", "0.1.0-beta.3"])
                self.assertEqual({v["version"] for v in vers["incompatible"]}, {"0.1.0-beta.1", "9.9.9"})
                self.assertEqual(vers["capabilities"], releases.ADAPTER_CAPABILITIES[adapter])

                # 3. Preview and cancel touch zero bytes
                prev = releases.change_version(project, None, catalog=self.catalog_path, approve=False)
                self.assertEqual(prev["status"], "approval-required")
                self.assertFalse(prev["changed"])
                canc = releases.change_version(project, None, catalog=self.catalog_path, cancel=True)
                self.assertEqual(canc["status"], "canceled")
                self.assertFalse(canc["changed"])

                # 4. Approved upgrade 0.1.0-beta.3 -> 0.2.0 (bound to preview_token)
                up = releases.change_version(
                    project, None, catalog=self.catalog_path, approve=True, preview_token=prev["preview_token"]
                )
                self.assertEqual(up["status"], "upgraded", up)
                self.assertTrue(up["changed"])
                self.assertTrue(up["verified_activation_cli"])
                self.assertEqual(releases.detect_installations(project)[0]["version"], "0.2.0")
                self.assertEqual(user_code.read_text(encoding="utf-8"), "print('keep me')\n")
                self.assertEqual(foreign.read_text(encoding="utf-8"), "unrelated plugin state\n")
                self.assertEqual((project / ".star-code/profile.sqlite3").read_bytes(), profile_before)
                self.assertEqual((project / ".star-code/workflow.sqlite3").read_bytes(), workflow_before)
                if merge:
                    agents_text = (project / "AGENTS.md").read_text(encoding="utf-8")
                    self.assertTrue(agents_text.startswith("# My own rules\nKeep this untouched.\n"))

                # 5. Already-current check
                same = releases.change_version(project, "0.2.0", catalog=self.catalog_path, approve=True)
                self.assertEqual(same["status"], "already-current")
                self.assertFalse(same["changed"])

                # 6. Incompatible downgrade held cleanly
                incompat = releases.change_version(project, "0.1.0-beta.1", catalog=self.catalog_path, approve=True)
                self.assertEqual(incompat["status"], "incompatible")
                self.assertFalse(incompat["changed"])
                self.assertEqual(releases.detect_installations(project)[0]["version"], "0.2.0")

                # 7. Compatible downgrade 0.2.0 -> 0.1.0-beta.3 (bound to preview_token)
                down_prev = releases.change_version(project, "0.1.0-beta.3", catalog=self.catalog_path, approve=False)
                self.assertEqual(down_prev["status"], "approval-required")
                self.assertEqual(down_prev["direction"], "downgrade")
                self.assertTrue(down_prev["known_limitations"])
                down = releases.change_version(
                    project, "0.1.0-beta.3", catalog=self.catalog_path, approve=True, preview_token=down_prev["preview_token"]
                )
                self.assertEqual(down["status"], "downgraded", down)
                self.assertEqual(releases.detect_installations(project)[0]["version"], "0.1.0-beta.3")
                self.assertEqual((project / ".star-code/profile.sqlite3").read_bytes(), profile_before)
                self.assertEqual((project / ".star-code/workflow.sqlite3").read_bytes(), workflow_before)

    @platforms.only("opencode")
    def test_rollback_restores_exact_prior_version_on_mid_write_and_post_verify_failure(self):
        for fail_mode in ("mid-write", "post-verify"):
            with self.subTest(fail_mode=fail_mode), tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
                project = Path(tmp)
                (project / "AGENTS.md").write_text("# User header\n", encoding="utf-8")
                self._install_old_adapter(project, "opencode", merge=True)
                before_receipt = (project / ".star-code-install-opencode.json").read_bytes()
                before_agents = (project / "AGENTS.md").read_bytes()
                before_cmds = (project / ".opencode/shared/commands.json").read_bytes()
                prev = releases.change_version(project, "0.2.0", catalog=self.catalog_path, approve=False)
                self.assertEqual(prev["status"], "approval-required")

                res = releases.change_version(
                    project,
                    "0.2.0",
                    catalog=self.catalog_path,
                    approve=True,
                    preview_token=prev["preview_token"],
                    _inject_failure=fail_mode,
                )
                self.assertEqual(res["status"], "rolled-back")
                self.assertTrue(res["rollback_verified"])
                self.assertFalse(res["changed"])
                self.assertEqual((project / ".star-code-install-opencode.json").read_bytes(), before_receipt)
                self.assertEqual((project / "AGENTS.md").read_bytes(), before_agents)
                self.assertEqual((project / ".opencode/shared/commands.json").read_bytes(), before_cmds)

    @platforms.only("opencode")
    def test_update_keeps_merged_file_permissions_and_unrelated_temporary_names(self):
        for fail_mode in (None, "mid-write"):
            with self.subTest(fail_mode=fail_mode), tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
                project = Path(tmp)
                agents = project / "AGENTS.md"
                agents.write_text("# User header\n", encoding="utf-8")
                self._install_old_adapter(project, "opencode", merge=True)
                if os.name != "nt":
                    agents.chmod(0o600)
                bystanders = {
                    project / ".AGENTS.md.star-code-tmp": b"not Star Code's",
                    project / ".star-code-install-opencode.json.star-code-tmp": b"also not Star Code's",
                }
                for path, data in bystanders.items():
                    path.write_bytes(data)
                old_umask = os.umask(0o022)
                try:
                    prev = releases.change_version(project, "0.2.0", catalog=self.catalog_path, approve=False)
                    res = releases.change_version(project, "0.2.0", catalog=self.catalog_path, approve=True,
                                                  preview_token=prev["preview_token"], _inject_failure=fail_mode)
                finally:
                    os.umask(old_umask)
                self.assertEqual(res["status"], "rolled-back" if fail_mode else "upgraded", res.get("error"))
                if os.name != "nt":
                    self.assertEqual(stat.S_IMODE(agents.stat().st_mode), 0o600)
                for path, data in bystanders.items():
                    self.assertEqual(path.read_bytes(), data, path.name)
                leftovers = [p.name for p in project.rglob("*.star-code-tmp") if p not in bystanders]
                self.assertEqual(leftovers, [])

    def test_apply_requires_matching_preview_token_and_blocks_catalog_advance(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            project = Path(tmp)
            self._install_old_adapter(project, "manual")
            receipt = project / ".star-code-install-manual.json"
            before_receipt = receipt.read_bytes()

            zip_03 = _build_synthetic_release_zip("0.3.0")
            (self.cat_dir / "star-code-0.3.0.zip").write_bytes(zip_03)
            cat_dynamic = self.cat_dir / "dynamic-catalog.json"
            cat_v1 = {"format": 1, "latest": "0.2.0", "releases": [self.catalog_data["releases"][0], self.catalog_data["releases"][1]]}
            cat_dynamic.write_text(json.dumps(cat_v1), encoding="utf-8")

            # 1. Read-only preview returns preview_token
            p1 = _cli(project, "upgrade", "--catalog", str(cat_dynamic), "--json")
            self.assertEqual(p1.returncode, 0, p1.stderr)
            d1 = json.loads(p1.stdout)
            self.assertEqual(d1["status"], "approval-required")
            self.assertEqual(d1["target_version"], "0.2.0")
            token_02 = d1["preview_token"]
            self.assertEqual(receipt.read_bytes(), before_receipt)

            # 2. --apply without --preview-token is rejected cleanly
            missing_tok = _cli(project, "upgrade", "--catalog", str(cat_dynamic), "--apply", "--json")
            self.assertEqual(missing_tok.returncode, 1)
            self.assertEqual(json.loads(missing_tok.stdout)["status"], "preview-stale")
            self.assertEqual(receipt.read_bytes(), before_receipt)

            # 3. Catalog advances to 0.3.0 before apply -> stale 0.2.0 token MUST be rejected
            entry_03 = dict(
                self.catalog_data["releases"][0],
                version="0.3.0",
                tag="v0.3.0",
                url="star-code-0.3.0.zip",
                sha256=releases._digest(zip_03),
                bytes=len(zip_03),
            )
            cat_v2 = {"format": 1, "latest": "0.3.0", "releases": [entry_03, *cat_v1["releases"]]}
            cat_dynamic.write_text(json.dumps(cat_v2), encoding="utf-8")
            stale = _cli(project, "upgrade", "--catalog", str(cat_dynamic), "--apply", "--preview-token", token_02, "--json")
            self.assertEqual(stale.returncode, 1)
            stale_data = json.loads(stale.stdout)
            self.assertEqual(stale_data["status"], "preview-stale")
            self.assertFalse(stale_data["changed"])
            self.assertEqual(releases.detect_installations(project)[0]["version"], "0.1.0-beta.3")

            # 4. Explicit --select with mismatched token also rejected
            bad_sel = _cli(project, "versions", "--select", "0.3.0", "--catalog", str(cat_dynamic), "--apply", "--preview-token", token_02, "--json")
            self.assertEqual(bad_sel.returncode, 1)
            self.assertEqual(json.loads(bad_sel.stdout)["status"], "preview-stale")
            self.assertEqual(releases.detect_installations(project)[0]["version"], "0.1.0-beta.3")

            # 5. Fresh preview + matching preview_token applies cleanly
            p2 = json.loads(_cli(project, "upgrade", "--catalog", str(cat_dynamic), "--json").stdout)
            self.assertEqual(p2["target_version"], "0.3.0")
            applied = _cli(project, "upgrade", "--catalog", str(cat_dynamic), "--apply", "--preview-token", p2["preview_token"], "--json")
            self.assertEqual(applied.returncode, 0, applied.stderr)
            self.assertEqual(json.loads(applied.stdout)["status"], "upgraded")
            self.assertEqual(releases.detect_installations(project)[0]["version"], "0.3.0")

    @platforms.only("opencode")
    def test_local_bundle_upgrade_rolls_back_mid_write_failure_and_allows_retry(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            project = Path(tmp)
            user_file = project / "notes.txt"
            user_file.write_text("owner notes\n", encoding="utf-8")
            (project / "AGENTS.md").write_text("# Owner rules\nPreserve me.\n", encoding="utf-8")
            self._install_old_adapter(project, "opencode", merge=True)
            _cli(project, "start", "Demo", "--platform", "web", "--experience", "beginner", "--language", "Python", "--save")
            _cli(project, "workflow", "init", "--run-id", "u1", "--target", "app", "--revision", "r1", "--source-owner", "lead")

            receipt = project / ".star-code-install-opencode.json"
            before_receipt = receipt.read_bytes()
            before_agents = (project / "AGENTS.md").read_bytes()
            before_profile = (project / ".star-code/profile.sqlite3").read_bytes()
            before_wf = (project / ".star-code/workflow.sqlite3").read_bytes()
            before_managed = {
                name: (project / name).read_bytes()
                for name in json.loads(before_receipt)["files"]
            }

            new_files = importlib.import_module("adapters.opencode").render(ROOT)
            new_files[".opencode/new-subdir/added.txt"] = b"brand new file\n"

            real_atomic = install._atomic_write
            calls = {"n": 0}

            def fail_on_second(path, data):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("Simulated mid-upgrade disk error")
                return real_atomic(path, data)

            with mock.patch.object(install, "_atomic_write", side_effect=fail_on_second):
                with self.assertRaises(OSError):
                    install.apply(project, "opencode", new_files, "upgrade", merge_instructions=True)

            # Exact rollback verified: receipt, managed files, merged AGENTS.md, and user state untouched
            self.assertEqual(receipt.read_bytes(), before_receipt)
            self.assertEqual((project / "AGENTS.md").read_bytes(), before_agents)
            for name, raw in before_managed.items():
                self.assertEqual((project / name).read_bytes(), raw)
            self.assertFalse((project / ".opencode/new-subdir/added.txt").exists())
            self.assertFalse((project / ".opencode/new-subdir").exists())
            self.assertEqual(user_file.read_text(encoding="utf-8"), "owner notes\n")
            self.assertEqual((project / ".star-code/profile.sqlite3").read_bytes(), before_profile)
            self.assertEqual((project / ".star-code/workflow.sqlite3").read_bytes(), before_wf)

            # Immediate retry succeeds cleanly without conflict!
            retried = install.apply(project, "opencode", new_files, "upgrade", merge_instructions=True)
            self.assertEqual(retried["summary"], "upgraded")
            self.assertTrue((project / ".opencode/new-subdir/added.txt").is_file())
            self.assertTrue((project / "AGENTS.md").read_text(encoding="utf-8").startswith("# Owner rules\nPreserve me.\n"))

    @platforms.only("claude")
    def test_edge_cases_offline_tampered_nonofficial_and_modified_managed_file(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            project = Path(tmp)
            # Not installed
            self.assertEqual(releases.check_update(project, catalog=self.catalog_path)["status"], "not-installed")

            self._install_old_adapter(project, "claude")

            # Offline handling
            with mock.patch.object(releases, "_fetch_official_bytes", side_effect=urllib.error.URLError("offline")):
                off = releases.check_update(project)
                self.assertEqual(off["status"], "offline")
                self.assertFalse(off["changed"])

            # Non-official remote URL refused before network
            with self.assertRaises(releases.ReleaseError):
                releases._fetch_official_bytes("https://evil.example/star-code.zip", 1024)

            # Tampered archive refused without changing files
            bad_cat = dict(self.catalog_data)
            bad_entry = dict(self.catalog_data["releases"][0], url="tampered.zip")
            bad_cat["releases"] = [bad_entry, self.catalog_data["releases"][1]]
            bad_cat_path = self.cat_dir / "bad-releases.json"
            bad_cat_path.write_text(json.dumps(bad_cat), encoding="utf-8")
            tampered = releases.change_version(project, "0.2.0", catalog=bad_cat_path, approve=True)
            self.assertEqual(tampered["status"], "invalid-archive")
            self.assertEqual(releases.detect_installations(project)[0]["version"], "0.1.0-beta.3")

            # User-modified managed file is preserved (conflict)
            managed = project / ".claude/skills/plain-english/SKILL.md"
            managed.write_text("# User local tweak\n", encoding="utf-8")
            conflict = releases.change_version(project, "0.2.0", catalog=self.catalog_path, approve=True)
            self.assertEqual(conflict["status"], "conflict")
            self.assertEqual(managed.read_text(encoding="utf-8"), "# User local tweak\n")

    def test_opt_in_require_recheck_signoff_gate(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            project = Path(tmp)
            self.assertEqual(_cli(project, "workflow", "init", "--run-id", "g1", "--target", "app", "--revision", "r1", "--source-owner", "builder").returncode, 0)
            self.assertEqual(_cli(project, "workflow", "criterion", "--id", "c1", "--expectation", "Works", "--method", "executed", "--owner", "tester").returncode, 0)
            self.assertEqual(_cli(project, "workflow", "check", "--id", "chk-base", "--criterion", "c1", "--source", "executed", "--outcome", "passed", "--observer", "tester", "--procedure", "pytest", "--observation", "1 passed", "--exit-code", "0").returncode, 0)

            # With --require-recheck, signoff without a passing executed recheck is refused
            blocked = _cli(project, "workflow", "signoff", "--reviewer", "reviewer", "--statement", "looks good", "--require-recheck")
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("require_recheck", blocked.stderr)

            # Adding a passing executed post-cleanup recheck satisfies the opt-in gate
            self.assertEqual(_cli(project, "workflow", "check", "--id", "chk-recheck", "--criterion", "c1", "--source", "executed", "--outcome", "passed", "--observer", "tester", "--procedure", "post-cleanup recheck pytest", "--observation", "1 passed", "--exit-code", "0").returncode, 0)
            passed = _cli(project, "workflow", "signoff", "--reviewer", "reviewer", "--statement", "verified after recheck", "--require-recheck")
            self.assertEqual(passed.returncode, 0, passed.stderr)

    def test_foundations_only_trims_startup_rule_while_keeping_cross_code_and_start(self):
        targets = {
            "antigravity": ".agents/plugins/star-code/rules/AGENTS.md",
            "claude": ".claude/rules/star-code.md",
            "chatgpt": "AGENTS.md",
            "opencode": "AGENTS.md",
            "manual": "star-code/START.md",
        }
        for adapter, rule_path in ((name, path) for name, path in targets.items() if name in platforms.adapters()):
            with self.subTest(adapter=adapter):
                mod = importlib.import_module("adapters." + adapter)
                full = mod.render(ROOT, include_onboarding=True)
                lean = mod.render(ROOT, include_onboarding=False)
                self.assertLess(len(lean[rule_path]), len(full[rule_path]) - 1000)
                lean_text = lean[rule_path].decode("utf-8")
                self.assertIn("# Code Privacy", lean_text)
                self.assertIn("# Code Bounds", lean_text)
                self.assertIn("# Plain English", lean_text)
                self.assertLess(lean_text.index("# Code Privacy"), lean_text.index("# Code Bounds"))
                self.assertLess(lean_text.index("# Code Bounds"), lean_text.index("# Plain English"))
                self.assertNotIn("Ask only missing core choices", lean_text)
                self.assertTrue(any(p.endswith("skills/cross-code/SKILL.md") for p in lean))

        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            project = Path(tmp)
            proc = subprocess.run(
                [sys.executable, "-B", str(ROOT / "install.py"), "install", "claude", str(project), "--foundations-only"],
                capture_output=True, text=True, check=True,
            )
            self.assertEqual(json.loads(proc.stdout)["summary"], "installed")
            rule = (project / ".claude/rules/star-code.md").read_text(encoding="utf-8")
            self.assertIn("# Code Privacy", rule)
            self.assertIn("# Code Bounds", rule)
            self.assertLess(rule.index("# Code Privacy"), rule.index("# Code Bounds"))
            self.assertNotIn("Ask only missing core choices", rule)
            self.assertTrue((project / ".claude/commands/star-start.md").is_file())

    def test_experimental_channel_excluded_from_default_update_upgrade_and_latest_and_url_catalog_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT / "tests") as tmp:
            project = Path(tmp)
            self._install_old_adapter(project, "manual")

            zip_exp = _build_synthetic_release_zip("0.4.0-experimental.1")
            (self.cat_dir / "star-code-0.4.0-exp.zip").write_bytes(zip_exp)
            exp_entry = {
                "version": "0.4.0-experimental.1",
                "display_version": "v0.4-experimental",
                "tag": "v0.4-experimental",
                "date": "2026-12-06",
                "channel": "experimental",
                "url": "star-code-0.4.0-exp.zip",
                "sha256": releases._digest(zip_exp),
                "bytes": len(zip_exp),
                "min_python": "3.9",
                "schema_version": 1,
                "adapters": ["antigravity", "chatgpt", "claude", "manual", "opencode"],
                "changelog": ["Experimental preview build."],
                "known_limitations": ["Experimental channel."],
            }
            exp_cat_path = self.cat_dir / "with-experimental.json"
            exp_cat_path.write_text(json.dumps({
                "format": 1,
                "latest": "0.2.0",
                "releases": [exp_entry, *self.catalog_data["releases"]],
            }), encoding="utf-8")

            # 1. Default check_update and change_version(target_version=None) skip channel == "experimental"
            upd = releases.check_update(project, catalog=exp_cat_path)
            self.assertEqual(upd["status"], "update-available")
            self.assertEqual(upd["latest_version"], "0.2.0")

            prev = releases.change_version(project, None, catalog=exp_cat_path, approve=False)
            self.assertEqual(prev["status"], "approval-required")
            self.assertEqual(prev["target_version"], "0.2.0")

            # Upgrade to 0.2.0 and confirm check_update reports up-to-date despite 0.4.0-experimental.1
            up = releases.change_version(project, None, catalog=exp_cat_path, approve=True, preview_token=prev["preview_token"])
            self.assertEqual(up["status"], "upgraded")
            upd_after = releases.check_update(project, catalog=exp_cat_path)
            self.assertEqual(upd_after["status"], "up-to-date")
            self.assertEqual(upd_after["latest_version"], "0.2.0")

            # 2. list_versions keeps latest_version on non-experimental and labels experimental option '(experimental)'
            vers = releases.list_versions(project, catalog=exp_cat_path)
            self.assertEqual(vers["latest_version"], "0.2.0")
            by_ver = {item["version"]: item for item in vers["compatible"]}
            self.assertFalse(by_ver["0.4.0-experimental.1"]["is_latest"])
            self.assertTrue(by_ver["0.2.0"]["is_latest"])
            opts = vers["questions"][0]["options"]
            self.assertEqual(opts[0], "v0.4-experimental (experimental)")
            self.assertIn("0.2.0 (latest, installed)", opts)

            # Explicit opt-in selection of experimental version still works
            exp_prev = releases.change_version(project, "0.4.0-experimental.1", catalog=exp_cat_path, approve=False)
            self.assertEqual(exp_prev["status"], "approval-required")
            self.assertEqual(exp_prev["target_version"], "0.4.0-experimental.1")

            # 3. Passing an HTTP(S) URL to --catalog raises a clean path-free ReleaseError
            url_arg = "https://example.org/releases.json"
            with self.assertRaisesRegex(releases.ReleaseError, "Pass a local file path to --catalog"):
                releases.load_catalog(url_arg)
            cli_url = _cli(project, "update", "--catalog", url_arg, "--json")
            self.assertEqual(cli_url.returncode, 1)
            self.assertNotIn(str(project), cli_url.stdout + cli_url.stderr)
            self.assertIn("Pass a local file path to --catalog", json.loads(cli_url.stdout)["message"])

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
