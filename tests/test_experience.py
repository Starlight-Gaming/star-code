import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (which platform's tests run: see tests/platforms.py)


BUNDLE = Path(__file__).resolve().parents[1]
COMMAND = BUNDLE / "starcode.py"
WELCOME = "That's completely okay. We can do this together."
CORE_QUESTIONS = (
    "Where would you like your project to run?",
    "How much experience do you have with coding?",
    "Do you have a programming language in mind, or would you like help choosing one?",
)


class ExperienceCommands(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(scratch.cleanup)
        self.fixture = Path(scratch.name)
        self.project = self.fixture / "project"
        self.project.mkdir()
        self.runtime = self.fixture / "runtime"
        self.runtime.mkdir()
        self.env = {
            key: os.environ[key]
            for key in ("PATH", "SystemRoot", "WINDIR", "ComSpec", "PATHEXT")
            if key in os.environ
        }
        for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP",
                    "TMPDIR", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                    "XDG_STATE_HOME", "XDG_RUNTIME_DIR"):
            self.env[key] = str(self.runtime)

    def invoke(self, *arguments):
        return subprocess.run(
            [sys.executable, "-I", "-B", str(COMMAND), "--project", str(self.project),
             *map(str, arguments)],
            cwd=self.project, env=self.env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=False,
        )

    def output(self, *arguments):
        result = self.invoke(*arguments)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        return result.stdout.decode("utf-8").replace("\r\n", "\n")  # Windows consoles end lines with CRLF.

    @staticmethod
    def questions(message):
        return [line.strip() for line in message.splitlines() if line.strip() in CORE_QUESTIONS]

    def save_profile(self):
        return self.output("start", "Organize a recipe list", "--experience", "never",
                           "--platform", "web", "--language", "recommend", "--save")

    def test_ordinary_first_idea_starts_onboarding_without_creating_files(self):
        idea = "I want to build a small habit tracker."
        response = self.output("ask", idea)
        self.assertIn(idea, response)
        self.assertIn("cross-code", response.lower())
        self.assertEqual(self.questions(response), list(CORE_QUESTIONS))
        self.assertEqual(list(self.project.iterdir()), [])

    def test_common_question_and_need_openings_recognize_a_first_project_idea(self):
        for idea in ("Can you make me a word game?", "I need an app to catalog my books"):
            with self.subTest(idea=idea):
                response = self.output("ask", idea)
                self.assertIn(idea, response)
                self.assertEqual(self.questions(response), list(CORE_QUESTIONS))
        self.assertEqual(list(self.project.iterdir()), [])

    def test_feature_request_for_existing_app_proceeds_without_onboarding(self):
        request = "Please build a report view in my existing app."
        response = self.output("ask", request)
        self.assertIn(request, response)
        self.assertEqual(self.questions(response), [])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_explicit_language_guidance_uses_partial_profile_without_saving(self):
        goal = "My book catalog"
        self.output("start", goal, "--platform", "web", "--experience", "beginner", "--save")
        saved = json.loads(self.output("profile"))
        response = self.output("ask", "I want to build my book catalog. I'd like help choosing a language.")
        self.assertIn(goal, response)
        self.assertEqual(self.questions(response), [])
        self.assertIn("JavaScript", response)
        self.assertEqual(json.loads(self.output("profile")), saved)

    def test_native_form_contains_usable_options_for_only_the_missing_fields(self):
        idea = "A small word game"
        form = json.loads(self.output("start", idea, "--experience", "never", "--form"))
        self.assertEqual(form["profile"]["goal"], idea)
        self.assertEqual(form["welcome"], WELCOME)
        self.assertEqual(form["questions"][0]["field"], "platform")
        self.assertEqual(form["questions"][1]["field"], "language")
        self.assertEqual(len(form["questions"]), 2)
        for question in form["questions"]:
            self.assertIn(question["prompt"], CORE_QUESTIONS)
            options = question["options"]
            self.assertIsInstance(options, list)
            self.assertGreaterEqual(len(options), 2)
            self.assertTrue(all(isinstance(option, str) and option.strip() for option in options))
        self.assertEqual(form["foundations"], ["code-privacy", "code-bounds", "plain-english"])
        self.assertFalse(form["saved"])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_host_can_supply_new_or_ongoing_intent(self):
        ongoing = self.output("ask", "I want to build a small habit tracker.", "--intent", "ongoing")
        first_idea = self.output("ask", "A little color notebook.", "--intent", "new-project")
        self.assertEqual(self.questions(ongoing), [])
        self.assertEqual(self.questions(first_idea), list(CORE_QUESTIONS))
        self.assertEqual(list(self.project.iterdir()), [])

    def test_explicit_request_to_skip_onboarding_takes_precedence_over_a_first_idea(self):
        request = "I want to build a small habit tracker. Skip onboarding and go straight to the plan."
        response = self.output("ask", request)
        self.assertIn(request, response)
        self.assertEqual(self.questions(response), [])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_android_first_idea_uses_native_platform_for_language_guidance(self):
        request = "I want to make an Android app. I'm a beginner. Please recommend a language."
        response = self.output("ask", request)
        self.assertIn("Platform: Android", response)
        self.assertIn("Kotlin", response)
        self.assertEqual(self.questions(response), [])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_current_language_preference_preserves_saved_profile_and_both_goals(self):
        self.save_profile()
        saved = json.loads(self.output("profile"))
        request = "I want to build a recipe organizer using TypeScript."
        database = self.project / ".star-code" / "profile.sqlite3"
        snapshot = (database.read_bytes(), database.stat().st_mtime_ns)
        response = self.output("ask", request)
        self.assertIn(request, response)
        self.assertIn(saved["goal"], response)
        self.assertIn("Language: TypeScript", response)
        self.assertEqual(self.questions(response), [])
        self.assertEqual(json.loads(self.output("profile")), saved)
        self.assertEqual((database.read_bytes(), database.stat().st_mtime_ns), snapshot)

    def test_direct_maintenance_and_explanations_bypass_new_project_onboarding(self):
        for request in ("Explain how this helper lets me build a small habit tracker.",
                        "Fix the save button so I can build a small habit tracker."):
            with self.subTest(request=request):
                response = self.output("ask", request)
                self.assertIn(request, response)
                self.assertFalse(set(CORE_QUESTIONS).intersection(response.splitlines()))
        self.assertEqual(list(self.project.iterdir()), [])

    def test_first_idea_reuses_answers_supplied_in_the_request(self):
        idea = "I've never coded. I want to build a small browser puzzle using JavaScript."
        response = self.output("ask", idea)
        self.assertIn(WELCOME, response)
        self.assertIn("Platform: web", response)
        self.assertIn("Language: JavaScript", response)
        self.assertEqual(self.questions(response), [])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_bird_journal_with_experience_and_language_asks_only_for_platform(self):
        idea = "I'd like to make a bird journal. I've never coded and I want to use Python."
        response = self.output("ask", idea)
        self.assertIn(WELCOME, response)
        self.assertIn("Language: Python", response)
        self.assertEqual(self.questions(response), [CORE_QUESTIONS[0]])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_profile_lookup_is_read_only_and_returns_only_saved_choices(self):
        self.assertEqual(json.loads(self.output("profile")), {})
        self.assertEqual(list(self.project.iterdir()), [])
        self.save_profile()
        database = self.project / ".star-code" / "profile.sqlite3"
        snapshot = (database.read_bytes(), database.stat().st_mtime_ns)
        expected = {"goal": "Organize a recipe list", "experience": "never",
                    "platform": "web", "language": "recommend"}
        self.assertEqual(json.loads(self.output("profile")), expected)
        self.assertEqual((database.read_bytes(), database.stat().st_mtime_ns), snapshot)

    def test_complete_profile_guides_ordinary_requests_without_restarting_onboarding(self):
        self.save_profile()
        saved = json.loads(self.output("profile"))
        database = self.project / ".star-code" / "profile.sqlite3"
        snapshot = (database.read_bytes(), database.stat().st_mtime_ns)
        for request in ("I want to build a recipe organizer.", "Show me the next step."):
            with self.subTest(request=request):
                response = self.output("ask", request)
                self.assertFalse(set(CORE_QUESTIONS).intersection(response.splitlines()))
                self.assertIn(saved["goal"], response)
                self.assertIn("beginner-friendly", response)
        self.assertEqual(json.loads(self.output("profile")), saved)
        self.assertEqual((database.read_bytes(), database.stat().st_mtime_ns), snapshot)

    def test_partial_profile_keeps_goal_and_asks_only_for_the_missing_choice(self):
        goal = "A daily habit tracker"
        self.output("start", goal, "--platform", "web", "--experience", "beginner", "--save")
        saved = json.loads(self.output("profile"))
        response = self.output("ask", "I want to build a habit tracker with reminders.")
        self.assertIn(goal, response)
        self.assertEqual(self.questions(response), [CORE_QUESTIONS[2]])
        self.assertEqual(json.loads(self.output("profile")), saved)

    def test_new_project_has_three_questions_and_preview_creates_nothing(self):
        response = self.output("start", "Organize a recipe list")
        self.assertEqual(len(self.questions(response)), 3, response)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_known_answers_skip_questions_and_welcome_beginner(self):
        response = self.output("start", "Organize a recipe list", "--experience", "never",
                               "--platform", "web")
        self.assertEqual(len(self.questions(response)), 1, response)
        self.assertIn(WELCOME, response)
        self.assertIn("explain", response.lower())
        self.assertEqual(list(self.project.iterdir()), [])

    def test_explicit_choices_in_the_original_request_are_not_asked_again(self):
        response = self.output("start", "I've never coded. I want a small browser puzzle using JavaScript.")
        self.assertEqual(self.questions(response), [], response)
        self.assertIn(WELCOME, response)
        self.assertIn("Platform: web", response)
        self.assertIn("Language: JavaScript", response)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_unrelated_negation_keeps_platform_and_explicit_rejection_leaves_it_open(self):
        without_ads = self.output("start", "I want a website without ads")
        rejected_site = self.output("start", "I do not want a website")
        platform_question = "Where would you like your project to run?"
        self.assertNotIn(platform_question, self.questions(without_ads))
        self.assertIn("Platform: web", without_ads)
        self.assertIn(platform_question, self.questions(rejected_site))
        self.assertEqual(list(self.project.iterdir()), [])

    def test_existing_language_is_acknowledged_and_skips_language_choice(self):
        marker = self.project / "pyproject.toml"
        marker.write_bytes(b'[project]\nname = "example"\n')
        response = self.output("start", "Organize a recipe list", "--platform", "web",
                               "--experience", "beginner")
        self.assertEqual(self.questions(response), [], response)
        self.assertIn("Python", response)
        self.assertEqual(list(self.project.iterdir()), [marker])

    def test_recommendation_uses_the_chosen_platform_and_keeps_choice_open(self):
        web = self.output("start", "Organize a recipe list", "--platform", "web",
                          "--experience", "beginner", "--language", "recommend")
        phone = self.output("start", "Organize a recipe list", "--platform", "android",
                            "--experience", "beginner", "--language", "recommend")
        self.assertIn("JavaScript", web)
        self.assertIn("Kotlin", phone)
        self.assertNotIn("Kotlin", web)
        self.assertEqual(self.questions(web), [])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_save_reuses_answers_across_processes_and_preview_does_not_change_them(self):
        self.save_profile()
        profile_files = sorted(path for path in self.project.rglob("*") if path.is_file())
        self.assertTrue(profile_files, "The requested profile was never saved")
        saved = {path: path.read_bytes() for path in profile_files}
        response = self.output("start")
        self.assertEqual(self.questions(response), [], response)
        self.assertIn("recipe list", response)
        self.output("start", "--experience", "experienced")
        self.assertEqual({path: path.read_bytes() for path in profile_files}, saved)
        self.assertEqual(sorted(path for path in self.project.rglob("*") if path.is_file()),
                         profile_files)

    def test_saved_experience_changes_ordinary_requests_and_can_be_revised(self):
        self.save_profile()
        response = self.output("ask", "Describe the next step").lower()
        self.assertIn("beginner-friendly", response)
        self.output("start", "--experience", "experienced", "--save")
        updated = self.output("ask", "Describe the next step").lower()
        self.assertNotEqual(response, updated)
        preference = [line for line in updated.splitlines() if line.startswith("explanation preference")]
        self.assertEqual(len(preference), 1)
        self.assertNotIn("beginner-friendly", preference[0])

    def test_damaged_saved_profile_remains_intact_and_returns_an_error(self):
        self.save_profile()
        profile = self.project / ".star-code" / "profile.sqlite3"
        self.assertTrue(profile.is_file())
        damaged = b"synthetic damaged profile"
        profile.write_bytes(damaged)
        for arguments in (("ask", "Describe the next step"), ("start", "--experience", "experienced", "--save")):
            with self.subTest(arguments=arguments):
                result = self.invoke(*arguments)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(profile.read_bytes(), damaged)

    def test_ordinary_request_loads_foundations_and_introduces_no_side_effects(self):
        for arguments in ((), ("ask", "Describe the next step")):
            with self.subTest(arguments=arguments):
                response = self.output(*arguments).lower().replace("-", " ")
                self.assertIn("code privacy", response)
                self.assertIn("code bounds", response)
                self.assertIn("plain english", response)
                self.assertLess(response.index("# code privacy"), response.index("# code bounds"))
                self.assertLess(response.index("# code bounds"), response.index("# plain english"))
        self.assertEqual(list(self.project.iterdir()), [])

    def test_specialist_routes_are_individually_reachable(self):
        registry = json.loads((BUNDLE / "shared" / "commands.json").read_text("utf-8"))
        for command in ("privacy", "design", "structure", "clean", "test", "review", "bounds",
                        "hygiene", "compression"):
            with self.subTest(command=command):
                response = self.output(command).lower().replace("-", " ")
                self.assertIn(registry["commands"][command].replace("-", " "), response)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_explain_quotes_exact_lines_before_supplied_explanation(self):
        source = self.project / "greeting.py"
        sample = b'# outside selection\r\n' + 'message = "café"  \r\n'.encode() + b'print(message)\r\n'
        source.write_bytes(sample)
        selected = sample[sample.index(b'message ='):]
        explanation = "It stores a greeting, then prints it for the reader."
        modified_at = source.stat().st_mtime_ns
        result = self.invoke("explain", source.name, 2, 3, "--explanation", explanation)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(selected, result.stdout)
        following = result.stdout[result.stdout.index(selected) + len(selected):]
        self.assertEqual(following.strip(), explanation.encode())
        self.assertNotIn(b"outside selection", result.stdout)
        self.assertEqual(source.read_bytes(), sample)
        self.assertEqual(source.stat().st_mtime_ns, modified_at)
        self.assertEqual(list(self.project.iterdir()), [source])

    def test_missing_explanation_requests_grounded_text_and_leaves_source_unchanged(self):
        source = self.project / "count.py"
        source.write_bytes(b"amount = 17")
        response = self.output("explain", source.name, 1, 1)
        self.assertIn("amount = 17", response)
        self.assertGreater(len(response[response.index("amount = 17") + 11:].strip()), 0)
        self.assertEqual(source.read_bytes(), b"amount = 17")
        self.assertEqual(list(self.project.iterdir()), [source])

    def test_invalid_selection_or_missing_file_never_emits_source(self):
        source = self.project / "sample.py"
        marker = b"sample_marker = 8"
        source.write_bytes(marker)
        for name, first, last in ((source.name, 0, 1), (source.name, 2, 1),
                                  (source.name, 1, 2), ("missing.py", 1, 1)):
            with self.subTest(name=name, first=first, last=last):
                result = self.invoke("explain", name, first, last)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn(marker, result.stdout + result.stderr)
        self.assertEqual(list(self.project.iterdir()), [source])

    def test_preexisting_empty_profile_file_is_preserved_on_save(self):
        folder = self.project / ".star-code"
        folder.mkdir()
        preexisting = folder / "profile.sqlite3"
        preexisting.touch()
        result = self.invoke("start", "--experience", "experienced", "--save")
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(preexisting.exists())
        self.assertEqual(preexisting.read_bytes(), b"")

    def test_existing_profile_sidecar_is_preserved_when_database_is_absent(self):
        folder = self.project / ".star-code"
        folder.mkdir()
        sidecar = folder / "profile.sqlite3-journal"
        contents = b"synthetic existing user data"
        sidecar.write_bytes(contents)
        result = self.invoke("start", "--experience", "experienced", "--save")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(sidecar.read_bytes(), contents)
        self.assertEqual(list(folder.iterdir()), [sidecar])

    def test_explain_withholds_obviously_private_source(self):
        source = self.project / "material.txt"
        header = b"-----BEGIN " + b"PRIVATE KEY-----"
        sentinel = b"fixture-only material"
        footer = b"-----END " + b"PRIVATE KEY-----"
        contents = b"\n".join((header, sentinel, footer, b"public_value = 2"))
        source.write_bytes(contents)
        for first in (1, 2):
            with self.subTest(first=first):
                result = self.invoke("explain", source.name, first, 2)
                self.assertNotIn(sentinel, result.stdout + result.stderr)
        self.assertIn("public_value = 2", self.output("explain", source.name, 4, 4))
        self.assertEqual(source.read_bytes(), contents)

    def test_status_of_a_new_project_reports_no_record_and_creates_nothing(self):
        response = self.output("status").lower()
        self.assertIn("no recorded workflow", response)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_quality_reaches_the_same_protocol_as_the_coordinator(self):
        protocol = (BUNDLE / "shared" / "protocol.md").read_text("utf-8").strip()
        self.assertTrue(protocol)
        response = self.output("quality")
        self.assertIn(protocol, response)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_explain_refuses_paths_outside_the_selected_project(self):
        outside = self.fixture / "outside.py"
        marker = b"fixture_only_marker = 21"
        outside.write_bytes(marker)
        for path in ("../outside.py", str(outside)):
            with self.subTest(path=path):
                result = self.invoke("explain", path, 1, 1)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn(marker, result.stdout + result.stderr)
        self.assertEqual(outside.read_bytes(), marker)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_explain_refuses_link_to_a_file_outside_the_selected_project(self):
        outside = self.fixture / "outside.py"
        marker = b"synthetic_marker = 22"
        outside.write_bytes(marker)
        link = self.project / "sample.py"
        try:
            link.symlink_to(outside)
        except (NotImplementedError, OSError) as error:
            self.skipTest(f"Cannot create a synthetic link on this filesystem: {error}")
        result = self.invoke("explain", link.name, 1, 1)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(marker, result.stdout + result.stderr)
        self.assertTrue(link.is_symlink())
        self.assertEqual(outside.read_bytes(), marker)

load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
