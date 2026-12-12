"""Installation ownership and recovery checks against disposable projects."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

import install
from adapters import manual
from adapters.common import onboarding_text, skill_files
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)


ROOT = Path(__file__).resolve().parents[1]
PAYLOAD = {
    "instructions/first.md": b"First instruction.\n",
    "instructions/second.md": b"Second instruction.\n",
}
REFUSAL = (ValueError, OSError)


class InstallationTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(scratch.cleanup)
        self.fixture = Path(scratch.name)
        self.project = self.fixture / "project"
        self.project.mkdir()

    def apply(self, operation, files=None, *, adapter="manual", project=None):
        return install.apply(
            self.project if project is None else project,
            adapter,
            PAYLOAD if files is None else files,
            operation,
        )

    def test_manual_install_routes_a_first_idea_from_the_imported_instructions(self):
        self.apply("install", manual.render(ROOT))
        guide = (self.project / "star-code/START.md").read_text(encoding="utf-8")
        imported = guide.split("````markdown\n", 1)[1].split("\n````", 1)[0]
        self.assertIn(onboarding_text("star-code/skills").strip(), imported)
        self.assertIn("star-code/skills/cross-code/SKILL.md", imported)
        self.assertTrue((self.project / "star-code/skills/cross-code/SKILL.md").is_file())
        self.assertIn("[Start a project](#start-a-project)", guide)
        self.assertIn("never need to type a command", guide)
        self.assertIn("Explain the selected function", guide)
        self.assertIn("starcode.py --project . profile", guide)
        self.assertIn("confirm the choices and agree", guide)

    def test_installed_manual_profile_preview_and_opt_in_save(self):
        self.apply("install", manual.render(ROOT))
        cli = self.project / "star-code/starcode.py"

        def run(*args):
            result = subprocess.run(
                [sys.executable, "-EsSB", str(cli), "--project", ".", *args],
                cwd=self.project, check=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            return result.stdout

        project_state = self.project / ".star-code"
        self.assertEqual({}, json.loads(run("profile")))
        self.assertFalse(project_state.exists())
        choices = ("start", "A garden journal", "--platform", "web",
                   "--experience", "never", "--language", "Python")
        self.assertIn("That's completely okay. We can do this together.", run(*choices))
        self.assertFalse(project_state.exists())
        kept = run(*choices, "--detail", "beginner-friendly", "--save")
        self.assertIn("kept for this project", kept)
        self.assertEqual((project_state / ".gitignore").read_text(encoding="utf-8").splitlines()[-1], "*")
        profile_file = project_state / "profile.sqlite3"
        before = profile_file.read_bytes()
        self.assertEqual({
            "goal": "A garden journal", "platform": "web",
            "experience": "never", "language": "Python", "detail": "beginner-friendly",
        }, json.loads(run("profile")))
        self.assertEqual(before, profile_file.read_bytes())

    def test_preview_leaves_project_empty(self):
        self.assertIsInstance(self.apply("preview"), dict)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_round_trip_preserves_existing_directory_and_user_file(self):
        directory = self.project / "instructions"
        directory.mkdir()
        keep = directory / "notes.md"
        keep.write_bytes(b"Draft")
        self.apply("install")
        for name, content in PAYLOAD.items():
            self.assertEqual((self.project / name).read_bytes(), content)
        self.apply("uninstall")
        self.assertEqual(list(directory.iterdir()), [keep])
        self.assertEqual(keep.read_bytes(), b"Draft")

    def test_preserves_preexisting_empty_directory(self):
        directory = self.project / "instructions"
        directory.mkdir()
        self.apply("install")
        self.apply("uninstall")
        self.assertTrue(directory.is_dir())
        self.assertEqual(list(directory.iterdir()), [])

    def test_install_twice_and_remove(self):
        self.apply("install")
        self.apply("install")
        self.apply("uninstall")
        self.assertFalse(any((self.project / name).exists() for name in PAYLOAD))

    def test_collision_refuses_whole_plan_even_with_identical_content(self):
        conflict = self.project / "instructions/second.md"
        conflict.parent.mkdir()
        conflict.write_bytes(PAYLOAD["instructions/second.md"])
        with self.assertRaises(REFUSAL):
            self.apply("install")
        self.assertFalse((self.project / "instructions/first.md").exists())
        self.assertEqual(conflict.read_bytes(), PAYLOAD["instructions/second.md"])

    def test_changed_file_prevents_partial_uninstall(self):
        self.apply("install")
        changed = self.project / "instructions/second.md"
        changed.write_bytes(b"Owner's edited instructions.\n")
        with self.assertRaises(REFUSAL):
            self.apply("uninstall")
        self.assertEqual(changed.read_bytes(), b"Owner's edited instructions.\n")
        first = self.project / "instructions/first.md"
        self.assertEqual(first.read_bytes(), PAYLOAD["instructions/first.md"])
        changed.write_bytes(PAYLOAD["instructions/second.md"])
        self.apply("uninstall")
        self.assertFalse(changed.exists())

    def test_missing_owned_file_can_be_removed(self):
        self.apply("install")
        (self.project / "instructions/second.md").unlink()
        self.apply("uninstall")
        self.assertFalse((self.project / "instructions/first.md").exists())

    def test_changed_bundle_refuses_in_place_upgrade(self):
        self.apply("install")
        next_release = dict(PAYLOAD)
        next_release["instructions/first.md"] += b"Next release.\n"
        with self.assertRaises(REFUSAL):
            self.apply("install", next_release)
        self.assertEqual((self.project / "instructions/first.md").read_bytes(),
                         PAYLOAD["instructions/first.md"])

    def test_two_installations_cannot_claim_same_file(self):
        self.apply("install")
        with self.assertRaises(REFUSAL):
            self.apply("install", adapter="secondary")
        self.apply("uninstall")
        self.assertFalse(any((self.project / name).exists() for name in PAYLOAD))

    def test_missing_file_remains_owned_until_removal(self):
        files = {"guide.md": b"Use the guide."}
        self.apply("install", files)
        (self.project / "guide.md").unlink()
        with self.assertRaises(REFUSAL):
            self.apply("install", files, adapter="secondary")
        self.apply("uninstall", files)
        self.apply("install", files, adapter="secondary")
        self.assertEqual((self.project / "guide.md").read_bytes(), files["guide.md"])

    def test_missing_file_reserves_ancestors_and_descendants(self):
        for owned, proposed in (("tools/use.md", "tools"), ("tools", "tools/use.md")):
            with self.subTest(owned=owned, proposed=proposed):
                files = {owned: b"Owned."}
                self.apply("install", files)
                managed = self.project / owned
                managed.unlink()
                if managed.parent != self.project:
                    managed.parent.rmdir()
                with self.assertRaises(REFUSAL):
                    self.apply("install", {proposed: b"Other."}, adapter="secondary")
                self.assertFalse((self.project / proposed).exists())
                self.apply("uninstall", files)

    def test_receipt_with_unlisted_file_or_changed_digest_preserves_contents(self):
        self.apply("install")
        receipt = self.project / ".star-code-install-manual.json"
        original = receipt.read_bytes()
        keep = self.project / "user.md"
        keep.write_bytes(b"User draft.")
        for name in ("user.md", "instructions/first.md"):
            with self.subTest(name=name):
                record = json.loads(original)
                record["files"][name] = "0" * 64
                receipt.write_text(json.dumps(record), encoding="utf-8")
                with self.assertRaises(REFUSAL):
                    self.apply("uninstall")
                self.assertEqual(keep.read_bytes(), b"User draft.")
                for path, content in PAYLOAD.items():
                    self.assertEqual((self.project / path).read_bytes(), content)

    def test_altered_directory_receipt_preserves_preexisting_directory(self):
        existing = self.project / "instructions"
        existing.mkdir()
        self.apply("install")
        receipt = self.project / ".star-code-install-manual.json"
        record = json.loads(receipt.read_bytes())
        record["directories"].append("instructions")
        receipt.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(REFUSAL):
            self.apply("uninstall")
        self.assertTrue(existing.is_dir())

    def test_foreign_empty_pending_directory_is_preserved(self):
        self.apply("install")
        foreign = self.project / ".star-code-install-manual.pending"
        foreign.mkdir()
        with self.assertRaises(REFUSAL):
            self.apply("uninstall")
        self.assertTrue(foreign.is_dir())

    def test_interrupted_install_reuses_only_its_own_staged_files(self):
        real_link = os.link

        def interrupted(source, target, **kwargs):
            if Path(target) == self.project / "instructions/second.md":
                raise OSError("Interrupted after writing the first file.")
            return real_link(source, target, **kwargs)

        with mock.patch.object(os, "link", side_effect=interrupted):
            with self.assertRaises(OSError):
                self.apply("install")
        self.assertTrue((self.project / "instructions/first.md").is_file())
        self.assertFalse((self.project / "instructions/second.md").exists())
        second = "instructions/second.md"
        with self.assertRaises(REFUSAL):
            self.apply("install", {second: PAYLOAD[second]}, adapter="secondary")
        self.apply("install")
        for name, content in PAYLOAD.items():
            self.assertEqual((self.project / name).read_bytes(), content)
        self.apply("uninstall")

    def test_interruption_after_stage_marker_removal_can_be_retried(self):
        real_rmdir = Path.rmdir
        for retry in ("install", "uninstall"):
            with self.subTest(retry=retry):
                project = self.project / retry
                project.mkdir()

                def interrupt_final_cleanup(path):
                    if (path.parent == project
                            and path.name.startswith(".star-code-install-manual.")
                            and not any(path.iterdir())):
                        raise OSError("Interrupted while removing an empty staging directory.")
                    return real_rmdir(path)

                with mock.patch.object(Path, "rmdir", interrupt_final_cleanup):
                    with self.assertRaisesRegex(OSError, "Interrupted"):
                        self.apply("install", project=project)
                stage = project / ".star-code-install-manual.pending"
                second = {"independent.md": b"Independent integration."}
                self.apply("install", second, adapter="secondary", project=project)
                self.apply("uninstall", second, adapter="secondary", project=project)
                self.assertTrue(stage.is_dir())

                relocated = project / "original-stage"
                stage.rename(relocated)
                stage.mkdir()
                with self.assertRaises(REFUSAL):
                    self.apply(retry, project=project)
                self.assertTrue(stage.is_dir())
                stage.rmdir()
                relocated.rename(stage)
                self.apply(retry, project=project)
                if retry == "install":
                    for name, content in PAYLOAD.items():
                        self.assertEqual((project / name).read_bytes(), content)
                    self.apply("uninstall", project=project)
                self.assertEqual(list(project.iterdir()), [])

    def test_interrupted_uninstall_recovers_without_removing_user_files(self):
        self.apply("install")
        keep = self.project / "instructions/user.md"
        keep.write_bytes(b"Keep.")
        real_unlink = Path.unlink

        def interrupted(path, *args, **kwargs):
            if path == self.project / "instructions/second.md":
                raise OSError("Interrupted after removing the first file.")
            return real_unlink(path, *args, **kwargs)

        with mock.patch.object(Path, "unlink", interrupted):
            with self.assertRaises(OSError):
                self.apply("uninstall")
        self.assertFalse((self.project / "instructions/first.md").exists())
        self.assertTrue((self.project / "instructions/second.md").is_file())
        self.apply("uninstall")
        self.assertEqual(list(keep.parent.iterdir()), [keep])
        self.assertEqual(keep.read_bytes(), b"Keep.")

    def test_plan_rejects_nonrelative_paths_and_aliases(self):
        outside = self.fixture / "untouched"
        outside.write_bytes(b"unchanged")
        for name in ("../untouched", str(outside), "foo/../new", "./new", ""):
            with self.subTest(name=name):
                with self.assertRaises(REFUSAL):
                    self.apply("install", {name: b"new"})
                self.assertEqual(outside.read_bytes(), b"unchanged")
                self.assertFalse((self.project / "new").exists())

    def test_file_and_directory_collision_keeps_target_clean(self):
        with self.assertRaises(REFUSAL):
            self.apply("install", {"instructions": b"one", "instructions/one": b"two"})
        self.assertFalse((self.project / "instructions").exists())

    def test_symlink_directory_and_leaf_are_preserved(self):
        adjacent = self.fixture / "adjacent"
        adjacent.mkdir()
        external = adjacent / "first.md"
        external.write_bytes(b"original")
        alias = self.project / "instructions"
        alias.symlink_to(adjacent, target_is_directory=True)
        with self.assertRaises(REFUSAL):
            self.apply("install")
        self.assertTrue(alias.is_symlink())
        alias.unlink()
        alias.mkdir()
        leaf = alias / "first.md"
        leaf.symlink_to(external)
        with self.assertRaises(REFUSAL):
            self.apply("install")
        self.assertTrue(leaf.is_symlink())
        self.assertEqual(external.read_bytes(), b"original")
        self.assertEqual(list(adjacent.iterdir()), [external])

    def test_render_reads_only_canonical_sources_and_refuses_linked_source(self):
        bundle = self.fixture / "bundle"
        shared = bundle / "shared"
        shared.mkdir(parents=True)
        registry = {"version": "1", "commands": {"bounds": "code-bounds"}}
        (shared / "commands.json").write_text(json.dumps(registry), encoding="utf-8")
        skill = bundle / "skills/code-bounds"
        skill.mkdir(parents=True)
        entry = skill / "SKILL.md"
        entry.write_bytes(b"# Boundaries\n")
        (skill / "CHANGELOG.md").write_bytes(b"# Changes\n")
        (skill / "private-draft.md").write_bytes(b"Excluded")
        rendered = skill_files(bundle, "installed/skills")
        self.assertEqual(rendered, {
            "installed/skills/code-bounds/SKILL.md": b"# Boundaries\n",
            "installed/skills/code-bounds/CHANGELOG.md": b"# Changes\n",
        })
        entry.unlink()
        entry.symlink_to(skill / "private-draft.md")
        with self.assertRaises(REFUSAL):
            skill_files(bundle, "installed/skills")

    def test_uninstall_refuses_replaced_symlink(self):
        self.apply("install")
        owned = self.project / "instructions/first.md"
        adjacent = self.fixture / "preserve.md"
        adjacent.write_bytes(owned.read_bytes())
        owned.unlink()
        owned.symlink_to(adjacent)
        with self.assertRaises(REFUSAL):
            self.apply("uninstall")
        self.assertTrue(adjacent.exists())
        self.assertTrue(owned.is_symlink())

    def test_concurrent_installs_leave_one_removable_result(self):
        def attempt(_):
            try:
                self.apply("install")
            except REFUSAL as error:
                return error
            return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(attempt, range(4)))
        self.assertIn(None, outcomes)
        self.apply("install")
        for name, content in PAYLOAD.items():
            self.assertEqual((self.project / name).read_bytes(), content)
        self.apply("uninstall")
        self.assertFalse(any((self.project / name).exists() for name in PAYLOAD))

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
