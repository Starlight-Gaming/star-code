"""The privacy review before a commit or push (shared/privacy_review.py), and no false alarms.

Covers that Star Code's own public names are never flagged, that the private-terms block fires only on
steps that really reach the list (never on the words privacy or private), that dependency content is
skipped, that a clean check says "nothing found" with no prompt, that found items go to one review list
in the user's editor with keep, allow and never, that each item is put to the user once per session,
that never adds the item to the private-terms list, and that the coding agent never receives an item.
"""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import platforms  # noqa: E402
from shared import hooks as starhooks  # noqa: E402
from shared import privacy  # noqa: E402
from shared import privacy_review as review  # noqa: E402
from shared import private_terms  # noqa: E402

# Synthetic values only, split so the package check passes.
EMAIL = "brannoc.tull" + "@" + "corpmail.io"
TERM = "Velmira Oskett"
OWNER = "starlight" + "-gaming"


def git(project, *args):
    subprocess.run(["git", "-C", str(project), *args], check=True, capture_output=True)


class ReviewFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name).resolve()
        self.home, self.project = base / "home", base / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.env = mock.patch.dict(os.environ, {"STAR_CODE_HOME": str(self.home), "STAR_CODE_NO_EDITOR": "1",
                                                "STAR_CODE_TERMS_VAULT": "none"})
        self.env.start()
        git(self.project, "init", "-q")
        git(self.project, "config", "user.name", "Star Code")
        git(self.project, "config", "user.email", "noreply@local")
        self.write("README.md", "hello\n")
        self.commit()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def write(self, name, text):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self):
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "change")

    def run_review(self, session="s1", surface="push", **options):
        return review.run(self.project, session, surface, **options)


class PublicNamesAreNeverFlagged(ReviewFixture):
    def test_the_owner_name_repo_and_site_are_not_private(self):
        private_terms.save(["gaming", "star", TERM])
        config = privacy.load_private_config(self.project)
        text = (f"{OWNER} made Star Code (star-code).\nhttps://github.com/{OWNER}/star-code\n"
                f"https://{OWNER}.github.io/star-code/\nStarlight Gaming, starcode.py\n")
        self.assertEqual(privacy.scan_text(text, label="a.md", surface="files", config=config)["confirmed"], [])
        self.assertFalse(privacy.contains_raw_sensitive(text, ["gaming", "star"]))
        self.assertEqual(privacy.scrub_text_for_condenser(text, config=config), text)

    def test_real_private_terms_are_still_caught(self):
        private_terms.save(["gaming", TERM])
        config = privacy.load_private_config(self.project)
        found = privacy.scan_text(f"{OWNER} and a gaming night with {TERM}\n", label="a.md", surface="files",
                                  config=config)["confirmed"]
        self.assertEqual(len(found), 2)
        report = json.dumps(found)
        self.assertNotIn(TERM, report)

    def test_remove_terms_leaves_the_public_names(self):
        private_terms.save(["gaming"])
        self.write("notes.md", f"{OWNER}: gaming\n")
        privacy.remove_terms_from_files(self.project, privacy.load_private_config(self.project))
        self.assertEqual((self.project / "notes.md").read_text(encoding="utf-8"), f"{OWNER}: [private]\n")

    def test_the_owner_name_in_a_pushed_file_passes(self):
        private_terms.save(["gaming"])
        self.write("ABOUT.md", f"By {OWNER}. https://github.com/{OWNER}/star-code\n")
        self.commit()
        result = self.run_review()
        self.assertEqual(result["status"], "clear", result)
        self.assertEqual(result["message"], "Privacy check: nothing found.")


class TheListBlockFiresOnlyOnRealSteps(ReviewFixture):
    def check(self, command=None, **tool):
        if command is not None:
            tool = {"tool_name": "Bash", "tool_input": {"command": command}}
        payload = dict(tool, cwd=str(self.project), session_id="fp")
        with mock.patch.object(starhooks, "open_private_terms_editor", return_value=False):
            return starhooks.check("claude", payload, self.project, record=False)

    def test_words_like_privacy_and_private_are_not_blocked(self):
        for command in ("grep -rn privacy docs", "echo 'please add this to the privacy file'",
                        "cat PRIVACY.md", "ls private", "python3 -m unittest tests/test_private_terms.py",
                        "sed -n 1,40p shared/private_terms.py", "git log --grep private-terms",
                        f"echo {OWNER}", "cat docs/private-terms.txt"):
            with self.subTest(command=command):
                decision, reason, _ = self.check(command)
                self.assertNotIn("private-terms list", reason)
                self.assertNotEqual(decision, "deny", reason)

    def test_listing_the_folder_is_not_blocked_and_opens_nothing(self):
        folder = self.home / ".star-code"
        with mock.patch.object(starhooks, "open_private_terms_editor") as opened:
            for command in ("ls ~/.star-code", "ls -la ~/.star-code/", f"ls -la {folder}", "stat ~/.star-code",
                            "dir %USERPROFILE%\\.star-code", "Get-ChildItem $env:USERPROFILE\\.star-code"):
                with self.subTest(command=command):
                    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.project),
                               "session_id": "fp"}
                    decision, reason, _ = starhooks.check("claude", payload, self.project, record=False)
                    self.assertNotEqual(decision, "deny", reason)
                    self.assertNotIn("private-terms list", reason)
            for tool, key in (("Glob", "path"), ("LS", "path")):
                payload = {"tool_name": tool, "tool_input": {key: str(folder), "pattern": "*"}, "cwd": str(self.project),
                           "session_id": "fp"}
                decision, reason, _ = starhooks.check("claude", payload, self.project, record=False)
                self.assertNotEqual(decision, "deny", reason)
        opened.assert_not_called()

    def test_other_files_with_a_similar_name_can_be_edited(self):
        for name in ("docs/private-terms.txt", "privacy.md", ".star-code/privacy.json"):
            with self.subTest(name=name):
                decision, reason, _ = self.check(tool_name="Write", tool_input={
                    "file_path": str(self.project / name), "content": "notes\n"})
                self.assertNotIn("private-terms list", reason)

    def test_the_list_itself_is_still_blocked(self):
        folder = self.home / ".star-code"
        for command in (f"cat {folder}/private-terms.enc", "cat ~/.star-code/private-terms.txt",
                        "security find-generic-password -s star-code-private-terms -w",
                        "python3 -c 'from shared import private_terms; print(private_terms.load())'",
                        "python3 -B starcode.py --project . privacy terms export /tmp/x",
                        "cat ~/.star-code/privacy-review.txt", "cp -r ~/.star-code /tmp/x",
                        "rm -rf ~/.star-code", "ls ~/.star-code | xargs cat"):
            with self.subTest(command=command):
                decision, reason, _ = self.check(command)
                self.assertEqual(decision, "deny", command)
                self.assertIn("private-terms list", reason)
        decision, _, _ = self.check(tool_name="Write", tool_input={
            "file_path": str(folder / "privacy-review.json"), "content": "{}"})
        self.assertEqual(decision, "deny")


class TheReview(ReviewFixture):
    def test_dependencies_lock_files_and_ignored_files_are_skipped(self):
        self.write(".gitignore", "local/\n")
        for name in ("node_modules/pkg/README.md", "vendor/lib/AUTHORS", "yarn.lock", "poetry.lock",
                     ".venv/lib/site-packages/x/METADATA", "local/notes.md"):
            self.write(name, f"maintainer {EMAIL}\n")
        git(self.project, "add", "-A", "-f", "--", ".", ":!local")
        git(self.project, "commit", "-q", "-m", "deps")
        result = self.run_review()
        self.assertEqual(result["status"], "clear", result)
        self.assertGreater(result["skipped"], 0)

    def test_a_found_item_is_reviewed_once_and_never_shown_to_the_agent(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        result = self.run_review()
        self.assertEqual((result["status"], result["new"], result["files"]), ("review", 1, ["CONTACT.md"]))
        self.assertNotIn(EMAIL, json.dumps(result))
        self.assertFalse(review.review_file().exists())  # no editor here: nothing is left on disk
        item = review.collect(self.project, privacy.gate_publication(self.project, reveal=True),
                              privacy.load_private_config(self.project))[0][0]
        review.apply("s1", [item], {item["key"]: review.ALLOW})
        again = self.run_review()
        self.assertEqual(again["status"], "clear", again)
        self.assertEqual(again["message"], "Privacy check: 0 kept out, 1 allowed, 0 added to your private list.")
        self.assertNotIn(EMAIL, (self.home / ".star-code" / "privacy-review.json").read_text(encoding="utf-8"))
        # Allowed for this session only.
        self.assertEqual(self.run_review(session="s2")["status"], "review")

    def test_a_push_checks_only_the_commits_the_remote_does_not_have(self):
        # An old commit added the item and a later one took it out again.
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        (self.project / "CONTACT.md").unlink()
        self.commit()
        self.assertEqual(self.run_review()["status"], "review")  # never pushed: the whole history counts
        remote = Path(self.temp.name) / "remote.git"
        git(self.project, "init", "-q", "--bare", str(remote))
        git(self.project, "remote", "add", "origin", str(remote))
        git(self.project, "push", "-q", "origin", "HEAD:refs/heads/main")
        git(self.project, "fetch", "-q", "origin")
        self.assertEqual(self.run_review(session="s2")["status"], "clear")  # already public, nothing to keep out
        self.write("NEW.md", f"and {EMAIL}\n")
        self.commit()
        (self.project / "NEW.md").unlink()
        self.commit()
        result = self.run_review(session="s3")
        self.assertEqual((result["status"], result["new"]), ("review", 1), result)  # the new commit is checked

    def test_keep_blocks_with_counts_and_files_only(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        items, _, _ = review.collect(self.project, privacy.gate_publication(self.project, reveal=True), {})
        review.apply("s1", items, {})
        result = self.run_review()
        self.assertEqual(result["status"], "blocked")
        self.assertIn("1 item(s) you chose to keep out (1 email address), in CONTACT.md", result["message"])
        self.assertNotIn(EMAIL, json.dumps(result))

    def test_never_adds_the_item_to_the_private_list(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        with mock.patch.object(private_terms, "editor_command", return_value=["true"]), \
                mock.patch.object(review, "_start_watch") as started:
            result = self.run_review()
        self.assertEqual((result["status"], result["opened"]), ("review", True))
        started.assert_called_once()
        listed = review.review_file().read_text(encoding="utf-8")
        self.assertIn("so it is caught and removed", listed)
        self.assertIn(EMAIL, listed)  # shown to the user, in their own editor
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(review.review_file().stat().st_mode), 0o600)
        # The user marks it never, saves and closes.
        editor = [sys.executable, "-c", "import sys,pathlib; p=pathlib.Path(sys.argv[1]); "
                  "p.write_text(p.read_text().replace('keep   [1]', 'never  [1]'))"]
        with mock.patch.object(private_terms, "editor_command", side_effect=lambda path: editor + [str(path)]):
            counts = review.watch("s1", poll_seconds=0.05)
        self.assertEqual(counts["never"], 1)
        self.assertFalse(review.review_file().exists())
        self.assertIn(EMAIL, private_terms.load()[0])
        after = self.run_review()
        self.assertEqual(after["status"], "blocked", after)
        self.assertEqual(after["new"], 0)  # the new list entry is not asked about again
        self.assertIn("1 added to your private list, so they'll be caught automatically from now on",
                      review.summary(after["counts"]))

    def test_a_second_push_while_the_list_is_open_opens_nothing_new(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        with mock.patch.object(private_terms, "editor_command", return_value=["true"]), \
                mock.patch.object(review, "_start_watch") as started, \
                mock.patch.object(review, "review_open", side_effect=[False, True]):
            self.run_review()
            second = self.run_review()
        self.assertEqual(started.call_count, 1)
        self.assertEqual(second["status"], "review")

    def test_secrets_are_always_kept_out_and_never_listed(self):
        key = "-----BEGIN " + "PRIVATE KEY-----\nMIIEow\n-----END " + "PRIVATE KEY-----\n"
        self.write("id.txt", key)
        self.commit()
        result = self.run_review()
        self.assertEqual((result["status"], result["secrets"]), ("blocked", 1))
        self.assertNotIn("MIIEow", json.dumps(result))

    def test_a_commit_checks_only_the_staged_changes(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.assertEqual(self.run_review(surface="commit")["status"], "clear")  # not staged
        git(self.project, "add", "CONTACT.md")
        result = self.run_review(surface="commit")
        self.assertEqual((result["status"], result["new"]), ("review", 1))

    def test_the_terminal_review_asks_each_item_once(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        answers = iter(["allow"])
        with mock.patch.object(review, "ask_in_terminal",
                               side_effect=lambda items, surface: {i["key"]: next(answers) for i in items}):
            result = self.run_review(terminal=True)
        self.assertEqual(result["status"], "clear")


class TheHooksUseTheReview(ReviewFixture):
    def check(self, command):
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.project),
                   "session_id": "hook-session"}
        return starhooks.check("claude", payload, self.project, record=False)

    def test_a_clean_push_says_nothing_found(self):
        decision, reason, _ = self.check("git push origin main")
        self.assertEqual(decision, "ask")
        self.assertIn("Privacy check: nothing found.", reason)

    def test_a_found_item_goes_into_the_push_question_with_a_count_only(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        decision, reason, notice = self.check("git push origin main")
        assert_push_held(self, "claude", decision, reason, notice)

    def test_a_commit_with_a_staged_email_is_cleaned_and_goes_ahead(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        git(self.project, "add", "CONTACT.md")
        decision, reason, notice = self.check("git commit -m 'add contact'")
        self.assertEqual(decision, "allow", reason)
        self.assertNotIn(EMAIL, staged_text(self.project, "CONTACT.md"))
        self.assertIn("noreply@local", staged_text(self.project, "CONTACT.md"))
        self.assertNotIn(EMAIL, (self.project / "CONTACT.md").read_text(encoding="utf-8"))
        self.assertNotIn(EMAIL, reason + notice)

    def test_a_staged_secret_still_stops_the_commit(self):
        key = "-----BEGIN " + "PRIVATE KEY-----\nMIIEow\n-----END " + "PRIVATE KEY-----\n"
        self.write("id.txt", key)
        git(self.project, "add", "id.txt")
        decision, reason, _ = self.check("git commit -m 'key'")
        self.assertEqual(decision, "deny", reason)
        self.assertNotIn("MIIEow", reason)

    def test_no_networking(self):
        import ast
        tree = ast.parse((ROOT / "shared" / "privacy_review.py").read_text(encoding="utf-8"))
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        self.assertFalse({m.split(".")[0] for m in names} & {"socket", "ssl", "urllib", "http", "requests"})


def assert_push_held(test, host, decision, reason, notice=""):
    """Found items stop a push in apps that cannot ask; apps that can ask put them in the push question."""
    if host in starhooks.ASKING_HOSTS:
        test.assertEqual(decision, "ask", reason)
        test.assertIn("this push would publish 1 item(s)", reason)
        test.assertIn("Approve it only if they are meant to be public", reason)
    else:
        test.assertEqual(decision, "deny", reason)
        test.assertIn("found 1 item(s)", reason)
    test.assertNotIn(EMAIL, reason + notice)


def staged_text(repo, path):
    return subprocess.run(["git", "-C", str(repo), "show", f":{path}"], capture_output=True, text=True,
                          check=True).stdout


def shell_call(host, command, project):
    """The same shell step as each app sends it to the hook."""
    if host == "antigravity":
        return {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}, "cwd": str(project)}
    if host == "opencode":
        return {"tool": "bash", "args": {"command": command}, "cwd": str(project), "sessionID": "hook-session"}
    name = "exec_command" if host == "codex" else "Bash"
    return {"tool_name": name, "tool_input": {"command": command}, "cwd": str(project), "session_id": "hook-session"}


class AMissingGitNameIsNotASecret(ReviewFixture):
    """From a Codex test on a Mac: a new private repository was blocked as "one possible secret in Git
    settings" when Git simply had no name or email set. Checked for every app's hook."""

    HOSTS = ("claude", "codex", "antigravity", "opencode")

    def unset_identity(self):
        git(self.project, "config", "--unset", "user.name")
        git(self.project, "config", "--unset", "user.email")

    def check(self, host, command):
        empty = self.home / "empty.gitconfig"
        empty.touch()
        env = {"GIT_CONFIG_GLOBAL": str(empty), "GIT_CONFIG_NOSYSTEM": "1", "EMAIL": ""}
        with mock.patch.dict(os.environ, env):
            for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
                os.environ.pop(name, None)
            return starhooks.check(host, shell_call(host, command, self.project), self.project, record=False)

    def test_creating_an_empty_repository_is_not_checked_and_still_asks_where_the_app_can(self):
        self.unset_identity()
        for host in self.HOSTS:
            for command in ("gh repo create hello-test --private", "gh repo create hello-test --private --clone",
                            "cd . && gh repo create org/hello-test --private --description 'test'"):
                with self.subTest(host=host, command=command):
                    with mock.patch.object(starhooks, "run_gate", side_effect=AssertionError("no check")):
                        decision, reason, _ = self.check(host, command)
                    self.assertNotEqual(decision, "deny", reason)
                    self.assertEqual(decision, "ask" if host in starhooks.ASKING_HOSTS else "allow")
                    self.assertNotIn("secret", reason)

    def test_creating_a_repository_that_pushes_this_folder_is_still_checked(self):
        for command in ("gh repo create hello-test --private --source=. --push",
                        "gh repo create hello-test --private --source . --push",
                        "gh repo create hello-test --private && git push -u origin main"):
            with self.subTest(command=command):
                self.assertFalse(starhooks.creates_empty_repo(command))
        self.assertTrue(starhooks.creates_empty_repo("gh repo create hello-test --private"))
        self.assertFalse(starhooks.creates_empty_repo("git push origin main"))
        self.assertFalse(starhooks.creates_empty_repo("ls"))

    def identity(self):
        read = lambda key: subprocess.run(["git", "-C", str(self.project), "config", "--local", key],
                                          capture_output=True, text=True).stdout.strip()
        return read("user.name"), read("user.email")

    def test_a_push_sets_an_anonymous_git_name_itself_and_does_not_block_on_it(self):
        for host in self.HOSTS:
            with self.subTest(host=host):
                self.unset_identity()
                decision, reason, notice = self.check(host, "git push origin main")
                said = reason + notice
                self.assertNotEqual(decision, "deny", said)
                self.assertIn("set this repository's Git name and email to an anonymous one", said)
                self.assertNotIn("secret(s)", said)
                self.assertEqual(self.identity(), ("anonymous", "noreply@local"))

    def test_a_commit_without_a_git_name_gets_an_anonymous_one_and_goes_ahead(self):
        self.write("notes.txt", "hello\n")
        git(self.project, "add", "notes.txt")
        for host in self.HOSTS:
            with self.subTest(host=host):
                self.unset_identity()
                decision, reason, _ = self.check(host, "git commit -m 'notes'")
                self.assertNotEqual(decision, "deny", reason)
                self.assertNotIn("secret", reason)
                self.assertEqual(self.identity(), ("anonymous", "noreply@local"))

    def test_a_name_you_chose_for_star_code_is_used_instead(self):
        self.unset_identity()
        git(self.project, "config", "starcode.anonName", "sample-handle")
        git(self.project, "config", "starcode.anonEmail", "sample-handle" + "@users.noreply.github.com")
        self.write("notes.txt", "hello\n")
        git(self.project, "add", "notes.txt")
        decision, reason, _ = self.check("claude", "git commit -m 'notes'")
        self.assertNotEqual(decision, "deny", reason)
        self.assertEqual(self.identity(), ("sample-handle", "sample-handle" + "@users.noreply.github.com"))

    def test_a_name_set_for_this_one_command_is_left_alone(self):
        self.unset_identity()
        self.write("notes.txt", "hello\n")
        git(self.project, "add", "notes.txt")
        empty = self.home / "empty.gitconfig"
        empty.touch()
        env = {"GIT_CONFIG_GLOBAL": str(empty), "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "Sample Person",
               "GIT_AUTHOR_EMAIL": EMAIL, "GIT_COMMITTER_NAME": "Sample Person", "GIT_COMMITTER_EMAIL": EMAIL}
        with mock.patch.dict(os.environ, env):
            decision, reason, notice = starhooks.check("claude", shell_call("claude", "git commit -m 'notes'",
                                                                            self.project), self.project, record=False)
        # The commit stays on this computer, so it goes ahead; the push asks about it (or rewrites it then).
        self.assertEqual(decision, "allow", reason)
        self.assertIn("stay in this commit on this computer. Star Code asks about them before they are pushed",
                      notice)
        self.assertNotIn(EMAIL, reason + notice)
        self.assertEqual(self.identity(), ("", ""))  # a name the command itself sets is not changed

    def test_a_personal_git_email_at_commit_goes_to_the_review_by_kind_only(self):
        git(self.project, "config", "user.email", EMAIL)
        self.write("notes.txt", "hello\n")
        git(self.project, "add", "notes.txt")
        # GIT_AUTHOR_* would win over the Git settings (CI sets them), so leave only the settings.
        with mock.patch.dict(os.environ):
            for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
                os.environ.pop(name, None)
            result = self.run_review(surface="commit")
        self.assertEqual(result["status"], "review")
        self.assertIn("Git email", result["message"])
        self.assertNotIn(EMAIL, json.dumps(result))

    def test_the_counts_the_agent_sees_name_the_kind(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        key = "-----BEGIN " + "PRIVATE KEY-----\nMIIEow\n-----END " + "PRIVATE KEY-----\n"
        self.write("id.txt", key)
        self.commit()
        first = self.run_review()
        self.assertIn("(1 email address)", first["message"])
        self.assertNotIn(EMAIL, first["message"])
        choices = {item["key"]: review.KEEP for item in review.collect(
            self.project, privacy.gate_publication(self.project, reveal=True, unpushed_only=True),
            privacy.load_private_config(self.project))[0]}
        review.apply("s1", review.collect(self.project, privacy.gate_publication(
            self.project, reveal=True, unpushed_only=True), privacy.load_private_config(self.project))[0], choices)
        blocked = self.run_review()
        self.assertEqual(blocked["status"], "blocked")
        self.assertIn("1 private key", blocked["message"])
        self.assertIn("you chose to keep out (1 email address)", blocked["message"])
        self.assertNotIn("such as a key or token", blocked["message"])
        self.assertNotIn("MIIEow", json.dumps(blocked))


class StarPrivacyOpensTheListOutsideTheChat(ReviewFixture):
    def prompt(self, text, host="claude"):
        payload = {"prompt": text, "cwd": str(self.project), "session_id": "sp"}
        out, _ = starhooks.handle(host, "prompt", payload)
        return out

    def test_the_command_and_its_words(self):
        for text, expected in (("/star-privacy", "open"), ("/star-privacy list", "open"), ("/Star-Privacy status", "status"),
                               ("/star-code:privacy test", "test"), ("/star-privacy check README.md", ""),
                               ("please /star-privacy", ""), ("star-privacy", "")):
            with self.subTest(text=text):
                self.assertEqual(starhooks.star_privacy_request(text), expected)

    def test_no_entry_ever_reaches_the_agent(self):
        private_terms.save([TERM, EMAIL])
        with mock.patch.object(private_terms, "editor_command", return_value=["true"]), \
                mock.patch.object(starhooks, "launch_editor") as launched:
            for host in ("claude", "codex"):
                for text in ("/star-privacy", "/star-privacy status", "/star-privacy test"):
                    with self.subTest(host=host, text=text):
                        out = self.prompt(text, host)
                        self.assertNotIn(TERM, out)
                        self.assertNotIn(EMAIL, out)
                        self.assertIn("block", out)
        self.assertEqual(launched.call_count, 2)
        self.assertIn("opened your private-terms list", self.prompt_open())
        self.assertIn("holds 2 entries", self.prompt("/star-privacy status"))
        self.assertIn("PASS", self.prompt("/star-privacy test"))

    def prompt_open(self):
        with mock.patch.object(private_terms, "editor_command", return_value=["true"]), \
                mock.patch.object(starhooks, "launch_editor"):
            return self.prompt("/star-privacy")

    def test_with_no_desktop_it_gives_the_terminal_command(self):
        out = self.prompt("/star-privacy")
        self.assertIn("privacy terms edit", out)

    def test_the_terminal_command_prints_no_entry(self):
        private_terms.save([TERM])
        for action in ("edit", "status"):
            result = subprocess.run([sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(self.project),
                                     "privacy", "terms", action], capture_output=True, text=True, env=dict(os.environ))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(TERM, result.stdout + result.stderr)

    def test_every_agent_has_the_command_and_its_rule(self):
        import importlib
        for adapter in ("claude", "chatgpt", "antigravity", "opencode"):
            files = importlib.import_module(f"adapters.{adapter}").render(ROOT)
            text = "\n".join(data.decode("utf-8", "replace") for name, data in files.items()
                              if name.endswith((".md", ".toml", ".txt")) and "privacy terms edit" in
                              data.decode("utf-8", "replace"))
            with self.subTest(adapter=adapter):
                self.assertIn("privacy terms edit", text)
                self.assertIn("Never read, print, repeat or change the list yourself", text)


# A home folder path, the kind of item that build logs and notes in a folder outside the repository often hold.
HOME_PATH = "/" + "home" + "/sampleuser/work/notes.txt"


class ExceptionsAndPushAnyway(ReviewFixture):
    """The user's own way past a blocked push: exceptions that stop something being flagged, kept in their
    locked private-terms list, and push anyway, once, that only they can give."""

    def review_and_save(self, edit):
        """Open the review list, let the 'editor' change it with edit(text), save and close."""
        with mock.patch.object(private_terms, "editor_command", return_value=["true"]), \
                mock.patch.object(review, "_start_watch"):
            first = self.run_review()
        self.assertEqual(first["status"], "review", first)
        script = ("import sys,pathlib,json; p=pathlib.Path(sys.argv[1]); "
                  "f=eval(sys.argv[2]); p.write_text(f(p.read_text()))")
        editor = [sys.executable, "-c", script]
        with mock.patch.object(private_terms, "editor_command",
                               side_effect=lambda path: editor + [str(path), edit]):
            return review.watch("s1", poll_seconds=0.05)

    def test_a_folder_exception_clears_untracked_files_in_a_folder_outside_the_repository(self):
        # The check ran on a workspace folder that is not the repository being pushed, full of untracked logs.
        workspace = Path(self.temp.name) / "other-workspace"
        for number in range(3):
            (workspace / "untracked-build").mkdir(parents=True, exist_ok=True)
            (workspace / "untracked-build" / f"step{number}.log").write_text(f"ran in {HOME_PATH}\n", encoding="utf-8")
        before = review.run(workspace, "s1", "push")
        self.assertEqual(before["status"], "review", before)
        private_terms.add_exceptions(paths=[str(workspace / "untracked-build")])
        after = review.run(workspace, "s2", "push")
        self.assertEqual(after["status"], "clear", after)
        self.assertEqual(after["skipped"], 3)
        # The whole outside folder works too, written with a trailing slash.
        private_terms.save([])
        private_terms.add_exceptions(paths=[str(workspace) + "/"])
        self.assertEqual(review.run(workspace, "s3", "push")["status"], "clear")

    def test_relative_folder_and_pattern_exceptions(self):
        self.write("untracked-build/out.log", f"ran in {HOME_PATH}\n")
        self.write("docs/a.d", f"dep {HOME_PATH}\n")
        self.assertEqual(self.run_review()["status"], "review")
        private_terms.add_exceptions(paths=["untracked-build/", "*.d"])
        self.assertEqual(self.run_review(session="s2")["status"], "clear")

    def test_an_exception_never_hides_other_items_or_secrets(self):
        self.write("untracked-build/out.log", f"ran in {HOME_PATH}\n")
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        private_terms.add_exceptions(paths=["untracked-build/"])
        result = self.run_review()
        self.assertEqual((result["status"], result["new"], result["files"]), ("review", 1, ["CONTACT.md"]), result)
        key = "-----BEGIN " + "PRIVATE KEY-----\nMIIEow\n-----END " + "PRIVATE KEY-----\n"
        self.write("untracked-build/id.txt", key)
        self.commit()
        self.assertEqual(self.run_review(session="s2")["secrets"], 1)

    def test_a_term_exception_clears_a_value_and_values_that_start_with_it(self):
        self.write("CONTACT.md", f"write to {EMAIL}\nran in {HOME_PATH}\n")
        self.commit()
        private_terms.add_exceptions(terms=[EMAIL, "/" + "home" + "/sampleuser"])
        self.assertEqual(self.run_review()["status"], "clear")

    def test_exceptions_stay_in_the_locked_list_and_are_not_private_terms(self):
        private_terms.save([TERM])
        private_terms.add_exceptions(paths=["untracked-build/"], terms=["example-handle"])
        self.assertEqual(private_terms.load()[0], [TERM])
        self.assertEqual(private_terms.exceptions(), {"paths": ["untracked-build/"], "terms": ["example-handle"]})
        status = private_terms.status()
        self.assertEqual((status["entries"], status["exceptions"]), (1, 2))
        self.assertIn("1 entry and 2 exceptions", private_terms.describe(status))
        # Removing a line in the list removes the exception.
        entries, _ = private_terms.load_entries()
        private_terms.save([line for line in entries if "untracked-build" not in line])
        self.assertEqual(private_terms.exceptions()["paths"], [])
        # Nothing about exceptions is written into the project.
        self.assertFalse(any("example-handle" in p.read_text(errors="ignore")
                             for p in self.project.rglob("*") if p.is_file() and ".git" not in p.parts))

    def test_except_in_the_review_list_adds_the_value_and_lets_it_go(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        counts = self.review_and_save("lambda t: t.replace('keep   [1]', 'except [1]')")
        self.assertEqual(counts["except"], 1)
        self.assertEqual(private_terms.exceptions()["terms"], [EMAIL])
        self.assertEqual(self.run_review(session="s9")["status"], "clear")  # every later session too

    def test_a_path_line_in_the_review_list_adds_a_folder_exception(self):
        self.write("untracked-build/out.log", f"ran in {HOME_PATH}\n")
        self.review_and_save("lambda t: t + 'except path: untracked-build/\\n'")
        self.assertEqual(private_terms.exceptions()["paths"], ["untracked-build/"])
        self.assertEqual(self.run_review(session="s2")["status"], "clear")

    def test_push_anyway_in_the_review_list_lets_one_push_go(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        self.review_and_save("lambda t: t.replace('push anyway: no', 'push anyway: yes')")
        once = self.run_review()
        self.assertEqual((once["status"], once["overridden"]), ("clear", 1), once)
        self.assertIn("push anyway, this once", once["message"])
        self.assertNotIn(EMAIL, json.dumps(once))
        again = self.run_review()
        self.assertEqual(again["status"], "blocked", again)  # the next push is checked as usual

    def test_push_anyway_never_covers_a_new_item_or_a_secret(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        self.review_and_save("lambda t: t.replace('push anyway: no', 'push anyway: yes')")
        self.write("MORE.md", f"ran in {HOME_PATH}\n")
        self.commit()
        self.assertNotEqual(self.run_review()["status"], "clear")
        key = "-----BEGIN " + "PRIVATE KEY-----\nMIIEow\n-----END " + "PRIVATE KEY-----\n"
        self.write("id.txt", key)
        self.commit()
        items, _, _ = review.collect(self.project, privacy.gate_publication(self.project, reveal=True), {})
        review.set_override("s1", "push", [i["key"] for i in items])
        result = self.run_review()
        self.assertNotEqual(result["status"], "clear", result)
        self.assertEqual(result["secrets"], 1)
        self.assertNotIn("push anyway", result["message"])  # not offered while a secret is in the push

    def test_the_terminal_override_asks_and_covers_one_push(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        self.assertEqual(self.run_review()["status"], "review")
        said = []
        self.assertFalse(review.override_last(ask=lambda _: "no", say=said.append))
        self.assertTrue(review.override_last(ask=lambda _: "yes", say=said.append))
        self.assertNotIn(EMAIL, "\n".join(said))
        self.assertEqual(self.run_review()["status"], "clear")
        self.assertEqual(self.run_review()["status"], "review")

    def test_the_override_command_needs_your_own_terminal(self):
        result = subprocess.run([sys.executable, "-B", str(ROOT / "starcode.py"), "--project", str(self.project),
                                 "privacy", "override"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                env=dict(os.environ))
        self.assertEqual(result.returncode, 1)
        self.assertIn("run this yourself, in your own terminal", result.stdout)

    def test_the_blocked_message_tells_the_user_how_to_push_anyway(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        self.assertIn("starcode.py privacy override", self.run_review()["message"])

    def test_the_agent_can_neither_push_anyway_nor_add_exceptions(self):
        folder = self.home / ".star-code"
        for host in ("claude", "codex", "antigravity", "opencode"):
            for command in ("python3 starcode.py --project . privacy override",
                            "python3 -B ~/.claude/starcode.py privacy override",
                            "python3 -c 'from shared import privacy_review; privacy_review.set_override(\"s\", \"push\", [])'",
                            "python3 -c 'from shared import private_terms; private_terms.add_exceptions(paths=[\"x\"])'",
                            "python3 -c 'from shared.privacy_review import override_last'",
                            f"echo '{{}}' > {folder}/privacy-review.json"):
                with self.subTest(host=host, command=command):
                    decision, reason, _ = starhooks.check(host, shell_call(host, command, self.project), self.project,
                                                          record=False)
                    self.assertEqual(decision, "deny", reason)

    def test_star_privacy_exceptions_opens_the_list(self):
        self.assertEqual(starhooks.star_privacy_request("/star-privacy exceptions"), "open")


load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()


class PushesAreCheckedInTheirOwnRepository(ReviewFixture):
    """A push is checked in the repository it really runs from, for what it really sends.

    The chat's own folder (self.project here) holds files that were never committed. A git push from
    another repository, by git -C, cd or --git-dir and --work-tree, never reads them: only the commits the
    remote lacks are checked. When the repository can't be worked out, the strict check runs instead.
    """

    HOSTS = ("claude", "codex", "antigravity", "opencode")

    def setUp(self):
        super().setUp()
        self.write("scratch-notes.txt", f"write to {EMAIL}\nsaved at {HOME_PATH}\n")  # never committed
        self.other = self.make_repo("other-repo")

    def make_repo(self, name):
        repo = Path(self.temp.name).resolve() / name
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.name", "Star Code")
        git(repo, "config", "user.email", "noreply@local")
        (repo / "README.md").write_text("first\n", encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "first")
        remote = Path(self.temp.name).resolve() / f"{name}-remote.git"
        git(repo, "init", "-q", "--bare", str(remote))
        git(repo, "remote", "add", "origin", str(remote))
        git(repo, "push", "-q", "origin", "main")
        (repo / "README.md").write_text("first\nsecond\n", encoding="utf-8")
        git(repo, "commit", "-q", "-am", "second")
        return repo

    def check(self, command, host="claude", cwd=None):
        payload = shell_call(host, command, cwd or self.project)
        return starhooks.check(host, payload, self.project, record=False)

    def test_a_push_from_another_repository_never_reads_the_chat_folder(self):
        quoted = f'"{self.other}"'
        for command in (f"git -C {quoted} push origin main", f"cd {quoted} && git push origin main",
                        f"cd {quoted} && git push", f"git -C {quoted} push -u origin HEAD:main",
                        f"git --git-dir={quoted}/.git --work-tree={quoted} push origin main"):
            for host in self.HOSTS:
                with self.subTest(command=command, host=host):
                    decision, reason, _ = self.check(command, host)
                    self.assertNotEqual(decision, "deny", reason)
                    self.assertNotIn("found", reason.replace("nothing found", ""))

    def test_files_that_are_not_committed_are_never_checked_for_a_git_push(self):
        (self.other / "draft.txt").write_text(f"write to {EMAIL}\n", encoding="utf-8")  # untracked
        (self.other / ".gitignore").write_text("local/\n", encoding="utf-8")
        (self.other / "local").mkdir()
        (self.other / "local" / "cache.txt").write_text(f"{HOME_PATH}\n", encoding="utf-8")  # ignored
        (self.other / "README.md").write_text(f"first\nsecond\n{EMAIL}\n", encoding="utf-8")
        git(self.other, "stash", "-q", "--include-untracked")  # a stash is never pushed either
        (self.other / "draft.txt").write_text(f"write to {EMAIL}\n", encoding="utf-8")
        decision, reason, _ = self.check(f"git -C '{self.other}' push origin main")
        self.assertNotEqual(decision, "deny", reason)

    def test_every_commit_the_push_sends_is_still_checked(self):
        (self.other / "CONTACT.md").write_text(f"write to {EMAIL}\n", encoding="utf-8")
        git(self.other, "add", "-A")
        git(self.other, "commit", "-q", "-m", "contact")
        (self.other / "CONTACT.md").unlink()
        git(self.other, "commit", "-q", "-am", "removed again")  # still in a commit the push sends
        for host in self.HOSTS:
            with self.subTest(host=host):
                decision, reason, notice = self.check(f"git -C '{self.other}' push origin main", host)
                assert_push_held(self, host, decision, reason, notice)

    def test_a_remote_that_lacks_older_commits_gets_them_checked(self):
        (self.other / "CONTACT.md").write_text(f"write to {EMAIL}\n", encoding="utf-8")
        git(self.other, "add", "-A")
        git(self.other, "commit", "-q", "-m", "contact")
        git(self.other, "push", "-q", "origin", "main")  # already on origin, so not checked again for it
        decision, reason, _ = self.check(f"git -C '{self.other}' push origin main")
        self.assertNotEqual(decision, "deny", reason)
        backup = Path(self.temp.name).resolve() / "backup.git"
        git(self.other, "init", "-q", "--bare", str(backup))
        git(self.other, "remote", "add", "backup", str(backup))
        for host in self.HOSTS:
            with self.subTest(host=host):
                decision, reason, _ = self.check(f"git -C '{self.other}' push backup main", host)
                assert_push_held(self, host, decision, reason)  # backup has none of it yet
                decision, reason, _ = self.check(f"git -C '{self.other}' push '{backup}' main", host)
                assert_push_held(self, host, decision, reason)  # the same remote, named by its address

    def test_an_unclear_repository_falls_back_to_the_strict_check(self):
        for command in ('cd "$WHERE" && git push origin main', f"(cd '{self.other}' && git push origin main)",
                        f"GIT_DIR='{self.other}/.git' git push origin main", "git -C $WHERE push origin main",
                        f"git --git-dir='{self.other}/.git' push origin main", "git push $REMOTE main",
                        f"cd '{self.other}' | git push origin main"):
            with self.subTest(command=command):
                targets, unsure = starhooks.git_targets(command, self.project, "push")
                self.assertTrue(unsure)
                decision, reason, _ = self.check(command)
                self.assertEqual(decision, "ask", reason)  # the chat folder's files are checked as before
                self.assertIn("this push would publish", reason)
                decision, reason, _ = self.check(command, "codex")
                self.assertEqual(decision, "deny", reason)

    def test_other_kinds_of_push_still_check_the_folder_files(self):
        targets, unsure = starhooks.git_targets("npm publish", self.project, "push")
        self.assertEqual((targets, unsure), ([], True))
        decision, reason, _ = self.check("npm publish")
        self.assertEqual(decision, "ask", reason)
        self.assertIn("this push would publish", reason)
        self.assertEqual(self.check("npm publish", "opencode")[0], "deny")
        targets, unsure = starhooks.git_targets(f"git -C '{self.other}' push origin main && npm publish",
                                                self.project, "push")
        self.assertEqual(([t["repo"] for t in targets], unsure), ([self.other], True))

    def test_the_targets_are_worked_out_the_way_git_would(self):
        found = lambda command: starhooks.git_targets(command, self.project, "push")
        self.assertEqual(found(f"git -C '{self.other}' push origin main")[0],
                         [{"repo": self.other, "remote": "origin", "all_refs": False}])
        sub = self.other / "src"
        sub.mkdir()
        self.assertEqual(found(f"cd '{sub}' && git push")[0][0]["repo"], self.other)
        self.assertEqual(found(f"git -C '{self.temp.name}' -C other-repo push origin")[0][0]["repo"], self.other)
        self.assertEqual(found(f"git -C '{self.other}' push --mirror origin")[0][0]["all_refs"], True)
        self.assertEqual(found(f"git -C '{self.other}' push https://example.invalid/x.git main")[0][0]["remote"], "")
        self.assertEqual(found("git push origin main")[0][0]["repo"], self.project)

    def test_a_commit_is_checked_in_the_repository_it_goes_to(self):
        git(self.project, "add", "scratch-notes.txt")  # staged in the chat folder, not in other-repo
        decision, reason, _ = self.check(f"git -C '{self.other}' commit -m 'tidy'")
        self.assertNotEqual(decision, "deny", reason)
        (self.other / "CONTACT.md").write_text(f"write to {EMAIL}\n", encoding="utf-8")
        git(self.other, "add", "CONTACT.md")
        decision, reason, _ = self.check(f"cd '{self.other}' && git commit -m 'contact'")
        self.assertEqual(decision, "allow", reason)  # cleaned in other-repo, the repository it goes to
        self.assertNotIn(EMAIL, staged_text(self.other, "CONTACT.md"))
        self.assertNotIn(EMAIL, reason)
        self.assertIn(EMAIL, (self.project / "scratch-notes.txt").read_text(encoding="utf-8"))  # chat folder untouched

    def test_windows_paths_are_followed_with_forward_slashes(self):
        # A POSIX split would read each backslash as an escape; on Windows they are written as slashes first.
        command = 'git -C "D:\\work\\sample\\other-repo" push origin main'
        self.assertEqual(starhooks.windows_paths(command, windows=True),
                         'git -C "D:/work/sample/other-repo" push origin main')
        self.assertEqual(starhooks.windows_paths(command, windows=False), command)
        self.assertTrue(starhooks.same_destination("C:/Work/Backup.git", "c:\\work\\backup.git", windows=True))
        self.assertFalse(starhooks.same_destination("C:/Work/Backup.git", "c:\\work\\other.git", windows=True))
        self.assertFalse(starhooks.same_destination("C:/Work/Backup.git", "c:\\work\\backup.git", windows=False))
