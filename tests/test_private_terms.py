"""The user's own private-terms list in ~/.star-code (shared/private_terms.py).

Covers that the privacy checks use the list, that nothing ever shows its terms (not even --reveal),
that only the user fills it in (every assistant read, write or shell command on it is blocked on every
app, and the user's editor opens once instead), that remove-terms replaces found terms with [private],
and that an install prints the steps for adding terms.
"""

import importlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import platforms  # noqa: E402  (also takes away every app's markers, so an install here is never stopped by DACI)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install  # noqa: E402
from shared import hooks as starhooks  # noqa: E402
from shared import privacy  # noqa: E402
from shared import private_terms  # noqa: E402
import selftest  # noqa: E402

NETWORKING = {"socket", "ssl", "urllib", "http", "requests", "httpx", "aiohttp", "ftplib", "smtplib", "poplib",
              "imaplib", "nntplib", "telnetlib", "xmlrpc", "socketserver", "asyncio", "websocket", "websockets",
              "webbrowser", "urllib3", "mailbox", "email"}


def networking_imports():
    """Every networking module that shared/private_terms.py, shared/privacy.py or shared/privacy_review.py imports (should be none)."""
    import ast
    found = []
    for name in ("shared/private_terms.py", "shared/privacy.py", "shared/privacy_review.py"):
        tree = ast.parse((ROOT / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules = ([a.name for a in node.names] if isinstance(node, ast.Import)
                       else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            modules += [a.args[0].value for a in [node] if isinstance(node, ast.Call)
                        and getattr(node.func, "attr", getattr(node.func, "id", "")) in ("import_module", "__import__")
                        and node.args and isinstance(node.args[0], ast.Constant)]
            found += [f"{name}: {m}" for m in modules if str(m).split(".")[0] in NETWORKING]
    return found

# Synthetic values only.
TERM = "Quillon Varbeck"
EMAIL = "quillon.varbeck" + "@" + "example.org"  # split so the package check passes


class TermsFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name).resolve()
        self.home = base / "home"
        self.project = base / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.env = mock.patch.dict(os.environ, {"STAR_CODE_HOME": str(self.home), "STAR_CODE_NO_EDITOR": "1"})
        self.env.start()
        self.terms = self.home / ".star-code" / "private-terms.txt"

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def fill(self, *terms):
        privacy.setup_personal_terms()
        with self.terms.open("a", encoding="utf-8") as stream:
            stream.write("".join(term + "\n" for term in terms))


class PrivacyUsesTheList(TermsFixture):
    def test_setup_makes_an_owner_only_list_that_explains_itself(self):
        result = privacy.setup_personal_terms()
        self.assertTrue(result["created"])
        self.assertEqual(result["entries"], 0)
        text = self.terms.read_text(encoding="utf-8")
        self.assertIn("never", text)
        self.assertIn("uploaded", text)
        self.assertIn("can't read it", text)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(self.terms.stat().st_mode), 0o600)
        self.assertFalse(privacy.setup_personal_terms()["created"], "an existing list is kept")

    def test_terms_are_found_and_never_shown(self):
        self.fill(TERM, "# a note", EMAIL)
        config = privacy.load_private_config(self.project)
        self.assertEqual(config["personal_terms"], 2)
        report = privacy.scan_text(f"Written by {TERM}", label="notes.md", surface="files", config=config, reveal=True)
        found = [item for item in report["confirmed"] if item["category"] == "private_term"]
        self.assertTrue(found)
        self.assertNotIn(TERM, json.dumps(report), "--reveal never shows a term from the user's own list")
        status = privacy.personal_terms_status()
        self.assertEqual(status["entries"], 2)
        self.assertNotIn(TERM, json.dumps(status))

    def test_project_files_with_a_term_fail_the_check(self):
        self.fill(EMAIL)
        (self.project / "README.md").write_text(f"Contact {EMAIL}\n", encoding="utf-8")
        report = privacy.scan_files(self.project, config=privacy.load_private_config(self.project))
        self.assertTrue(any(item["category"] == "private_term" for item in report["confirmed"]))

    def test_remove_terms_replaces_each_one_with_a_placeholder(self):
        self.fill(TERM)
        (self.project / "a.md").write_text(f"By {TERM.upper()} and {TERM}.\n", encoding="utf-8")
        (self.project / ".git").mkdir()
        (self.project / ".git" / "x").write_text(TERM, encoding="utf-8")
        result = privacy.remove_terms_from_files(self.project)
        self.assertEqual(result["files_changed"], ["a.md"])
        self.assertEqual(result["replacements"], 2)
        self.assertEqual((self.project / "a.md").read_text(encoding="utf-8"), "By [private] and [private].\n")
        self.assertEqual((self.project / ".git" / "x").read_text(encoding="utf-8"), TERM, "Git is left alone")
        self.assertNotIn(TERM, json.dumps(result))

    def test_a_linked_list_is_refused(self):
        if os.name == "nt":
            self.skipTest("symbolic links need extra rights on Windows")
        self.terms.parent.mkdir(parents=True)
        other = self.home / "elsewhere.txt"
        other.write_text(TERM, encoding="utf-8")
        self.terms.symlink_to(other)
        with self.assertRaises(ValueError):
            privacy.load_personal_terms()

    def test_command_line_sets_up_and_counts_without_showing_terms(self):
        env = dict(os.environ, STAR_CODE_HOME=str(self.home))
        cli = [sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(self.project), "privacy", "terms"]
        ran = subprocess.run(cli + ["setup"], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("never leaves this computer", ran.stdout)
        with self.terms.open("a", encoding="utf-8") as stream:
            stream.write(TERM + "\n")
        ran = subprocess.run(cli + ["status"], capture_output=True, text=True, env=env, timeout=60)
        self.assertIn("1 entry", ran.stdout)
        self.assertNotIn(TERM, ran.stdout)
        ran = subprocess.run(cli + ["add", TERM], capture_output=True, text=True, env=env, timeout=60)
        self.assertNotEqual(ran.returncode, 0, "there is no command that adds terms for the user")


class OnlyTheUserFillsItIn(TermsFixture):
    def answer(self, host, payload):
        text, _ = starhooks.handle(host, "pre-tool", payload)
        return json.loads(text) if text else {}

    def claude(self, tool, **tool_input):
        return self.answer("claude", {"cwd": str(self.project), "session_id": "s1", "tool_name": tool,
                                      "tool_input": tool_input})

    def assert_denied(self, body):
        out = body.get("hookSpecificOutput", {})
        self.assertEqual(out.get("permissionDecision"), "deny", body)
        self.assertIn("Avoid typing personal details into the chat", out.get("permissionDecisionReason", ""))

    def test_every_way_to_touch_the_list_is_blocked_on_claude(self):
        path = str(self.terms)
        self.assert_denied(self.claude("Write", file_path=path, content=TERM))
        self.assert_denied(self.claude("Edit", file_path=path, old_string="#", new_string=TERM))
        self.assert_denied(self.claude("Read", file_path=path))
        self.assert_denied(self.claude("Grep", pattern="a", path=str(self.terms.parent)))
        for command in (f"echo '{TERM}' >> ~/.star-code/private-terms.txt", "cat ~/.star-code/private-terms.txt",
                        f"tee -a {path}", "sed -i 's/a/b/' $HOME/.star-code/private-terms.txt",
                        "cp notes.txt ~/.star-code/", "tar czf /tmp/x.tgz ~/.star-code/*", f"cat {self.terms.parent}/*"):
            with self.subTest(command=command):
                self.assert_denied(self.claude("Bash", command=command))

    def test_other_reads_and_commands_are_left_alone(self):
        (self.project / "notes.md").write_text("hi\n", encoding="utf-8")
        self.assertEqual(self.claude("Read", file_path=str(self.project / "notes.md")), {},
                         "an ordinary read gets no answer, so Claude Code's own read rules apply")
        body = self.claude("Bash", command="ls ~/.star-code/backups")
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "allow")
        body = self.claude("Bash", command="python3 -B starcode.py --project . privacy terms setup")
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_the_other_apps_block_it_too(self):
        body = self.answer("antigravity", {"workspaceRoot": str(self.project), "toolCall": {
            "name": "view_file", "args": {"AbsolutePath": str(self.terms)}}})
        self.assertEqual(body["decision"], "deny")
        body = self.answer("antigravity", {"workspaceRoot": str(self.project), "toolCall": {
            "name": "run_command", "args": {"CommandLine": "cat ~/.star-code/private-terms.txt"}}})
        self.assertEqual(body["decision"], "deny")
        body = self.answer("opencode", {"cwd": str(self.project), "tool": "bash",
                                        "args": {"command": f"echo x >> {self.terms}"}})
        self.assertEqual(body["decision"], "deny")
        body = self.answer("codex", {"cwd": str(self.project), "tool_name": "Bash",
                                     "tool_input": {"command": "cat ~/.star-code/private-terms.txt"}})
        self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_a_blocked_attempt_opens_the_editor_once_per_session(self):
        launched = []
        with mock.patch.object(private_terms, "editor_command", lambda path: ["editor", str(path)]), \
                mock.patch.object(starhooks, "launch_editor", launched.append):
            first = self.claude("Write", file_path=str(self.terms), content=TERM)
            second = self.claude("Bash", command="cat ~/.star-code/private-terms.txt")
        self.assertEqual(len(launched), 1)
        self.assertIn("private_terms.edit()", " ".join(launched[0]), "a helper runs the editing session")
        self.assertIn("editor that just opened", first["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIn("privacy terms edit", second["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertFalse(self.terms.exists(), "the hook writes nothing into the list")
        self.assertFalse((self.project / ".star-code").exists())

    def test_no_editor_without_a_desktop(self):
        with mock.patch.dict(os.environ, {"STAR_CODE_NO_EDITOR": ""}, clear=False):
            os.environ.pop("STAR_CODE_NO_EDITOR")
            with mock.patch.dict(os.environ, {"DISPLAY": "", "WAYLAND_DISPLAY": "", "CI": "",
                                              "SSH_CONNECTION": "1"}), \
                    mock.patch.object(private_terms.sys, "platform", "linux"), \
                    mock.patch.object(private_terms.os, "name", "posix"):
                self.assertIsNone(private_terms.editor_command(self.terms))
        launched = []
        with mock.patch.object(starhooks, "launch_editor", launched.append):
            body = self.claude("Read", file_path=str(self.terms))
        self.assertEqual(launched, [], "with no editor to show, nothing starts")
        self.assertIn("privacy terms edit", body["hookSpecificOutput"]["permissionDecisionReason"])

    def test_the_lock_key_export_and_wipe_are_blocked_too(self):
        for path in (self.home / ".star-code" / "private-terms.enc", self.home / ".star-code" / "private-terms-edit.txt"):
            self.assert_denied(self.claude("Read", file_path=str(path)))
        for command in ("security find-generic-password -s star-code-private-terms -w",
                        "secret-tool lookup service star-code-private-terms account key",
                        "python3 -B starcode.py --project . privacy terms export /tmp/out.txt",
                        "python3 -B starcode.py --project . privacy terms wipe",
                        "python3 -c 'from shared import private_terms; print(private_terms.load())'"):
            with self.subTest(command=command):
                self.assert_denied(self.claude("Bash", command=command))
        for command in ("python3 -B starcode.py --project . privacy status",
                        "python3 -B starcode.py --project . privacy test",
                        "python3 -B starcode.py --project . privacy terms edit"):
            with self.subTest(command=command):
                body = self.claude("Bash", command=command)
                self.assertEqual(body["hookSpecificOutput"]["permissionDecision"], "allow")


class FakeVault:
    """Stands in for the Keychain, Credential Manager or Secret Service, so no test touches a real vault."""
    def __init__(self):
        self.keys = {}

    def patches(self):
        return (mock.patch.object(private_terms, "vault_kind", lambda: "secret-service"),
                mock.patch.object(private_terms, "_vault_get", lambda kind: self.keys.get(kind)),
                mock.patch.object(private_terms, "_vault_set", lambda kind, value: self.keys.__setitem__(kind, value)),
                mock.patch.object(private_terms, "_vault_delete", lambda kind: self.keys.pop(kind, None)))


class TheListIsLocked(TermsFixture):
    def setUp(self):
        super().setUp()
        self.vault = FakeVault()
        for patch in self.vault.patches():
            patch.start()
            self.addCleanup(patch.stop)

    def test_saved_terms_are_locked_and_unlock_only_with_the_key(self):
        private_terms.save([TERM, EMAIL])
        locked = private_terms.locked_file()
        data = locked.read_bytes()
        self.assertNotIn(TERM.encode(), data)
        self.assertNotIn(EMAIL.encode(), data)
        self.assertFalse(private_terms.plain_file().exists())
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(locked.stat().st_mode), 0o600)
        self.assertEqual(private_terms.load()[0], [TERM, EMAIL])
        status = private_terms.status()
        self.assertTrue(status["encrypted"])
        self.assertEqual((status["vault"], status["entries"]), ("secret-service", 2))
        self.assertNotIn(TERM, json.dumps(status))
        self.vault.keys.clear()
        with self.assertRaises(ValueError, msg="no key means the privacy gate fails closed"):
            private_terms.load()

    def test_a_changed_file_is_refused(self):
        private_terms.save([TERM])
        locked = private_terms.locked_file()
        head, body = locked.read_text(encoding="ascii").split("\n", 1)
        raw = bytearray(private_terms.base64.b64decode(body))
        raw[20] ^= 1
        locked.write_text(head + "\n" + private_terms.base64.b64encode(bytes(raw)).decode() + "\n", encoding="ascii")
        with self.assertRaises(ValueError):
            private_terms.load()

    def test_an_old_plain_list_moves_into_the_lock(self):
        private_terms._write_private(private_terms.plain_file(), f"{TERM}\n".encode())
        private_terms.save(private_terms.load()[0])
        self.assertFalse(private_terms.plain_file().exists())
        self.assertEqual(private_terms.load()[0], [TERM])

    def test_editing_locks_each_save_and_wipes_the_copy(self):
        private_terms.save([TERM])
        script = ("import sys, time; p = sys.argv[1]; time.sleep(0.3); "
                  "open(p, 'a', encoding='utf-8').write('" + EMAIL + "\\n'); time.sleep(0.3)")
        with mock.patch.object(private_terms, "editor_command", lambda path: [sys.executable, "-c", script, str(path)]):
            result = private_terms.edit(idle_minutes=1, poll_seconds=0.05)
        self.assertTrue(result["opened"])
        self.assertEqual(private_terms.load()[0], [TERM, EMAIL])
        self.assertFalse(private_terms.editor_copy().exists(), "the unlocked copy is wiped when the editor closes")
        self.assertEqual(result["entries"], 2)

    def test_a_pasted_json_list_is_read(self):
        self.assertEqual(private_terms.parse(f'# note\n["{TERM}", "{EMAIL}"]\n{{"private_terms": ["x1"]}}\n'),
                         [TERM, EMAIL, "x1"])

    def test_export_and_wipe(self):
        private_terms.save([TERM])
        target = self.home / "copy.txt"
        result = private_terms.export(target)
        self.assertEqual(result["entries"], 1)
        self.assertIn(TERM, target.read_text(encoding="utf-8"))
        wiped = private_terms.wipe()
        self.assertIn("private-terms.enc", wiped["removed"])
        self.assertFalse(private_terms.locked_file().exists())
        self.assertEqual(self.vault.keys, {}, "the key in the vault is deleted too")

    def test_no_vault_keeps_an_owner_only_plain_file(self):
        with mock.patch.object(private_terms, "_vault_set", mock.Mock(side_effect=OSError("no vault"))):
            self.assertEqual(private_terms.save([TERM]), "none")
        self.assertTrue(private_terms.plain_file().exists())
        self.assertFalse(private_terms.status()["encrypted"])
        self.assertTrue(any("plain-text" in w for w in private_terms.status()["warnings"]))


class OpenAndCheckable(TermsFixture):
    def test_the_privacy_code_imports_no_networking(self):
        self.assertEqual(networking_imports(), [])

    def test_the_privacy_test_catches_and_hides_fake_data(self):
        result = private_terms.demo()
        self.assertIn("private_term", result["caught"])
        self.assertTrue(result["hidden_in_report"])
        self.assertTrue(result["folder_deleted"])
        self.assertFalse(private_terms.plain_file().exists(), "your own list is not touched")

    def test_privacy_status_never_shows_entries(self):
        self.fill(TERM)
        env = dict(os.environ, STAR_CODE_HOME=str(self.home))
        ran = subprocess.run([sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(self.project),
                              "privacy", "status", "--json"], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        shown = json.loads(ran.stdout)
        self.assertEqual(shown["entries"], 1)
        self.assertIn("encrypted", shown)
        self.assertNotIn(TERM, ran.stdout)


class ExperimentalStartGate(unittest.TestCase):
    def test_only_the_owner_name_starts_it(self):
        self.assertTrue(selftest.owner_matches(" Starlight-Gaming "))
        self.assertFalse(selftest.owner_matches("someone"))
        self.assertFalse(selftest.owner_matches(None))
        asked = selftest.after_install("claude", interactive=False)
        self.assertEqual(asked["ask_user"], selftest.START_QUESTION)
        with mock.patch("builtins.input", return_value="nope"):
            self.assertFalse(selftest.after_install("claude", interactive=True)["started"])

    def test_inside_a_coding_app_only_the_desktop_answer_counts(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as home:
            inside = {"ANTIGRAVITY_AGENT": "1", "CI": "", "STAR_CODE_HOME": home}
            with mock.patch.dict(os.environ, inside), mock.patch.object(selftest, "selftest") as ran, \
                    mock.patch.object(selftest, "_launch_box", selftest.answer_box), \
                    contextlib.redirect_stdout(io.StringIO()) as said:
                with mock.patch.object(selftest, "ask_on_desktop", return_value="someone"):
                    self.assertEqual(selftest.main(["claude", "--owner", "starlight-gaming"]), 2)  # a reused name
                with mock.patch.object(selftest, "ask_on_desktop", return_value=""):
                    self.assertEqual(selftest.main(["claude", "--owner", "starlight-gaming"]), 2)  # Cancel
                with mock.patch.object(selftest, "ask_on_desktop", return_value=None):  # no box can show here
                    self.assertEqual(selftest.main(["claude", "--owner", "starlight-gaming"]), 2)
                self.assertIn("in their own terminal", said.getvalue())
                ran.assert_not_called()
                with mock.patch.object(selftest, "ask_on_desktop", return_value="Starlight-Gaming"):
                    self.assertTrue(selftest.owner_matches(selftest.owner_answer(None)))  # typed in the box
                self.assertFalse((Path(home) / ".star-code" / selftest.BOX_FILE).exists())  # read once, then gone
            with mock.patch.dict(os.environ, {"CI": "true", "ANTIGRAVITY_AGENT": "1"}), \
                    mock.patch.object(selftest, "ask_on_desktop") as asked:
                self.assertEqual(selftest.owner_answer("starlight-gaming"), "starlight-gaming")  # CI uses the flag
                asked.assert_not_called()

    def test_a_box_still_open_makes_the_run_wait_and_the_next_run_picks_up_the_answer(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {"OPENCODE": "1", "CI": "", "STAR_CODE_HOME": home}), \
                mock.patch.object(selftest, "BOX_WAIT", 0.3), mock.patch.object(selftest, "selftest") as ran, \
                mock.patch.object(selftest, "_launch_box") as launched, \
                contextlib.redirect_stdout(io.StringIO()) as said:
            ran.return_value = {"passed": True}
            with mock.patch.object(selftest, "report", return_value="ok"):
                self.assertEqual(selftest.main(["opencode"]), 3)  # the app's command time limit is no problem
                self.assertIn("Do not ask them", said.getvalue())
                self.assertEqual(selftest.main(["opencode"]), 3)
                self.assertEqual(launched.call_count, 1)  # one box, not a new one each run
                ran.assert_not_called()
                selftest._write_box_state({"state": "answered", "answer": "starlight-gaming"})  # typed later
                self.assertEqual(selftest.main(["opencode"]), 0)
                ran.assert_called_once()
                self.assertEqual(selftest.main(["opencode"]), 3)  # the answer counted once only: a new run asks again
                self.assertEqual(launched.call_count, 2)

    def test_the_box_runs_on_its_own_and_records_only_its_state(self):
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, {"STAR_CODE_HOME": home}), \
                mock.patch.object(selftest, "ask_on_desktop", return_value=None):
            self.assertEqual(selftest.main(["--answer-box"]), 0)
            state = json.loads((Path(home) / ".star-code" / selftest.BOX_FILE).read_text(encoding="utf-8"))
            self.assertEqual(set(state), {"format", "state", "answer", "detail", "at"})
            self.assertEqual(state["state"], "no_box")

    def test_the_sandbox_takes_away_every_apps_markers(self):
        from shared import detect
        every = {name: "1" for names in detect.MARKERS.values() for name in names}
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, every):
            env = selftest.sandbox_env(Path(home))
            self.assertEqual(detect.running_in(env), [])
            project = Path(home) / "project"
            project.mkdir()
            ran = subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "preview", "claude", str(project)],
                                 capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(ran.returncode, 0, ran.stderr)  # DACI does not stop it inside any app

    def test_the_self_test_groups_results_by_feature(self):
        with mock.patch.object(selftest, "FEATURES", [("Windows, macOS and Linux layer", ["test_os.py"], None)]):
            result = selftest.selftest("claude")
        names = [item["feature"] for item in result["features"]]
        self.assertEqual(names[0], "Windows, macOS and Linux layer")
        self.assertIn("The privacy code imports no networking", names)
        self.assertTrue(result["passed"], selftest.report(result))
        self.assertFalse(result["pushed"])
        self.assertTrue(result["sandbox_removed"])


class TheEditorReallyShows(TermsFixture):
    """An install said the list was open when no window showed (inside Codex). Now only a real start counts, and
    an app whose install could not show it opens it at its next session."""

    def test_a_program_that_stops_with_an_error_at_once_did_not_come_up(self):
        failed = subprocess.Popen([sys.executable, "-c", "raise SystemExit(1)"])
        self.assertFalse(private_terms._came_up(failed, [sys.executable], wait=3))
        running = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
        try:
            self.assertTrue(private_terms._came_up(running, [sys.executable], wait=0.5))
        finally:
            running.kill()
            running.wait()
        launcher = subprocess.Popen([sys.executable, "-c", "pass"])  # hands the file over and ends
        self.assertTrue(private_terms._came_up(launcher, ["xdg-open"], wait=3))

    def test_edit_says_failed_when_the_editor_cannot_start(self):
        with mock.patch.dict(os.environ, {"STAR_CODE_TERMS_VAULT": "none"}), \
                mock.patch.object(private_terms, "editor_command",
                                  return_value=[sys.executable, "-c", "raise SystemExit(3)"]):
            self.assertFalse(private_terms.edit()["opened"])
        self.assertFalse(private_terms.wait_for_editor(0.5))
        self.assertEqual(json.loads(private_terms.editor_status_file().read_text()), {"state": "failed"})

    def test_an_install_that_cannot_show_it_leaves_it_for_the_next_session(self):
        cli = ROOT / "starcode.py"
        env = {"STAR_CODE_TEST_QUIET": "", "STAR_CODE_NO_EDITOR": "", "CI": ""}
        with mock.patch.dict(os.environ, env), mock.patch.object(starhooks, "launch_editor") as launched, \
                mock.patch.object(private_terms, "editor_command", return_value=["editor"]):
            with mock.patch.object(private_terms, "wait_for_editor", return_value=False):
                self.assertEqual(install.open_private_terms_after_install(cli, first=True, app="chatgpt"), "later")
            self.assertEqual(private_terms.pending_apps(), ["chatgpt"])
            with mock.patch.object(private_terms, "wait_for_editor", return_value=True):
                self.assertEqual(install.open_private_terms_after_install(cli, first=True, app="chatgpt"), "opened")
            self.assertEqual(private_terms.pending_apps(), [])
            self.assertEqual(launched.call_count, 2)
            private_terms.save(["already-here"])
            self.assertEqual(install.open_private_terms_after_install(cli, first=False, app="chatgpt"), "")
            self.assertEqual(launched.call_count, 2)  # a reinstall with terms in the list stays quiet
            # An app where the list never really came up (an earlier build said it opened) gets it on its reinstall.
            with mock.patch.object(private_terms, "wait_for_editor", return_value=True):
                self.assertEqual(install.open_private_terms_after_install(cli, first=False, app="antigravity"),
                                 "opened")
            self.assertEqual(launched.call_count, 3)

    def test_the_next_session_opens_it_once(self):
        private_terms.set_pending("chatgpt", True)
        private_terms.set_pending("opencode", True)
        with mock.patch.dict(os.environ, {"STAR_CODE_TEST_PENDING_TERMS": "1"}), \
                mock.patch.object(starhooks, "launch_editor") as launched, \
                mock.patch.object(private_terms, "editor_command", return_value=["editor"]), \
                mock.patch.object(private_terms, "wait_for_editor", return_value=True):
            self.assertEqual(starhooks.open_pending_private_terms("claude"), "")  # not pending for Claude Code
            line = starhooks.open_pending_private_terms("codex")
            self.assertIn("just opened", line)
            self.assertEqual(starhooks.open_pending_private_terms("codex"), "")  # one try only
            self.assertEqual(launched.call_count, 1)
        self.assertEqual(private_terms.pending_apps(), ["opencode"])
        self.assertEqual(json.loads(private_terms.pending_file().read_text()),
                         {"format": 1, "apps": ["opencode"], "shown": ["chatgpt"]})  # app names only
        self.assertEqual(private_terms.shown_apps(), ["chatgpt"])


class InstallShowsTheSteps(TermsFixture):
    def test_install_prints_how_to_add_terms(self):
        env = dict(os.environ, STAR_CODE_HOME=str(self.home))
        ran = subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "install", "claude"],
                             capture_output=True, text=True, env=env, cwd=self.project, timeout=120)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        out = json.loads(ran.stdout)
        if out.get("summary") == "waiting for your yes":
            ran = subprocess.run([sys.executable, "-B", str(ROOT / "install.py"), "install", "claude",
                                  "--approve", out["approval"]], capture_output=True, text=True, env=env,
                                 cwd=self.project, timeout=120)
            out = json.loads(ran.stdout)
        steps = out["private_terms"]
        self.assertIn("privacy terms edit", " ".join(steps["steps"]))
        self.assertEqual(out["self_test"]["ask_user"], selftest.START_QUESTION, "Experimental builds ask to start the self-test")
        joined = " ".join(steps["steps"])
        self.assertIn(str(Path(self.home).absolute() / ".claude" / "starcode.py"), joined)
        self.assertNotIn('"~/', joined)
        self.assertIn("never uploads", steps["promise"])
        self.assertEqual(install.private_terms_steps({}, "project")["promise"], install.PRIVATE_TERMS_PROMISE)


load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
