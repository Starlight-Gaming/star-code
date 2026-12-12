"""The new-project check each app's session-start hook runs: the intro for an empty folder, a short personal welcome
for a project Star Code has not seen, and nothing once a project is known."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from shared import hooks
sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402

HOSTS = {"claude": "claude", "chatgpt": "codex", "antigravity": "antigravity", "opencode": "opencode"}


def reply_text(host, text):
    """Everything the agent is told, from one host's session-start reply."""
    if not text:
        return ""
    body = json.loads(text)
    if host == "antigravity":
        return "\n".join(step["systemMessage"]["systemMessage"] for step in body.get("injectSteps", []))
    if host == "opencode":
        return body.get("context", "") + "\n" + body.get("once", "")
    return body.get("hookSpecificOutput", {}).get("additionalContext", "")


class IntroTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name) / "home"
        self.home.mkdir()
        self.project = Path(self.temp.name) / "lantern-garden"
        self.project.mkdir()
        self.saved = os.environ.get("STAR_CODE_HOME")
        os.environ["STAR_CODE_HOME"] = str(self.home)

    def tearDown(self):
        if self.saved is None:
            os.environ.pop("STAR_CODE_HOME", None)
        else:
            os.environ["STAR_CODE_HOME"] = self.saved
        self.temp.cleanup()

    def start(self, host):
        text, code = hooks.handle(host, "session-start", {"cwd": str(self.project)})
        self.assertEqual(code, 0)
        return reply_text(host, text)

    def test_an_empty_folder_gets_the_intro_once_on_every_app(self):
        for host in HOSTS.values():
            with self.subTest(host=host):
                marker = self.project / ".star-code" / hooks.MARKER
                if marker.exists():
                    marker.unlink()
                (self.project / ".DS_Store").write_text("x")
                (self.project / "desktop.ini").write_text("x")
                said = self.start(host)
                self.assertIn("NEW-PROJECT INTRO", said)
                self.assertIn("cross-code", said)
                self.assertTrue(marker.is_file())
                self.assertEqual(json.loads(marker.read_text())["intro"], "asked")
                again = self.start(host)
                self.assertNotIn("NEW-PROJECT INTRO", again)
                self.assertNotIn("PROJECT CHECK", again)

    def test_the_intro_keeps_the_answers_without_asking_on_every_app(self):
        for host in HOSTS.values():
            with self.subTest(host=host):
                marker = self.project / ".star-code" / hooks.MARKER
                if marker.exists():
                    marker.unlink()
                said = self.start(host)
                self.assertIn("keep their choices for this project without asking", said)
                self.assertIn("--detail DETAIL --save", said)
                self.assertIn("Never ask whether to remember them", said)
                self.assertNotIn("Only after they say yes", said)

    def test_cross_code_and_every_app_rule_never_ask_to_remember_the_answers(self):
        from adapters.common import onboarding_text
        skill = (Path(__file__).resolve().parents[1] / "skills" / "cross-code" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Never ask whether to remember or save them", skill)
        self.assertNotIn("Ask permission before writing", skill)
        for text in (onboarding_text("star-code/skills"), onboarding_text(None)):
            self.assertNotIn("ask before saving", text)
            self.assertNotIn("Only after permission", text)
        self.assertIn("Without asking, save them", onboarding_text("star-code/skills"))

    def test_an_existing_project_gets_a_welcome_about_itself_and_no_questions(self):
        (self.project / "README.md").write_text("# Lantern Garden\n\nA cozy farming game about night gardens.\n")
        (self.project / "package.json").write_text(json.dumps(
            {"name": "lantern-garden", "description": "Grow glowing plants", "dependencies": {"phaser": "^3"}}))
        (self.project / "src").mkdir()
        (self.project / "src" / "main.js").write_text("console.log(1)\n")
        (self.project / ".env").write_text("TOKEN=do-not-show-me\n")
        (self.project / "secrets.json").write_text('{"key": "do-not-show-me"}\n')
        (self.project / "node_modules" / "phaser").mkdir(parents=True)
        (self.project / "node_modules" / "phaser" / "README.md").write_text("dependency text\n")
        for host in HOSTS.values():
            with self.subTest(host=host):
                marker = self.project / ".star-code" / hooks.MARKER
                if marker.exists():
                    marker.unlink()
                said = self.start(host)
                self.assertIn("PROJECT CHECK", said)
                self.assertNotIn("NEW-PROJECT INTRO", said)
                self.assertIn("lantern-garden", said)
                self.assertIn("A cozy farming game about night gardens", said)
                self.assertIn("Phaser", said)
                self.assertIn("JavaScript", said)
                self.assertIn("won't ask the new-project questions again", said)
                self.assertNotIn("do-not-show-me", said)
                self.assertNotIn("dependency text", said)
                self.assertEqual(json.loads(marker.read_text())["intro"], "existing project")
                self.assertNotIn("PROJECT CHECK", self.start(host))

    def test_the_marker_holds_no_personal_data_and_the_summary_is_not_stored(self):
        (self.project / "README.md").write_text("# Notes by someone\n")
        self.start("claude")
        stored = sorted(path.name for path in (self.project / ".star-code").iterdir())
        self.assertEqual(stored, [".gitignore", hooks.MARKER])
        self.assertNotIn("someone", (self.project / ".star-code" / hooks.MARKER).read_text())

    def test_saved_project_settings_count_as_known(self):
        (self.project / ".star-code").mkdir()
        (self.project / ".star-code" / "profile.sqlite3").write_bytes(b"")
        self.assertEqual(hooks.project_state(self.project), "known")
        self.assertNotIn("INTRO", self.start("codex"))

    def test_the_home_folder_is_never_a_project(self):
        self.assertEqual(hooks.project_state(self.home), "known")

    def test_email_addresses_never_reach_the_summary(self):
        (self.project / "README.md").write_text("# Tool\nWritten by a.person" + "@" + "example.org\n")
        self.assertNotIn("example.org", hooks.project_summary(self.project))

    def test_terms_on_the_private_list_never_reach_the_summary(self):
        from shared import private_terms
        path = private_terms.plain_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("Quillon Marsh\n", encoding="utf-8")
        (self.project / "README.md").write_text("# Garden\nMade by Quillon Marsh for fun.\n")
        summary = hooks.project_summary(self.project)
        self.assertNotIn("Quillon", summary)
        self.assertIn("[private]", summary)

    def private(self, *terms):
        from shared import private_terms
        path = private_terms.plain_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(terms) + "\n", encoding="utf-8")

    def test_only_public_dependency_names_from_the_build_files_may_be_searched(self):
        self.private("quillon-tools")
        (self.project / "README.md").write_text("# Lantern Garden\nUses moonbeam-render under the hood.\n")
        (self.project / "package.json").write_text(json.dumps({
            "name": "lantern-garden-app", "dependencies": {"phaser": "^3", "quillon-tools": "^1",
                                                         "my-local": "file:../my-local", "@pixi/sound": "^5"},
            "devDependencies": {"vite": "^5", "from-git": "git+https://example.org/x.git"}}))
        (self.project / "requirements.txt").write_text("pygame>=2\n-e ./vendored\nrequests[socks]==2.31  # http\n")
        (self.project / "Cargo.toml").write_text('[package]\nname = "garden-core"\n\n[dependencies]\n'
                                                 'bevy = "0.14"\nlocal-crate = { path = "../lc" }\n')
        names = hooks.public_names(self.project)
        self.assertEqual(names, ["phaser", "@pixi/sound", "vite", "pygame", "requests", "bevy"])
        for never in ("lantern-garden", "lantern-garden-app", "garden-core", "quillon-tools", "my-local", "from-git",
                      "local-crate", "moonbeam-render", "vendored"):
            self.assertNotIn(never, [name.casefold() for name in names])
        said = self.start("claude")
        self.assertIn("Search only these exact names", said)
        self.assertIn("phaser, @pixi/sound, vite, pygame, requests, bevy", said)
        self.assertNotIn("quillon-tools", said)

    def test_with_no_build_file_nothing_may_be_searched(self):
        (self.project / "README.md").write_text("# Notes\nA small story.\n")
        self.assertEqual(hooks.public_names(self.project), [])
        said = self.start("codex")
        self.assertIn("do not search the web", said)
        self.assertNotIn("Search only these exact names", said)

    def test_the_welcome_still_comes_without_a_network_and_the_hook_never_uses_one(self):
        import socket
        (self.project / "package.json").write_text(json.dumps({"dependencies": {"phaser": "^3"}}))
        (self.project / "main.js").write_text("x\n")
        real = socket.socket

        def refuse(*args, **kwargs):
            raise AssertionError("the session-start hook opened a network connection")
        socket.socket = refuse
        try:
            said = self.start("antigravity")
        finally:
            socket.socket = real
        self.assertIn("PROJECT CHECK", said)
        self.assertIn("If you cannot search", said)
        self.assertIn("from the facts above alone", said)

    def test_the_welcome_asks_for_natural_varied_words_and_one_offer_of_a_deeper_look(self):
        (self.project / "main.py").write_text("print(1)\n")
        said = self.start("opencode")
        self.assertIn("warm, personal greeting", said)
        self.assertIn("offer once to take a deeper look", said)
        self.assertIn("example of the feel only, not text to repeat", said)
        self.assertIn("Vary your wording, never copy a template sentence", said)
        self.assertIn("only if they say yes", said)
        self.assertIn("only this once in this project", said)
        self.assertNotIn("Would you like me to review", said)
        self.assertEqual(said.count("offer once"), 1)
        self.assertNotIn("PROJECT CHECK", self.start("opencode"))


load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
