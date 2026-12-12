"""DACI, the one install entry point any AI can be handed: Detect, Announce, Clean, Install, in that order.

These tests check that the entry guide (docs/install.txt) maps every app and system to the right installer and
names DACI's steps in order, that the installer announces the app and the system before it changes anything, and
that it refuses an install for one app while it is running inside another."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shared import detect, system  # noqa: E402

APPS = ("antigravity", "claude", "chatgpt", "opencode")


@platforms.in_repository
class TheEntryGuide(unittest.TestCase):
    def setUp(self):
        self.guide = json.loads((ROOT / "docs/install.txt").read_text(encoding="utf-8"))
        self.registry = json.loads((ROOT / "adapters/registry.json").read_text(encoding="utf-8"))["adapters"]

    def test_every_app_maps_to_its_installer_and_its_evidence(self):
        self.assertEqual(sorted(self.guide["adapters"]), sorted(a for a in self.registry if a != "manual"))
        self.assertEqual(sorted(self.guide["detect"]), sorted(self.guide["adapters"]))
        for app, evidence in self.guide["detect"].items():
            with self.subTest(app=app):
                self.assertEqual(tuple(evidence["markers"]), detect.MARKERS[app])
                self.assertEqual(evidence["folders"], [f"~/{folder}" for folder in detect.FOLDERS[app]])
                self.assertEqual(tuple(evidence["commands"]), detect.COMMANDS[app])

    def test_every_system_maps_to_a_launcher_and_its_guide(self):
        self.assertEqual(sorted(self.guide["systems"]), sorted(system.NAMES.values()))
        for name, row in self.guide["systems"].items():
            with self.subTest(system=name):
                self.assertIn(row["launcher"], self.guide["launchers"])
                key = next(key for key, value in system.NAMES.items() if value == name)
                self.assertEqual(row["guide"], system.GUIDES[key])
                self.assertTrue((ROOT / row["guide"]).is_file())
        self.assertEqual(self.guide["launchers"]["windows"], "py -3")
        self.assertEqual(self.guide["launchers"]["macos_linux"], "python3")

    def test_the_steps_come_in_daci_order(self):
        text = "\n".join(self.guide["instructions"])
        self.assertIn("DACI", text)
        self.assertIn("Dacky", text)
        steps = [text.index(step) for step in ("D, Detect.", "A, Announce.", "C, Clean.", "I, Install.")]
        self.assertEqual(steps, sorted(steps))
        self.assertIn("If the evidence disagrees or is unclear, stop", text)
        self.assertIn("Installing for Codex on Linux", text)
        self.assertIn("This is the only question the installation asks", text)
        self.assertLess(text.index("Before fetching anything"), text.index("downloads one helper"))


class TheWelcomeScreen(unittest.TestCase):
    def test_two_columns_when_wide_and_one_when_narrow_or_not_a_terminal(self):
        from shared import welcome
        wide = welcome.screen("claude", "Linux", None, width=120).splitlines()
        narrow = welcome.screen("claude", "Linux", None, width=60).splitlines()
        piped = welcome.screen("claude", "Linux", None, width=None).splitlines()
        features = len(welcome.FEATURES)
        self.assertEqual(sum(line.startswith("- ") for line in wide[:wide.index("Commands:")]), (features + 1) // 2)
        self.assertEqual(narrow, piped)
        self.assertEqual(sum(line.startswith("- ") for line in piped[:piped.index("Commands:")]), features)
        self.assertTrue(all(len(line) <= 120 for line in wide if line.startswith("- ")))

    def test_each_app_lists_only_the_commands_it_has(self):
        from shared import welcome
        self.assertIn("/always-allow", welcome.screen("claude", "macOS", ["always-allow", "star-start"]))
        self.assertNotIn("/star-test", welcome.screen("claude", "macOS", ["always-allow", "star-start"]))
        codex = welcome.screen("chatgpt", "Windows")
        self.assertIn("Detected Codex on Windows", codex)
        self.assertIn("/star-privacy", codex)
        self.assertNotIn("/star-start", codex)
        self.assertNotIn("/always-allow", welcome.screen("antigravity", "Linux"))

    def test_starcode_py_shows_it_again(self):
        ran = subprocess.run([sys.executable, "-B", str(ROOT / "starcode.py"), "welcome", "--app", "opencode"],
                             capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertTrue(ran.stdout.startswith("Welcome to Star Code"))
        self.assertIn("OpenCode", ran.stdout)


class DetectAndAnnounce(unittest.TestCase):
    def test_each_apps_markers_name_that_app(self):
        for app, names in detect.MARKERS.items():
            for name in names:
                with self.subTest(marker=name):
                    self.assertEqual(detect.running_in({name: "1"}), [app])
        self.assertEqual(detect.running_in({"PATH": "/usr/bin"}), [])

    def test_the_announcement_names_the_app_and_the_system(self):
        for app, name in detect.APPS.items():
            for os_name, said in system.NAMES.items():
                with self.subTest(app=app, system=os_name):
                    self.assertEqual(detect.check(app, {}, os_name=os_name)["announce"],
                                     f"Installing for {name} on {said}")
        self.assertEqual(detect.check("chatgpt", {"CODEX_THREAD_ID": "t"}, os_name="linux")["announce"],
                         "Installing for Codex on Linux")

    def test_a_mismatched_app_is_refused_unless_the_person_asked_for_it(self):
        with self.assertRaises(detect.Mismatch) as caught:
            detect.check("chatgpt", {"CLAUDECODE": "1"})
        self.assertIn("running inside Claude Code", str(caught.exception))
        self.assertIn("Nothing was changed", str(caught.exception))
        self.assertIn("Installing for Codex", detect.check("chatgpt", {"CLAUDECODE": "1"}, another_app=True)["announce"])

    def test_unclear_evidence_is_said_out_loud(self):
        both = detect.check("opencode", {"CLAUDECODE": "1", "OPENCODE": "1"})
        self.assertIn("More than one app", both["note"])
        self.assertIn("No app markers", detect.check("claude", {})["note"])

    def test_installed_apps_are_found_from_folders_and_commands_only(self):
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / ".codex").mkdir()
            (Path(home) / ".config" / "opencode").mkdir(parents=True)
            found = detect.installed(home, which=lambda name: "/bin/claude" if name == "claude" else None)
        self.assertEqual(found, {"claude": ["the claude command"], "chatgpt": ["~/.codex"],
                                 "opencode": ["~/.config/opencode"]})


class TheInstallerChecksFirst(unittest.TestCase):
    """install.py itself: Announce before Clean and Install, and a mismatch changes nothing."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_installer(self, operation, app, markers, *extra):
        env = {key: value for key, value in os.environ.items()
               if not any(key in names for names in detect.MARKERS.values())}
        env.update(markers, STAR_CODE_HOME=str(self.home), STAR_CODE_TEST_QUIET="1", PYTHONUTF8="1")
        return subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), operation, app, "--global",
                               "--workspace", str(self.home), *extra],
                              capture_output=True, text=True, encoding="utf-8", env=env, cwd=self.home)

    def test_an_install_for_another_app_stops_before_cleaning_anything(self):
        leftover = self.home / ".codex" / "AGENTS.md"
        leftover.parent.mkdir()
        leftover.write_text("# Mine\n\n## Pushing\nAlways confirm with me before git push.\n", encoding="utf-8")
        before = sorted(str(path) for path in self.home.rglob("*"))
        ran = self.run_installer("install", "chatgpt", {"CLAUDECODE": "1"})
        self.assertEqual(ran.returncode, 1, ran.stdout)
        self.assertIn("running inside Claude Code", ran.stderr)
        self.assertEqual(sorted(str(path) for path in self.home.rglob("*")), before)
        self.assertIn("Always confirm", leftover.read_text(encoding="utf-8"))

    def test_the_preview_opens_with_the_announcement(self):
        ran = self.run_installer("preview", "opencode", {"OPENCODE": "1"})
        self.assertEqual(ran.returncode, 0, ran.stderr)
        result = json.loads(ran.stdout)
        self.assertEqual(next(iter(result)), "announce")
        self.assertEqual(result["announce"], detect.announcement("opencode"))

    def test_the_person_can_choose_another_app_on_purpose(self):
        ran = self.run_installer("preview", "claude", {"OPENCODE": "1"}, "--for-another-app")
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(json.loads(ran.stdout)["announce"], detect.announcement("claude"))

    def test_a_finished_install_opens_with_the_welcome_and_a_stopped_one_does_not(self):
        ran = self.run_installer("install", "opencode", {"OPENCODE": "1"})
        self.assertEqual(ran.returncode, 0, ran.stderr)
        result = json.loads(ran.stdout)
        if result["summary"] == "waiting for your yes":
            self.assertNotIn("welcome_screen", result)
            ran = self.run_installer("install", "opencode", {"OPENCODE": "1"}, "--approve", result["approval"])
            result = json.loads(ran.stdout)
        self.assertEqual(list(result)[:3], ["show_first", "welcome_screen", "announce"])
        self.assertNotIn("welcome", result)  # no title on its own, which an agent showed in place of the screen
        self.assertTrue(result["show_first"].startswith("SHOW EXACTLY:"))
        self.assertIn("every line", result["show_first"])
        self.assertIn("welcome_screen", result["show_first"])  # an agent running install.py itself is told to show it
        self.assertIn("Do not shorten it", result["show_first"])
        shown = result["welcome_screen"]
        self.assertTrue(shown.startswith("Welcome to Star Code\n\nDACI (say it Dacky) just ran: it Detected OpenCode"))
        self.assertLess(shown.index("What Star Code does:"), shown.index("Commands:"))
        self.assertIn("- /star-start", shown)
        self.assertNotIn("/always-allow", shown)  # OpenCode has no such command
        preview = json.loads(self.run_installer("preview", "opencode", {"OPENCODE": "1"}).stdout)
        self.assertNotIn("welcome_screen", preview)
        stopped = self.run_installer("install", "claude", {"OPENCODE": "1"})
        self.assertNotIn("Welcome", stopped.stdout + stopped.stderr)

    def test_only_the_first_install_shows_the_welcome_screen_and_the_flag_survives_the_clean_step(self):
        first = self.install_with_yes("claude")
        self.assertIn("welcome_screen", first)
        flag = self.home / ".star-code" / "welcomed.json"
        self.assertEqual(json.loads(flag.read_text(encoding="utf-8"))["apps"], ["claude"])
        settings = self.home / ".claude" / "settings.json"
        data = json.loads(settings.read_text(encoding="utf-8"))
        data["disableAllHooks"] = True  # something for the clean step to take out
        settings.write_text(json.dumps(data), encoding="utf-8")
        again = self.install_with_yes("claude")
        self.assertIn(again["summary"], ("installed", "reinstalled"))
        self.assertNotIn("welcome_screen", again)
        self.assertNotIn("welcome_screen", again)
        self.assertNotIn("show_first", again)
        self.assertEqual(json.loads(flag.read_text(encoding="utf-8"))["apps"], ["claude"])
        self.assertIn("welcome_screen", self.install_with_yes("opencode"))  # each app has its own first install

    def test_an_earlier_star_code_without_the_flag_counts_as_a_first_install(self):
        self.install_with_yes("claude")
        (self.home / ".star-code" / "welcomed.json").unlink()  # what an earlier Star Code leaves: no flag
        self.assertIn("welcome_screen", self.install_with_yes("claude"))
        self.assertNotIn("welcome_screen", self.install_with_yes("claude"))

    def test_replacing_an_older_install_still_counts_as_the_first_install(self):
        self.install_with_yes("claude")
        (self.home / ".star-code" / "welcomed.json").unlink()  # an older 0.4 build that did not finish its welcome
        result = self.install_with_yes("claude")
        self.assertIn(result["summary"], ("installed", "reinstalled", "replaced"))
        self.assertIn("welcome_screen", result)
        self.assertIn("show_first", result)

    def test_a_fresh_install_after_star_codes_own_uninstall_is_a_first_install_again(self):
        self.install_with_yes("claude")
        self.install_with_yes("opencode")
        flag = self.home / ".star-code" / "welcomed.json"
        removed = json.loads(self.run_installer("uninstall", "claude", {"CLAUDECODE": "1"}).stdout)
        self.assertEqual(removed["summary"], "removed")
        self.assertEqual(json.loads(flag.read_text(encoding="utf-8"))["apps"], ["opencode"])  # only that app forgotten
        again = self.install_with_yes("claude")
        self.assertIn("welcome_screen", again)
        self.assertIn("show_first", again)
        self.assertNotIn("welcome_screen", self.install_with_yes("opencode"))
        self.run_installer("uninstall", "claude", {"CLAUDECODE": "1"})
        self.run_installer("uninstall", "opencode", {"OPENCODE": "1"})
        self.assertFalse(flag.exists())  # nothing left to remember

    def test_the_private_terms_list_opens_on_each_apps_first_install_even_with_terms_from_another_app(self):
        sys.path.insert(0, str(ROOT))
        import install
        self.assertTrue(install.private_terms_editor_wanted(first=True, has_terms=True))  # e.g. Antigravity after Claude
        self.assertTrue(install.private_terms_editor_wanted(first=True, has_terms=False))
        self.assertTrue(install.private_terms_editor_wanted(first=False, has_terms=False))
        self.assertFalse(install.private_terms_editor_wanted(first=False, has_terms=True))  # a reinstall stays quiet
        self.assertTrue(install.private_terms_editor_wanted(first=False, has_terms=True, shown=False))  # never seen

    def test_the_flag_holds_no_personal_data(self):
        self.install_with_yes("claude")
        text = (self.home / ".star-code" / "welcomed.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(text), {"format": 1, "first_install_complete": True, "apps": ["claude"]})

    def install_with_yes(self, app):
        markers = {"claude": {"CLAUDECODE": "1"}, "opencode": {"OPENCODE": "1"}}[app]
        result = json.loads(self.run_installer("install", app, markers).stdout)
        if result["summary"] == "waiting for your yes":
            result = json.loads(self.run_installer("install", app, markers, "--approve", result["approval"]).stdout)
        return result


load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
