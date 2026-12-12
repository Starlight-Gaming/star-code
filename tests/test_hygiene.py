"""Tests for Code Hygiene's reviewable, recoverable trash (shared/hygiene.py and starcode.py trash)."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from shared import hygiene
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)


ROOT = Path(__file__).resolve().parents[1]


def git(project, *args):
    subprocess.run(["git", "-C", str(project), "-c", "user.name=Star Code", "-c", "user.email=noreply@local", *args],
                   check=True, capture_output=True)


class TrashTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name, "project").resolve()
        self.project.mkdir()
        git(self.project, "init", "-q")
        (self.project / ".gitignore").write_text("build/\n.star-code/\n", encoding="utf-8")
        (self.project / "old_helper.py").write_text("def unused():\n    return 1\n", encoding="utf-8")
        (self.project / "app.py").write_text("print('app')\n", encoding="utf-8")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "init")
        (self.project / "build").mkdir()
        (self.project / "build" / "out.bin").write_bytes(b"\0" * 10)

    def tearDown(self):
        self.temp.cleanup()

    def test_committed_and_ignored_items_move_into_a_batch_with_a_manifest(self):
        report = hygiene.move_to_trash(self.project, ["old_helper.py", "build"], "no longer imported; rebuilt by make")
        self.assertEqual([item["path"] for item in report["moved"]], ["old_helper.py", "build"])
        self.assertEqual(report["held"], [])
        self.assertFalse((self.project / "old_helper.py").exists())
        batch = self.project / hygiene.TRASH_DIR / report["batch"]
        manifest = json.loads((batch / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["reason"], "no longer imported; rebuilt by make")
        self.assertEqual({item["state"] for item in manifest["items"]}, {"committed", "ignored"})
        self.assertEqual(manifest["items"][1]["bytes"], 10)
        self.assertTrue((batch / "files" / "old_helper.py").is_file())
        self.assertEqual(hygiene.list_trash(self.project)[0]["items"], ["old_helper.py", "build"])

    def test_restore_brings_everything_back(self):
        report = hygiene.move_to_trash(self.project, ["old_helper.py", "build"], "unused")
        restored = hygiene.restore(self.project, report["batch"])
        self.assertEqual(restored["restored"], ["old_helper.py", "build"])
        self.assertEqual((self.project / "old_helper.py").read_text(encoding="utf-8"), "def unused():\n    return 1\n")
        self.assertEqual((self.project / "build" / "out.bin").read_bytes(), b"\0" * 10)

    def test_restore_never_overwrites_something_new(self):
        report = hygiene.move_to_trash(self.project, ["old_helper.py"], "unused")
        (self.project / "old_helper.py").write_text("new work\n", encoding="utf-8")
        restored = hygiene.restore(self.project, report["batch"])
        self.assertEqual(restored["restored"], [])
        self.assertEqual((self.project / "old_helper.py").read_text(encoding="utf-8"), "new work\n")
        self.assertTrue((self.project / hygiene.TRASH_DIR / report["batch"] / "files/old_helper.py").exists())

    def test_uncommitted_work_is_left_in_place_and_reported(self):
        (self.project / "app.py").write_text("print('edited')\n", encoding="utf-8")
        (self.project / "draft.py").write_text("x = 1\n", encoding="utf-8")
        report = hygiene.move_to_trash(self.project, ["app.py", "draft.py", "."], "cleanup")
        self.assertEqual(report["moved"], [])
        self.assertEqual(report["batch"], None)
        self.assertEqual(len(report["held"]), 3)
        self.assertTrue((self.project / "app.py").exists() and (self.project / "draft.py").exists())

    def test_uncommitted_work_moves_only_when_the_owner_says_so(self):
        (self.project / "draft.py").write_text("x = 1\n", encoding="utf-8")
        report = hygiene.move_to_trash(self.project, ["draft.py"], "owner said drop it", include_uncommitted=True)
        self.assertEqual(report["moved"][0]["state"], "uncommitted")

    def test_protected_and_outside_paths_are_refused(self):
        outside = Path(self.temp.name, "outside.txt")
        outside.write_text("x", encoding="utf-8")
        (self.project / ".star-code").mkdir(exist_ok=True)
        report = hygiene.move_to_trash(self.project, [".git", ".star-code", str(outside), "../outside.txt", "missing"],
                                       "cleanup")
        self.assertEqual(report["moved"], [])
        self.assertEqual(len(report["held"]), 5)
        self.assertTrue(outside.exists() and (self.project / ".git").is_dir())

    def test_a_folder_reached_through_a_link_outside_is_refused(self):
        outside = Path(self.temp.name, "elsewhere")
        outside.mkdir()
        (outside / "data.txt").write_text("keep", encoding="utf-8")
        os.symlink(outside, self.project / "linked")
        report = hygiene.move_to_trash(self.project, ["linked/data.txt"], "cleanup")
        self.assertEqual(report["moved"], [])
        self.assertTrue((outside / "data.txt").exists())

    def test_dry_run_changes_nothing(self):
        report = hygiene.move_to_trash(self.project, ["old_helper.py"], "unused", dry_run=True)
        self.assertEqual([item["path"] for item in report["planned"]], ["old_helper.py"])
        self.assertTrue((self.project / "old_helper.py").exists())
        self.assertFalse((self.project / hygiene.TRASH_DIR).exists())

    def test_a_reason_is_required(self):
        with self.assertRaises(ValueError):
            hygiene.move_to_trash(self.project, ["old_helper.py"], " ")

    def test_project_without_git_holds_everything(self):
        plain = Path(self.temp.name, "plain").resolve()
        plain.mkdir()
        (plain / "a.txt").write_text("a", encoding="utf-8")
        report = hygiene.move_to_trash(plain, ["a.txt"], "cleanup")
        self.assertEqual(report["moved"], [])
        self.assertIn("no Git history", report["held"][0]["why"])

    def test_command_line_moves_lists_and_restores(self):
        def cli(*args):
            return subprocess.run([sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(self.project),
                                   "trash", *args], capture_output=True, text=True, timeout=60)
        moved = cli("move", "old_helper.py", "--reason", "unused", "--json")
        self.assertEqual(moved.returncode, 0, moved.stderr)
        batch = json.loads(moved.stdout)["batch"]
        listed = cli("list")
        self.assertIn(batch, listed.stdout)
        committed = cli("move", "app.py", "--reason", "x")
        self.assertEqual(committed.returncode, 0, committed.stderr)
        (self.project / "app.py").write_text("edited\n", encoding="utf-8")
        held = cli("move", "app.py", "--reason", "x")
        self.assertEqual(held.returncode, 3)
        self.assertIn("Left in place: app.py", held.stdout)
        restored = cli("restore", batch)
        self.assertEqual(restored.returncode, 0, restored.stderr)
        self.assertTrue((self.project / "old_helper.py").exists())

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
