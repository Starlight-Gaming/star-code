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
        self.assertIn("1 item(s) you chose to keep out, in CONTACT.md", result["message"])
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

    def test_a_found_item_blocks_the_push_with_a_count_only(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        self.commit()
        decision, reason, notice = self.check("git push origin main")
        self.assertEqual(decision, "deny")
        self.assertIn("found 1 item(s)", reason)
        self.assertNotIn(EMAIL, reason + notice)

    def test_a_commit_with_a_staged_item_waits_for_the_review(self):
        self.write("CONTACT.md", f"write to {EMAIL}\n")
        git(self.project, "add", "CONTACT.md")
        decision, reason, _ = self.check("git commit -m 'add contact'")
        self.assertEqual(decision, "deny")
        self.assertIn("before this commit", reason)
        self.assertNotIn(EMAIL, reason)

    def test_no_networking(self):
        import ast
        tree = ast.parse((ROOT / "shared" / "privacy_review.py").read_text(encoding="utf-8"))
        names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        names += [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        self.assertFalse({m.split(".")[0] for m in names} & {"socket", "ssl", "urllib", "http", "requests"})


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


load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
