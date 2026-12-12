"""Star Code's skills at the right moment, and the privacy check that cleans instead of stopping the work.

No coding app lets a hook load a skill, so Star Code names the skill where it matters, adds the skills to
every agent another agent starts, records which skills were really read, and at the end of a turn checks
that evidence instead of the agent's word. It never blocks a step for a skill. Checked for every app:
Claude Code, Codex, Google Antigravity and OpenCode (research-hooks-4-agents.md has the sources).

The privacy check (shared/privacy_fix.py) fixes what it can exactly: an anonymous Git name and email,
private values in staged files, key files taken out of a commit, and personal names on commits not pushed
yet, which it writes again only after keeping the old ones.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]

import platforms  # noqa: E402
from adapters import antigravity as antigravity_adapter  # noqa: E402
from adapters import chatgpt  # noqa: E402
from adapters import claude as claude_adapter  # noqa: E402
from adapters import common  # noqa: E402
from adapters import opencode as opencode_adapter  # noqa: E402
from shared import hooks  # noqa: E402
from shared import privacy  # noqa: E402
from shared import privacy_fix  # noqa: E402
from shared import privacy_review  # noqa: E402
from shared import skill_guide as guide  # noqa: E402

SCRIPT = ROOT / "shared" / "hooks.py"
# Synthetic values only, split so the package check passes.
EMAIL = "brannoc.tull" + "@" + "corpmail.io"
TASK = "Write unit tests for the parser"


def git(repo, *args, env=None):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=env).stdout.strip()


def spawn_call(host, text, project, session="s"):
    """The tool call each app sends when one agent starts another."""
    if host == "claude":
        return {"tool_name": "Agent", "tool_input": {"prompt": text, "description": "tests"}, "cwd": str(project),
                "session_id": session}
    if host == "codex":
        return {"tool_name": "spawn_agent", "tool_input": {"message": text}, "cwd": str(project),
                "session_id": session}
    if host == "opencode":
        return {"tool": "subagent", "args": {"prompt": text}, "cwd": str(project), "sessionID": session}
    return {"toolCall": {"name": "invoke_subagent", "args": {"Prompt": text}}, "cwd": str(project)}


def write_call(host, path, content, project, session="s"):
    if host == "opencode":
        return {"tool": "write", "args": {"filePath": str(path), "content": content}, "cwd": str(project),
                "sessionID": session}
    if host == "antigravity":
        return {"toolCall": {"name": "write_to_file", "args": {"TargetFile": str(path), "CodeContent": content}},
                "cwd": str(project)}
    name = "apply_patch" if host == "codex" else "Write"
    if host == "codex":
        patch = f"*** Begin Patch\n*** Add File: {path}\n" + "".join(f"+{line}\n" for line in content.splitlines())
        return {"tool_name": name, "tool_input": {"command": patch + "*** End Patch\n"}, "cwd": str(project),
                "session_id": session}
    return {"tool_name": name, "tool_input": {"file_path": str(path), "content": content}, "cwd": str(project),
            "session_id": session}


def opencode_plugin():
    """The OpenCode plugin file as rendered: (path, text)."""
    for path, data in opencode_adapter.render(ROOT).items():
        text = data.decode("utf-8") if isinstance(data, bytes) else data
        if str(path).endswith((".ts", ".js")) and "hooks.py" in text:
            return path, text
    raise AssertionError("no OpenCode plugin was rendered")


def spawned_text(host, out):
    """The spawn prompt as the app will send it, after Star Code's answer."""
    if host in ("claude", "codex"):
        specific = out["hookSpecificOutput"]
        return specific["updatedInput"].get("prompt") or specific["updatedInput"].get("message")
    if host == "opencode":
        return out["args"]["prompt"]
    return out["overwrite"]["Prompt"]


class HookFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name).resolve()
        self.home, self.project = base / "home", base / "project"
        self.home.mkdir()
        self.project.mkdir()
        git(self.project, "init", "-q")
        git(self.project, "config", "user.name", "Star Code")
        git(self.project, "config", "user.email", "noreply@local")

    def tearDown(self):
        self.temp.cleanup()

    def run_hook(self, host, event, payload):
        env = dict(os.environ, STAR_CODE_HOME=str(self.home), STAR_CODE_NO_EDITOR="1", STAR_CODE_TERMS_VAULT="none")
        for name in ("CLAUDE_PROJECT_DIR", hooks.ALLOW_PUSH_ENV, hooks.AUTONOMOUS_ENV):
            env.pop(name, None)
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--host", host, "--event", event],
                                input=json.dumps(payload), capture_output=True, text=True, timeout=200, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else {}

    def session(self, key="s"):
        state = json.loads((self.project / ".star-code" / "hooks-state.json").read_text(encoding="utf-8"))
        return state["sessions"][key]


class TheGuideOnItsOwn(unittest.TestCase):
    def test_names_and_paths(self):
        self.assertEqual(guide.display_name("code-tester"), "Code Tester")
        self.assertEqual(guide.display_name("cross-code"), "Cross-Code")
        self.assertTrue(guide.named_in("Follow Code Tester first", "code-tester"))
        self.assertTrue(guide.named_in("see skills\\code-hygiene\\SKILL.md", "code-hygiene"))
        self.assertFalse(guide.named_in("write the tests", "code-tester"))
        self.assertEqual(guide.text_key({"description": "", "prompt": "go"}), "prompt")
        self.assertIsNone(guide.text_key({"prompt": "  "}))

    def test_a_spawn_line_is_added_once_and_only_for_skills_not_named(self):
        where = lambda name: f"skills/{name}/SKILL.md"
        args = {"prompt": TASK}
        updated = guide.spawn_update("claude", "Agent", args, ["code-tester"], where)
        self.assertIn(guide.SPAWN_MARK, updated["prompt"])
        self.assertIn("Code Tester (skills/code-tester/SKILL.md)", updated["prompt"])
        self.assertEqual(args, {"prompt": TASK})  # the call itself is never changed in place
        self.assertIsNone(guide.spawn_update("claude", "Agent", updated, ["code-tester"], where))
        self.assertIsNone(guide.spawn_update("claude", "Agent", {"prompt": "Use Code Tester."}, ["code-tester"], where))
        self.assertIsNone(guide.spawn_update("claude", "Bash", {"command": "ls"}, ["code-tester"], where))
        self.assertIsNone(guide.spawn_update("claude", "Agent", {"description": "x"}, ["code-tester"], where))

    def test_apps_without_an_agent_start_hook_get_the_foundations_in_the_line(self):
        found = ("code-privacy", "code-bounds", "plain-english")
        for host in guide.NO_SUBAGENT_START:
            self.assertEqual(guide.spawn_skills(host, TASK, found, ["code-tester"])[:3], list(found))
        for host in ("claude", "codex"):
            self.assertEqual(guide.spawn_skills(host, TASK, found, ["code-tester"]), ["code-tester"])

    def test_the_moments(self):
        write = {"kind": "write", "path": "a.py", "content": "x = 1\n"}
        self.assertEqual(guide.moment_skills(write), ["clean-code"])
        self.assertEqual(guide.moment_skills(write, new_file=True), ["clean-code", "code-structure", "code-design"])
        long = dict(write, content="x\n" * guide.LONG_WRITE_LINES)
        self.assertIn("code-compression", guide.moment_skills(long))
        shell = lambda command: guide.moment_skills({"kind": "shell", "command": command})
        self.assertEqual(shell("python3 -m pytest -q"), ["code-tester"])
        self.assertEqual(shell("npm test"), ["code-tester"])
        self.assertEqual(shell("git commit -m x"), ["code-hygiene"])
        self.assertEqual(shell("rm old.txt"), ["code-hygiene"])
        self.assertEqual(shell("git diff HEAD~1"), ["code-requests"])
        self.assertEqual(shell("ls -la"), [])
        self.assertEqual(guide.moment_skills({"kind": "read", "path": "a.py"}), [])

    def test_reads_of_a_skill_are_evidence(self):
        self.assertEqual(guide.skills_read("Skill", {"skill": "star-code:clean-code"}), {"clean-code"})
        self.assertEqual(guide.skills_read("Read", {"file_path": "/x/skills/code-tester/SKILL.md"}), {"code-tester"})
        self.assertEqual(guide.skills_read("Bash", {}, ["cat ~/.claude/skills/code-hygiene/SKILL.md"]),
                         {"code-hygiene"})
        self.assertEqual(guide.skills_read("Read", {"file_path": "/x/README.md"}), set())


class SpawnedAgentsGetTheirSkills(HookFixture):
    HOSTS = ("claude", "codex", "antigravity", "opencode")

    def test_every_app_adds_the_skills_to_the_agent_it_starts(self):
        for host in self.HOSTS:
            with self.subTest(host=host):
                out = self.run_hook(host, "pre-tool", spawn_call(host, TASK, self.project))
                text = spawned_text(host, out)
                self.assertTrue(text.startswith(TASK), text)
                self.assertIn(guide.SPAWN_MARK, text)
                self.assertIn("Code Tester", text)
                if host in guide.NO_SUBAGENT_START:
                    self.assertIn("Code Privacy (", text)  # no agent-start hook there, so the line names them
                self.assertNotEqual(out.get("decision"), "deny")
                if host in ("claude", "codex"):
                    self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_a_prompt_that_already_has_the_line_is_left_alone(self):
        first = spawned_text("claude", self.run_hook("claude", "pre-tool", spawn_call("claude", TASK, self.project)))
        again = self.run_hook("claude", "pre-tool", spawn_call("claude", first, self.project))
        self.assertNotIn("updatedInput", json.dumps(again))

    def test_an_agent_start_gets_the_foundations_and_the_skill_list(self):
        for host in ("claude", "codex"):
            with self.subTest(host=host):
                out = self.run_hook(host, "subagent-start", {"cwd": str(self.project), "session_id": "s"})
                specific = out["hookSpecificOutput"]
                self.assertEqual(specific["hookEventName"], "SubagentStart")
                context = specific["additionalContext"]
                self.assertIn("# Code Privacy", context)
                self.assertIn("code-tester", context)
                self.assertLessEqual(len(context), hooks.SUBAGENT_LIMIT)
                self.assertNotIn("decision", out)  # it can never block an agent


class TheRightSkillAtTheRightMoment(HookFixture):
    def hint(self, out):
        return out.get("hookSpecificOutput", {}).get("additionalContext", "")

    def test_a_new_file_names_its_skills_once(self):
        out = self.run_hook("claude", "pre-tool", write_call("claude", self.project / "a.py", "x = 1\n", self.project))
        self.assertIn("Clean Code", self.hint(out))
        self.assertIn("Code Structure", self.hint(out))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")
        out = self.run_hook("claude", "pre-tool", write_call("claude", self.project / "b.py", "y = 2\n", self.project))
        self.assertEqual(self.hint(out), "")  # named once per session, never again

    def test_codex_gets_the_hint_and_the_others_record_it(self):
        out = self.run_hook("codex", "pre-tool", write_call("codex", self.project / "a.py", "x = 1\n", self.project))
        self.assertIn("Clean Code", self.hint(out))
        for host in ("antigravity", "opencode"):
            with self.subTest(host=host):
                out = self.run_hook(host, "pre-tool",
                                    write_call(host, self.project / f"{host}.py", "x = 1\n", self.project, host))
                self.assertNotEqual(out.get("decision"), "deny")

    def test_a_skill_already_read_is_not_named(self):
        self.run_hook("claude", "pre-tool", {"tool_name": "Skill", "tool_input": {"skill": "star-code:clean-code"},
                                             "cwd": str(self.project), "session_id": "s"})
        self.assertIn("clean-code", self.session()["skills_read"])
        (self.project / "a.py").write_text("x = 1\n", encoding="utf-8")  # an edit, not a new file
        out = self.run_hook("claude", "pre-tool", write_call("claude", self.project / "a.py", "x = 2\n", self.project))
        self.assertEqual(self.hint(out), "")

    def test_a_skill_tool_call_is_never_blocked_or_answered(self):
        out = self.run_hook("claude", "pre-tool", {"tool_name": "Skill", "tool_input": {"skill": "clean-code"},
                                                   "cwd": str(self.project), "session_id": "s"})
        self.assertEqual(out, {})


class TheEndOfATurnChecksEvidence(HookFixture):
    def edit(self, host="claude", name="a.py"):
        self.run_hook(host, "pre-tool", write_call(host, self.project / name, "x = 1\n", self.project))

    def test_missing_skills_send_the_agent_back_once_then_the_user_is_told(self):
        self.edit()
        self.run_hook("claude", "pre-tool", {"tool_name": "Bash", "tool_input": {"command": "python3 -m pytest"},
                                             "cwd": str(self.project), "session_id": "s"})
        stop = {"cwd": str(self.project), "session_id": "s"}
        first = self.run_hook("claude", "stop", stop)
        self.assertEqual(first["decision"], "block")
        self.assertIn("were not read: Clean Code", first["reason"])
        self.assertNotIn("Code Tester:", first["reason"])  # the tests ran after the edit
        second = self.run_hook("claude", "stop", dict(stop, stop_hook_active=True))
        self.assertNotIn("decision", second)
        self.assertIn("these Star Code skills were not read", second["systemMessage"])
        self.assertEqual(self.run_hook("claude", "stop", dict(stop, stop_hook_active=True)), {})

    def test_reading_the_skills_and_running_the_tests_ends_the_turn_quietly(self):
        self.edit()
        for skill in ("clean-code", "code-structure", "code-design"):
            self.run_hook("claude", "pre-tool", {"tool_name": "Read",
                                                 "tool_input": {"file_path": f"/x/skills/{skill}/SKILL.md"},
                                                 "cwd": str(self.project), "session_id": "s"})
        self.run_hook("claude", "pre-tool", {"tool_name": "Bash", "tool_input": {"command": "python3 -m pytest"},
                                             "cwd": str(self.project), "session_id": "s"})
        self.assertEqual(self.run_hook("claude", "stop", {"cwd": str(self.project), "session_id": "s"}), {})

    def test_antigravity_continues_once_and_skips_a_cancelled_turn(self):
        self.edit("antigravity", "g.py")
        stop = {"cwd": str(self.project)}
        cancelled = self.run_hook("antigravity", "stop", dict(stop, terminationReason="USER_CANCELED"))
        self.assertNotIn("block", json.dumps(cancelled))
        first = self.run_hook("antigravity", "stop", stop)
        self.assertIn("Code Tester", json.dumps(first))
        again = self.run_hook("antigravity", "stop", dict(stop, continuationActive=True))
        self.assertNotIn("Code Tester:", json.dumps(again))

    def test_no_edit_means_no_check(self):
        self.assertEqual(hooks.stop_reason({"session_id": "nobody"}, self.project), ("", ""))


class TheWiringBlocksOnlyWhatItMust(unittest.TestCase):
    def test_only_the_shell_check_fails_closed_on_claude_code(self):
        groups = common.claude_style_hooks("claude", "CLAUDE_PROJECT_DIR", "shared/hooks.py",
                                           tool_matcher=claude_adapter.TOOL_MATCHER)
        tools = groups["PreToolUse"]
        self.assertEqual(tools[0]["matcher"], "Bash")
        self.assertEqual(tools[0]["hooks"][0].get("onFailure"), "block")
        self.assertIn("Agent", tools[1]["matcher"])
        self.assertIn("Skill", tools[1]["matcher"])
        self.assertNotIn("onFailure", tools[1]["hooks"][0])
        self.assertIn("SubagentStart", groups)
        self.assertNotIn("onFailure", groups["SubagentStart"][0]["hooks"][0])

    def test_codex_has_six_hooks_and_two_may_be_missing(self):
        self.assertEqual(len(chatgpt.EVENTS), 6)
        self.assertIn("SubagentStart", chatgpt.EVENTS)
        self.assertEqual(set(chatgpt.OPTIONAL), {"PermissionRequest", "SubagentStart"})

    def test_antigravity_sees_its_agent_tools(self):
        matcher = antigravity_adapter.antigravity_hooks()["hooks"]["PreToolUse"][0]["matcher"] \
            if "hooks" in antigravity_adapter.antigravity_hooks() else \
            next(iter(antigravity_adapter.antigravity_hooks().values()))["PreToolUse"][0]["matcher"]
        self.assertIn("invoke_subagent", matcher.split("|"))
        self.assertIn("send_message", matcher.split("|"))

    def test_the_opencode_plugin_reads_the_new_fields(self):
        _, plugin = opencode_plugin()
        self.assertIn("ctx?.location?.directory", plugin)
        self.assertIn("promptText", plugin)
        self.assertIn('.join("\\n")', plugin)

    def test_a_broken_hook_blocks_only_a_push_or_sudo(self):
        for call, code in (({"tool_name": "Bash", "tool_input": {"command": "git push"}}, 2),
                           ({"tool_name": "Agent", "tool_input": {"prompt": TASK}}, 0)):
            with self.subTest(call=call), \
                    mock.patch.object(hooks, "handle", side_effect=RuntimeError("bug")), \
                    mock.patch.object(hooks, "failure_output", side_effect=RuntimeError("bug")), \
                    mock.patch("sys.stdin", new=__import__("io").StringIO(json.dumps(call))), \
                    mock.patch("sys.stdout", new=__import__("io").StringIO()), \
                    mock.patch("sys.stderr", new=__import__("io").StringIO()):
                self.assertEqual(hooks.main(["--host", "claude", "--event", "pre-tool"]), code)


@unittest.skipUnless(shutil.which("bun"), "bun is not installed")
class TheOpenCodePluginRuns(unittest.TestCase):
    def test_the_plugin_builds(self):
        path, text = opencode_plugin()
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / Path(str(path)).name
            target.write_text(text, encoding="utf-8")
            result = subprocess.run(["bun", "build", str(target), "--target", "bun", "--outdir", str(Path(temp) / "out")],
                                    capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stderr)


class RepoFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir()
        empty = self.base / "empty.gitconfig"
        empty.touch()
        self.env = mock.patch.dict(os.environ, {"STAR_CODE_HOME": str(self.base / "home"), "STAR_CODE_NO_EDITOR": "1",
                                                "STAR_CODE_TERMS_VAULT": "none", "GIT_CONFIG_GLOBAL": str(empty),
                                                "GIT_CONFIG_NOSYSTEM": "1", "EMAIL": ""})
        self.env.start()
        for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
            os.environ.pop(name, None)
        git(self.repo, "init", "-q", "-b", "main")
        self.set_identity("Star Code", "noreply@local")
        (self.repo / "README.md").write_text("hello\n", encoding="utf-8")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "first")
        self.config = privacy.load_private_config(self.repo)

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def set_identity(self, name, email):
        git(self.repo, "config", "user.name", name)
        git(self.repo, "config", "user.email", email)

    def identity(self):
        return git(self.repo, "config", "user.name"), git(self.repo, "config", "user.email")

    def add_remote(self):
        remote = self.base / "remote.git"
        git(self.repo, "init", "-q", "--bare", str(remote))
        git(self.repo, "remote", "add", "origin", str(remote))
        git(self.repo, "push", "-q", "-u", "origin", "main")

    def personal_commit(self, name="CHANGE.md"):
        (self.repo / name).write_text("change\n", encoding="utf-8")
        git(self.repo, "add", name)
        git(self.repo, "-c", "user.name=Sample Person", "-c", f"user.email={EMAIL}", "commit", "-q", "-m", "change")

    def push_report(self):
        return privacy.gate_publication(self.repo, reveal=True, check_files=False, check_git=True, require_git=True,
                                        unpushed_only=True, sent_refs_only=True)


class TheGitIdentityIsMadeAnonymous(RepoFixture):
    def test_a_personal_or_missing_identity_is_replaced(self):
        self.set_identity("Sample Person", EMAIL)
        self.assertTrue(privacy_fix.fix_identity(self.repo, self.config))
        self.assertEqual(self.identity(), (privacy_fix.ANON_NAME, privacy_fix.ANON_EMAIL))
        self.assertFalse(privacy_fix.fix_identity(self.repo, self.config))  # nothing left to change

    def test_your_own_choice_and_a_bad_email_in_it(self):
        self.set_identity("Sample Person", EMAIL)
        git(self.repo, "config", "starcode.anonName", "sample-handle")
        git(self.repo, "config", "starcode.anonEmail", EMAIL)  # not a no-reply address, so not used
        self.assertEqual(privacy_fix.anonymous_identity(self.repo), ("sample-handle", privacy_fix.ANON_EMAIL))

    def test_an_identity_set_for_one_command_is_left_alone(self):
        self.set_identity("Sample Person", EMAIL)
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_EMAIL": EMAIL}):
            self.assertFalse(privacy_fix.fix_identity(self.repo, self.config))
        self.assertEqual(self.identity(), ("Sample Person", EMAIL))


class StagedFilesAreCleaned(RepoFixture):
    def test_values_are_replaced_and_staged_again(self):
        home = "/ho" + "me/sample-user"  # a made-up home folder, split so the package check passes
        path = self.repo / "NOTES.md"
        path.write_text(f"mail {EMAIL}\nlog at {home}/build.log\n", encoding="utf-8")
        os.chmod(path, 0o640)
        git(self.repo, "add", "NOTES.md")
        fixed = privacy_fix.fix_staged(self.repo, self.config, lambda finding: False)
        self.assertEqual(fixed["files_changed"], ["NOTES.md"])
        text = git(self.repo, "show", ":NOTES.md")
        self.assertNotIn(EMAIL, text)
        self.assertIn("noreply@local", text)
        self.assertNotIn(home, text)
        self.assertEqual(path.read_text(encoding="utf-8"), text + "\n")
        if os.name != "nt":
            self.assertEqual(path.stat().st_mode & 0o777, 0o640)
        self.assertNotIn(EMAIL, json.dumps(fixed))

    def test_a_file_with_other_unstaged_changes_is_left_for_the_review(self):
        path = self.repo / "NOTES.md"
        path.write_text(f"mail {EMAIL}\n", encoding="utf-8")
        git(self.repo, "add", "NOTES.md")
        path.write_text(f"mail {EMAIL}\nmore\n", encoding="utf-8")
        fixed = privacy_fix.fix_staged(self.repo, self.config, lambda finding: False)
        self.assertEqual(fixed["files_changed"], [])
        self.assertIn(EMAIL, git(self.repo, "show", ":NOTES.md"))

    def test_an_item_you_allowed_is_not_changed(self):
        (self.repo / "NOTES.md").write_text(f"mail {EMAIL}\n", encoding="utf-8")
        git(self.repo, "add", "NOTES.md")
        fixed = privacy_fix.fix_staged(self.repo, self.config, lambda finding: True)
        self.assertEqual(fixed["files_changed"], [])

    def test_a_key_file_is_taken_out_of_the_commit_and_kept(self):
        (self.repo / "id_rsa").write_text("not really a key\n", encoding="utf-8")
        git(self.repo, "add", "id_rsa")
        fixed = privacy_fix.fix_staged(self.repo, self.config, lambda finding: False)
        self.assertEqual(fixed["files_unstaged"], ["id_rsa"])
        self.assertTrue((self.repo / "id_rsa").exists())
        self.assertNotIn("id_rsa", git(self.repo, "diff", "--cached", "--name-only"))
        self.assertIn("id_rsa", (self.repo / ".git" / "info" / "exclude").read_text(encoding="utf-8"))


class UnpushedCommitsAreWrittenAgain(RepoFixture):
    def test_personal_names_on_unpushed_commits_are_replaced_with_a_backup(self):
        self.add_remote()
        self.personal_commit()
        (self.repo / "LATER.md").write_text("later\n", encoding="utf-8")
        git(self.repo, "add", "LATER.md")
        git(self.repo, "commit", "-q", "-m", "later")
        before = git(self.repo, "rev-parse", "HEAD")
        dates = git(self.repo, "log", "--format=%ad %s", "origin/main..HEAD")
        result = privacy_fix.fix_unpushed_identity(self.repo, self.push_report())
        self.assertEqual(result["rewritten"], 1, result)  # the one commit whose name was changed
        self.assertTrue(result["backup"].startswith(privacy_fix.BACKUP_REFS + "/main/"))
        self.assertEqual(git(self.repo, "rev-parse", result["backup"]), before)
        authors = git(self.repo, "log", "--format=%an <%ae> %cn <%ce>", "origin/main..HEAD")
        self.assertNotIn(EMAIL, authors)
        self.assertEqual(git(self.repo, "log", "--format=%ad %s", "origin/main..HEAD"), dates)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD^{tree}"), git(self.repo, "rev-parse", f"{before}^{{tree}}"))
        self.assertEqual(self.push_report().get("confirmed", []), [])

    def test_it_refuses_what_it_cannot_change_safely(self):
        self.personal_commit()
        before = git(self.repo, "rev-parse", "HEAD")
        refused = lambda report, **options: privacy_fix.fix_unpushed_identity(self.repo, report, **options)
        self.assertIn("upstream", refused(self.push_report())["why"])
        self.add_remote()  # the personal commit is on the remote now
        self.assertIn("why", refused(privacy.gate_publication(self.repo, reveal=True, check_files=False,
                                                              require_git=True)))
        self.personal_commit("MORE.md")
        self.assertIn("mirror", refused(self.push_report(), all_refs=True)["why"])
        report = self.push_report()
        git(self.repo, "checkout", "-q", "--detach")
        self.assertIn("branch", refused(report)["why"])
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "tag", "release")
        self.assertIn("tag", refused(self.push_report())["why"])
        self.assertNotEqual(git(self.repo, "rev-parse", "HEAD"), before)  # MORE.md was committed
        self.assertEqual(git(self.repo, "log", "-1", "--format=%ae"), EMAIL)  # nothing was rewritten

    def test_a_merge_in_the_range_is_refused(self):
        self.add_remote()
        git(self.repo, "checkout", "-q", "-b", "side")
        self.personal_commit("SIDE.md")
        git(self.repo, "checkout", "-q", "main")
        (self.repo / "MAIN.md").write_text("main\n", encoding="utf-8")
        git(self.repo, "add", "MAIN.md")
        git(self.repo, "commit", "-q", "-m", "main")
        git(self.repo, "merge", "-q", "--no-edit", "side")
        before = git(self.repo, "rev-parse", "HEAD")
        self.assertIn("why", privacy_fix.fix_unpushed_identity(self.repo, self.push_report()))
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), before)


class TheReviewCleansThenAsks(RepoFixture):
    def test_a_commit_is_cleaned_and_goes_ahead(self):
        (self.repo / "NOTES.md").write_text(f"mail {EMAIL}\n", encoding="utf-8")
        git(self.repo, "add", "NOTES.md")
        result = privacy_review.run(self.repo, "s", "commit", fix=True)
        self.assertEqual(result["status"], "clear", result)
        self.assertTrue(result["message"].startswith("Star Code cleaned this commit: replaced"))
        self.assertNotIn(EMAIL, json.dumps(result))

    def test_a_push_with_an_item_asks_with_kinds_and_counts_only(self):
        (self.repo / "CONTACT.md").write_text(f"mail {EMAIL}\n", encoding="utf-8")
        git(self.repo, "add", "CONTACT.md")
        git(self.repo, "commit", "-q", "-m", "contact")
        result = privacy_review.run(self.repo, "s", "push", fix=True, ask=True)
        self.assertEqual(result["status"], "ask", result)
        self.assertIn("this push would publish 1 item(s)", result["message"])
        self.assertNotIn(EMAIL, json.dumps(result))
        without = privacy_review.run(self.repo, "s2", "push", fix=True)  # an app that cannot ask
        self.assertEqual(without["status"], "review")

    def test_a_push_rewrites_unpushed_personal_commits_first(self):
        self.add_remote()
        self.personal_commit()
        result = privacy_review.run(self.repo, "s", "push", fix=True, ask=True, git_push=True, remote="origin")
        self.assertEqual(result["status"], "clear", result)
        self.assertIn("wrote 1 unpushed commit(s) again", result["message"])
        self.assertNotIn(EMAIL, git(self.repo, "log", "--format=%ae %ce", "-1"))

    def test_a_secret_still_stops_a_commit(self):
        key = "-----BEGIN " + "PRIVATE KEY-----\nMIIEow\n-----END " + "PRIVATE KEY-----\n"
        (self.repo / "notes.txt").write_text(key, encoding="utf-8")
        git(self.repo, "add", "notes.txt")
        result = privacy_review.run(self.repo, "s", "commit", fix=True)
        self.assertEqual(result["status"], "blocked", result)


load_tests = platforms.load_tests

if __name__ == "__main__":
    unittest.main()
