#!/usr/bin/env python3
"""Enforce the Star Code foundations through host lifecycle hooks.

One script serves every supported host. Each host's hook file calls it with
``--host`` and ``--event`` and passes the host's JSON payload on standard input.
The script answers in that host's own output format.

Events:
  session-start  inject the three foundations and the skill activation map
  prompt         remind the foundations and name the task skills a request matches
  pre-tool       check file writes and shell commands before they run
  stop           ask once for tests when files changed after the last test run
  permission     Claude Code is about to show its own permission dialog; in autonomous
                 mode Star Code answers it (allow, or deny for a step it blocks)

Prompts: Star Code asks the user about two things only, and only on hosts that
can ask (Claude Code and Antigravity):
  sudo    a command that raises privileges (sudo, doas, su, pkexec, run0, gsudo, runas)
  push    a command that sends the repository or a package off this computer:
          git push, gh pr create or merge, gh release create, upload or edit,
          gh repo create, gh gist create, and package or image publishing
Every other step that passes the checks is approved. On Claude Code that is
permissionDecision "allow", which skips Claude Code's own prompt; the user's own
deny and ask rules in their Claude Code settings still apply. Other hosts get no
decision, so their own approval settings decide.

Automated workloads: with the environment variable STAR_CODE_ALLOW_PUSH=1 set
where the host runs, a push that passes the privacy gate goes through with no
prompt. It is off by default, only the user can set it (Star Code blocks steps
that would write it into settings or shell files), and sudo still asks.

Autonomous mode (/autonomous-mode, or STAR_CODE_AUTONOMOUS=1 for headless runs) is
for runs that must go start to finish with nobody there. Sudo and local commits then
go through without a question, while pushes still ask (unless /always-allow is on). On
Claude Code and Codex the PermissionRequest hook answers the app's own dialogs (web
fetches, MCP tools, edits in .git or .claude) with allow, except for a push. Every block
below stays.
On Claude Code (Linux and other POSIX systems) a sudo that needs a password then opens
a password box on the desktop; see "sudo password box" below.

Blocks (never prompts): a push whose privacy gate fails or cannot run, a file
write that adds a confirmed private value to a file Git would publish, a step
that would turn on STAR_CODE_ALLOW_PUSH or autonomous mode, and a delete of the filesystem root,
the home folder, the project folder or the project's .git folder.

The script uses only the Python standard library. An internal error never
looks like a pass: Claude Code shows a warning to the user, a push is blocked,
and a sudo command still asks.
"""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path, PurePosixPath


BUNDLE = Path(__file__).resolve().parent.parent
# Written only by a global install (one install in the home folder for every project). It names the
# instruction files that hold the Star Code section, relative to BUNDLE.
SCOPE_FILE = BUNDLE / "shared" / "install-scope.json"
# The install receipt each host's project install leaves in the project.
HOST_ADAPTER = {"claude": "claude", "codex": "chatgpt", "antigravity": "antigravity", "opencode": "opencode"}
HOSTS = ("claude", "codex", "antigravity", "opencode")
EVENTS = ("session-start", "prompt", "pre-tool", "stop", "permission", "subagent-start")
STATE_FILE = ".star-code/hooks-state.json"
LOCK_FILE_NAME = "hooks-state.lock"
INSTRUCTION_FILES = {
    "claude": ("CLAUDE.md",),
    "codex": ("AGENTS.md",),
    "opencode": ("AGENTS.md",),
    "antigravity": (),
}
MERGE_START = "<!-- star-code:start -->"
MERGE_END = "<!-- star-code:end -->"
GATE_TIMEOUT = 120
DEFAULT_FOUNDATIONS = ("code-privacy", "code-bounds", "plain-english")
# Hosts that can stop and ask the user. On the others Star Code stays silent where it would ask.
ASKING_HOSTS = ("claude", "antigravity")
# Set to 1 (or true, yes, on) where the host runs to let pushes that pass the privacy gate through.
ALLOW_PUSH_ENV = "STAR_CODE_ALLOW_PUSH"
# Set to 1 (or true, yes, on) where the host runs to turn on autonomous mode for that run.
AUTONOMOUS_ENV = "STAR_CODE_AUTONOMOUS"
# Shown to the user (Claude Code systemMessage) every time the session-start hook runs.
# It comes only from a hook that ran in this session, so its absence means protection is not verified.
PROTECTION_ON = (
    "Star Code protection is on for this session: it asks only before sudo and pushes, and checks "
    "privacy before every push."
)
PUSH_AUTO = "Pushes that pass the privacy check go through without asking (STAR_CODE_ALLOW_PUSH is on)."
AUTONOMOUS_ON = (
    "Autonomous mode is on: Star Code asks only before pushes. Commits, sudo (a password box opens when sudo needs "
    "your password) and the app's own approval prompts go through. Unsafe deletes, secrets and failed privacy "
    "checks are still blocked."
)
UNVERIFIED = "Protection is not verified until this is fixed."

# Task skills switch on by the kind of request. Each pattern is matched on word boundaries.
TASK_ROUTES = (
    ("cross-code", r"new project|start a project|start (?:a|my) (?:new )?(?:app|game|site|website|tool)|i want to (?:build|make)|build me"),
    ("code-design", r"design|architecture|architect|plan(?:ning)? (?:the|a|how)|schema|data model|api shape"),
    ("code-structure", r"structure|organi[sz]e|folder|layout|module|split (?:up|into)|move files"),
    ("clean-code", r"clean ?up|refactor|readab\w*|tidy|simplif\w*|messy"),
    ("code-tester", r"tests?|testing|bug|broken|failing|fails|crash\w*|error|regression|fix"),
    ("code-requests", r"review|pull request|\bpr\b|diff|feedback|code review"),
    ("code-hygiene", r"dependenc\w*|upgrade|update|outdated|version|lint|stale|branches|delete|remove|uninstall"),
    ("code-compression", r"compress\w*|shorten|condense|minif\w*|too long|smaller"),
    ("plain-english", r"explain|what does|why does|how does|walk me through|understand"),
)

# Programs that run a command with raised privileges.
ESCALATORS = frozenset({"sudo", "doas", "su", "pkexec", "run0", "gsudo", "runas"})
# Programs that only wrap the command after them. Star Code looks through them.
WRAPPERS = frozenset({"env", "command", "exec", "nohup", "time", "nice", "ionice", "timeout", "stdbuf", "xargs", "builtin"})
SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "fish"})
# Pushes: program, then the words that make it a push. A sequence of None matches any subcommand.
PUSHES = (
    ("git", ("push",)),
    ("gh", ("pr", "create")), ("gh", ("pr", "merge")),
    ("gh", ("release", "create")), ("gh", ("release", "upload")), ("gh", ("release", "edit")),
    ("gh", ("repo", "create")), ("gh", ("gist", "create")),
    ("npm", ("publish",)), ("pnpm", ("publish",)), ("yarn", ("publish",)), ("yarn", ("npm", "publish")),
    ("bun", ("publish",)), ("uv", ("publish",)), ("poetry", ("publish",)), ("twine", ("upload",)),
    ("cargo", ("publish",)), ("gem", ("push",)), ("docker", ("push",)), ("podman", ("push",)),
    ("dotnet", ("nuget", "push")), ("nuget", ("push",)), ("vsce", ("publish",)), ("ovsx", ("publish",)),
)
# Used only when a command cannot be split into words, so a push is never missed.
GIT_OPTIONS = r"(?:(?:-[cC]\s+\S+|--[a-z][a-z-]*(?:=\S+)?)\s+)*"
PUSH_PATTERNS = (
    rf"\bgit\s+{GIT_OPTIONS}push\b",
    r"\bgh\s+(?:pr\s+(?:create|merge)|release\s+(?:create|upload|edit)|repo\s+create|gist\s+create)\b",
    r"\b(?:npm|pnpm|yarn|bun|uv|poetry|vsce|ovsx)\s+publish\b",
    r"\btwine\s+upload\b",
    r"\bcargo\s+publish\b",
    r"\b(?:gem|docker|podman|nuget)\s+push\b",
)
ESCALATION_PATTERN = re.compile(r"(?:^|[\s;&|(`'\"])(?:sudo|doas|pkexec|run0|gsudo|runas)(?=\s|$)|-Verb\s+RunAs\b", re.IGNORECASE)
# Files where a step could turn on STAR_CODE_ALLOW_PUSH or STAR_CODE_AUTONOMOUS for later sessions or runs.
SETTINGS_LIKE = re.compile(
    r"^(?:settings(?:\.local)?\.json|hooks\.json|config\.toml|\.env.*|\..*rc|\.(?:bash_|z)?profile|.*\.ya?ml|.*\.sh|.*\.ps1)$",
    re.IGNORECASE,
)
# Claude Code tools the pre-tool check reads. In a permission dialog for any other tool Star Code
# has nothing to check, so autonomous mode simply allows it.
CHECKED_TOOLS = frozenset({"write", "edit", "multiedit", "notebookedit", "bash", "read", "grep", "glob"})
# Tools that only read. They are checked for one thing: the user's private-terms list, which the assistant
# may not read or change. Every other read gets no answer, so the app's own read permissions still apply.
READ_TOOLS = frozenset({"read", "grep", "glob", "notebookread", "view_file", "read_file", "list_dir", "ls", "list"})
# Read tools that only list file names, never what is inside the files.
LIST_TOOLS = frozenset({"glob", "list_dir", "ls", "list"})
# Tools that put a question to the user. Autonomous mode never answers those for them.
USER_QUESTION_TOOLS = frozenset({"askuserquestion", "exitplanmode"})
TEST_PATTERNS = (
    r"\bpytest\b", r"\bpython3?\s+(?:-\S+\s+)*-m\s+(?:unittest|pytest)\b", r"\btox\b", r"\bnox\b",
    r"\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b", r"\bjest\b", r"\bvitest\b", r"\bmocha\b",
    r"\bcargo\s+test\b", r"\bgo\s+test\b", r"\bmake\s+(?:test|check)\b", r"\bdotnet\s+test\b",
    r"\bmvn\s+(?:\S+\s+)*test\b", r"\bgradlew?\s+(?:\S+\s+)*test\b", r"\bswift\s+test\b",
    r"\bctest\b", r"\brspec\b", r"\bphpunit\b",
)


# ---------- loading the installed bundle ----------

def _registry():
    try:
        return json.loads((BUNDLE / "shared/commands.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def foundations():
    ordered = tuple(_registry().get("foundations", DEFAULT_FOUNDATIONS))
    if not ordered or ordered[0] != "code-privacy":
        return DEFAULT_FOUNDATIONS
    return ordered


def skill_path(name):
    return BUNDLE / "skills" / name / "SKILL.md"


def skill_body(name):
    """Return a skill's text without its front matter, or None when it cannot be read."""
    try:
        text = skill_path(name).read_text(encoding="utf-8")
    except OSError:
        return None
    if text.startswith("---\n") and "\n---\n" in text[4:]:
        text = text.split("\n---\n", 1)[1]
    return text.strip()


def display_path(path, project):
    try:
        return str(PurePosixPath(Path(path).resolve().relative_to(project.resolve())))
    except ValueError:
        return str(path)


# ---------- project, payload and state ----------

def find_project(payload):
    candidates = [os.environ.get("CLAUDE_PROJECT_DIR"), payload.get("cwd"), payload.get("directory")]
    workspaces = payload.get("workspacePaths") or payload.get("workspace_paths") or []
    if isinstance(workspaces, list) and workspaces:
        candidates.insert(1, workspaces[0])
    for item in candidates:
        if isinstance(item, str) and item and Path(item).is_dir():
            return Path(item).resolve()
    for parent in BUNDLE.parents:
        if any(parent.glob(".star-code-install-*.json")):
            return parent
    return Path.cwd().resolve()


def private_folder(project):
    """Create .star-code/ if needed and keep everything in it out of Git.

    The folder holds the hook state (with this project's full path), the profile and the private
    privacy terms, so a "git add -A" must never pick it up. An existing .gitignore there is kept.
    """
    folder = project / ".star-code"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink():
        raise OSError("the .star-code folder is a link")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(folder / ".gitignore", flags, 0o600)
    except FileExistsError:
        return folder
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write("# Star Code keeps this folder private. Nothing in it belongs in Git.\n*\n")
    return folder


def load_state(project):
    try:
        data = json.loads((project / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(project, state):
    """Write the state through a unique private temporary file, then swap it in."""
    folder = project / ".star-code"
    if folder.is_symlink():
        return
    temporary = None
    try:
        private_folder(project)
        descriptor, name = tempfile.mkstemp(prefix=".hooks-state.", suffix=".tmp", dir=folder)
        temporary = Path(name)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(state, stream, indent=2, sort_keys=True)
        _replace(temporary, project / STATE_FILE)
        temporary = None
    except OSError:
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink()
            except OSError:
                pass


@contextmanager
def state_lock(project, timeout=5.0):
    """Hold the project's hook state lock while it is read, changed and saved.

    Yields True once locked. Yields False when the lock cannot be taken within
    ``timeout`` seconds or at all, so the caller skips its update rather than
    overwrite another hook's. A hook never waits longer than that.
    """
    folder = project / ".star-code"
    descriptor = None
    locked = False
    try:
        if not folder.is_symlink():
            private_folder(project)
            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            descriptor = os.open(folder / LOCK_FILE_NAME, flags, 0o600)
    except OSError:
        descriptor = None
    try:
        if descriptor is not None:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        os.lseek(descriptor, 0, os.SEEK_SET)
                        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    locked = True
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        break
                    time.sleep(0.02)
        yield locked
    finally:
        if descriptor is not None:
            if locked:
                try:
                    if os.name == "nt":
                        import msvcrt
                        os.lseek(descriptor, 0, os.SEEK_SET)
                        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(descriptor, fcntl.LOCK_UN)
                except OSError:
                    pass
            os.close(descriptor)


def session_key(payload):
    for key in ("session_id", "sessionId", "conversationId", "sessionID"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value[:120]
    return "default"


def update_state(project, change):
    """Run change(state) on the project's hook state under the lock. Return False if it could not."""
    with state_lock(project) as locked:
        if not locked:
            return False
        state = load_state(project)
        change(state)
        save_state(project, state)
        return True


def record_session(project, key, stamps):
    """Merge new timestamps into one session's state under the lock, keeping the latest of each."""
    with state_lock(project) as locked:
        if not locked:
            return
        state = load_state(project)
        sessions = state.get("sessions")
        if not isinstance(sessions, dict):
            sessions = state["sessions"] = {}
        session = sessions.get(key)
        if not isinstance(session, dict):
            session = sessions[key] = {}
        for name, value in stamps.items():
            previous = session.get(name, 0)
            session[name] = max(previous, value) if isinstance(previous, (int, float)) else value
        save_state(project, state)


def _guide():
    sys.path.insert(0, str(BUNDLE))
    from shared import skill_guide
    return skill_guide


def task_skills():
    """The installed skills other than the foundations, in a fixed order."""
    found = set(foundations())
    try:
        names = sorted(entry.name for entry in (BUNDLE / "skills").iterdir() if (entry / "SKILL.md").is_file())
    except OSError:
        return []
    return [name for name in names if name not in found]


def skill_where(project):
    """A function giving the path to show for a skill's SKILL.md."""
    return lambda name: display_path(skill_path(name), project)


def _session(state, key):
    sessions = state.get("sessions")
    if not isinstance(sessions, dict):
        sessions = state["sessions"] = {}
    session = sessions.get(key)
    if not isinstance(session, dict):
        session = sessions[key] = {}
    return session


def _names(session, field):
    value = session.get(field)
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def session_skills(project, key):
    """(read, due, named) skill lists for one session. Empty lists when there is no state."""
    sessions = load_state(project).get("sessions")
    session = sessions.get(key) if isinstance(sessions, dict) else None
    if not isinstance(session, dict):
        return [], [], []
    return _names(session, "skills_read"), _names(session, "skills_due"), _names(session, "skills_named")


def record_evidence(project, key, read=(), due=(), named=(), stamps=None):
    """Add skills read, due and named (and any timestamps) to one session's state under the lock.

    Writes nothing when nothing is new, so an ordinary tool call costs no file write.
    """
    read, due, named = set(read), set(due), set(named)
    old_read, old_due, old_named = session_skills(project, key)
    if read <= set(old_read) and due <= set(old_due) | set(old_read) and named <= set(old_named) and not stamps:
        return
    with state_lock(project) as locked:
        if not locked:
            return
        state = load_state(project)
        session = _session(state, key)
        for field, new in (("skills_read", read), ("skills_due", due), ("skills_named", named)):
            current = _names(session, field)
            session[field] = current + sorted(item for item in new if item not in current)
        for name, value in (stamps or {}).items():
            previous = session.get(name, 0)
            session[name] = max(previous, value) if isinstance(previous, (int, float)) else value
        save_state(project, state)


# ---------- always allow pushes ----------

ALWAYS_ALLOW_NAMES = frozenset({"always-allow", "aways-allow", "star-code:always-allow", "star-code:aways-allow"})
ALWAYS_ALLOW_COMMAND = "/always-allow"


def env_allows_push():
    return os.environ.get(ALLOW_PUSH_ENV, "").strip().casefold() in ("1", "true", "yes", "on")


def project_allows_push(project):
    entry = load_state(project).get("always_allow_push")
    return isinstance(entry, dict) and entry.get("on") is True and entry.get("project") == str(project)


def pushes_allowed(project):
    """Tell whether pushes that pass the privacy gate go through without asking. Autonomous mode does not: there
    pushes still ask (the person's rule: local commits go through, pushes do not)."""
    return env_allows_push() or project_allows_push(project)


def _switch_request(text, names):
    """Return "on", "off" or "status" when a whole message is one of the named slash commands, else ""."""
    if not isinstance(text, str) or len(text) > 60:
        return ""
    words = text.strip().split()
    if not words or not words[0].startswith("/") or words[0][1:].casefold() not in names:
        return ""
    argument = words[1].casefold() if len(words) == 2 else "" if len(words) == 1 else None
    return {"": "on", "on": "on", "off": "off", "status": "status"}.get(argument, "")


def always_allow_request(text):
    """Return "on", "off" or "status" when a whole message is the /always-allow command, else ""."""
    return _switch_request(text, ALWAYS_ALLOW_NAMES)


def set_always_allow(project, request):
    """Handle the user's own /always-allow message. Return the line shown to them."""
    if request == "status":
        if env_allows_push():
            return (f"Star Code: pushes go through without asking because {ALLOW_PUSH_ENV} is set. "
                    "Pushes that fail the privacy check are still blocked, and sudo still asks.")
        if project_allows_push(project):
            return (f"Star Code: pushes in {project.name} go through without asking. Pushes that fail the privacy "
                    f"check are still blocked, and sudo still asks. Type {ALWAYS_ALLOW_COMMAND} off to ask again.")
        return f"Star Code asks before every push in {project.name}. Type {ALWAYS_ALLOW_COMMAND} to stop asking."
    if request == "off":
        if not update_state(project, lambda state: state.pop("always_allow_push", None)):
            return "Star Code could not change the setting because its state file was busy. Nothing changed. Try again."
        line = f"Star Code asks before every push in {project.name} again."
        if env_allows_push():
            line += f" {ALLOW_PUSH_ENV} is still set where Claude Code runs, so pushes still go through until it is unset."
        return line

    def turn_on(state):
        state["always_allow_push"] = {"on": True, "project": str(project), "since": time.time()}
    if not update_state(project, turn_on):
        return "Star Code could not change the setting because its state file was busy. Nothing changed. Try again."
    return (f"Star Code won't ask before pushes in {project.name} from now on, in this and later sessions. "
            "Every push still has to pass the privacy check, and sudo still asks. "
            f"Type {ALWAYS_ALLOW_COMMAND} off to ask again.")


# ---------- autonomous mode ----------

AUTONOMOUS_NAMES = frozenset({"autonomous-mode", "autonomous", "star-code:autonomous-mode", "star-code:autonomous"})
AUTONOMOUS_COMMAND = "/autonomous-mode"


def env_autonomous():
    return os.environ.get(AUTONOMOUS_ENV, "").strip().casefold() in ("1", "true", "yes", "on")


def project_autonomous(project):
    entry = load_state(project).get("autonomous")
    return isinstance(entry, dict) and entry.get("on") is True and entry.get("project") == str(project)


def autonomous_on(project):
    """Tell whether Star Code should ask about nothing in this project (see AUTONOMOUS_ON)."""
    return env_autonomous() or project_autonomous(project)


def autonomous_request(text):
    """Return "on", "off" or "status" when a whole message is the /autonomous-mode command, else ""."""
    return _switch_request(text, AUTONOMOUS_NAMES)


def set_autonomous(project, request):
    """Handle the user's own /autonomous-mode message. Return the line shown to them."""
    kept = ("Unsafe deletes, secrets in tracked files and pushes that fail the privacy check are still blocked.")
    # The person's rule (Dec 12): in autonomous mode local commits go through, pushes still ask.
    if request == "status":
        if env_autonomous():
            return (f"Star Code is in autonomous mode because {AUTONOMOUS_ENV} is set. It asks only before pushes"
                    + (" (and /always-allow lets those through too)" if pushes_allowed(project) else "") + f". {kept}")
        if project_autonomous(project):
            return (f"Star Code is in autonomous mode in {project.name}: it asks only before pushes"
                    + (" (and /always-allow lets those through too)" if pushes_allowed(project) else "") + f". {kept} "
                    f"Type {AUTONOMOUS_COMMAND} off to turn it off.")
        return (f"Autonomous mode is off in {project.name}: Star Code asks before sudo"
                + ("" if pushes_allowed(project) else " and pushes")
                + f". Type {AUTONOMOUS_COMMAND} to turn it on.")
    if request == "off":
        if not update_state(project, lambda state: state.pop("autonomous", None)):
            return "Star Code could not change the setting because its state file was busy. Nothing changed. Try again."
        line = (f"Autonomous mode is off in {project.name}. Star Code asks before sudo"
                + ("" if project_allows_push(project) or env_allows_push() else " and pushes")
                + " again, and the app shows its own approval prompts again.")
        if env_autonomous():
            line += f" {AUTONOMOUS_ENV} is still set where Claude Code runs, so autonomous mode stays on until it is unset."
        return line

    def turn_on(state):
        state["autonomous"] = {"on": True, "project": str(project), "since": time.time()}
    if not update_state(project, turn_on):
        return "Star Code could not change the setting because its state file was busy. Nothing changed. Try again."
    return (f"Autonomous mode is on in {project.name}, in this and later sessions. Star Code asks only before "
            "pushes" + (" (and /always-allow lets those through too)" if pushes_allowed(project) else "") + ": "
            "commits, sudo and the app's own approval prompts go through. "
            "When sudo needs your password, a password box opens on your desktop. "
            f"{kept} Type {AUTONOMOUS_COMMAND} off to turn it off.")


# ---------- sudo password box (every platform) ----------

# Coding apps run commands with no terminal they can type into, so a sudo that needs a password would
# stall or fail. Star Code puts a small sudo wrapper first on the command's PATH. The wrapper runs the
# real sudo with -A and SUDO_ASKPASS set to a helper that opens a password box on the desktop: on macOS
# with osascript (the system's own dialog), on Linux with kdialog, ksshaskpass, zenity and similar.
# sudo -A opens the box only when it really needs a password. The password goes from the box straight
# to sudo: Star Code, its state and the coding app never see it. With no desktop, the wrapper runs
# sudo -n, which fails at once with a clear message instead of waiting for a terminal.
# Claude Code and OpenCode let Star Code add the prefix itself. Codex and Antigravity cannot change a
# command, so Star Code stops the first try and gives the exact prefix to run it again with.
SUDO_FOLDER = ".star-code/sudo"
SUDO_WORD = re.compile(r"(?:^|[\s;&|(`'\"])sudo(?=\s|$)")
SUDO_WRAPPER = r"""#!/bin/sh
# Star Code: run sudo with a desktop password box.
# The password goes from the box straight to sudo. This script never reads it.
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
helper="$(dirname -- "$here")/askpass"
real=""
saved_ifs=$IFS
IFS=:
for dir in $PATH; do
  [ -n "$dir" ] || dir=.
  resolved=$(CDPATH= cd -- "$dir" 2>/dev/null && pwd -P) || continue
  [ "$resolved" = "$here" ] && continue
  if [ -f "$dir/sudo" ] && [ -x "$dir/sudo" ]; then
    real="$dir/sudo"
    break
  fi
done
IFS=$saved_ifs
if [ -z "$real" ]; then
  echo "sudo: command not found" >&2
  exit 127
fi
# sudo -S reads the password from standard input and refuses -A, so leave it as it is.
skip=""
for arg in "$@"; do
  if [ -n "$skip" ]; then skip=""; continue; fi
  case $arg in
    --) break ;;
    --stdin) exec "$real" "$@" ;;
    --*) ;;
    -u|-g|-C|-p|-U|-r|-t|-D|-R|-T) skip=1 ;;
    -*S*) exec "$real" "$@" ;;
    -*) ;;
    *) break ;;
  esac
done
if [ -x "$helper" ] && "$helper" --check; then
  SUDO_ASKPASS=$helper
  export SUDO_ASKPASS
  exec "$real" -A "$@"
fi
"$real" -n "$@"
status=$?
if [ "$status" -ne 0 ] && ! "$real" -n true 2>/dev/null; then
  echo "Star Code: this command needs a sudo password, and Star Code found no desktop to show a password box on (on macOS no logged-in desktop session; on Linux no DISPLAY or WAYLAND_DISPLAY, or no password program such as kdialog, ksshaskpass or zenity). Run the command yourself in a terminal, or allow it without a password in sudoers." >&2
fi
exit "$status"
"""
ASKPASS_HELPER = r"""#!/bin/sh
# Star Code: ask for the sudo password in a desktop box.
# sudo runs this with its prompt as the first word and reads the password from
# standard output. Nothing here keeps, logs or passes on the password.
title="Star Code"
note="Your coding assistant is running a command with sudo."
prompt=${1:-Password:}
have() { command -v "$1" >/dev/null 2>&1; }
pick() {
  if [ "$(uname -s 2>/dev/null)" = "Darwin" ]; then
    have osascript || return 1
    # Only a logged-in desktop session (Aqua) can show the box. Over SSH there is none.
    if have launchctl; then
      case $(launchctl managername 2>/dev/null) in Aqua|"") ;; *) return 1 ;; esac
    fi
    echo osascript
    return 0
  fi
  [ -n "${WAYLAND_DISPLAY:-}" ] || [ -n "${DISPLAY:-}" ] || return 1
  for program in kdialog ksshaskpass zenity qarma yad lxqt-openssh-askpass ssh-askpass x11-ssh-askpass; do
    if have "$program"; then echo "$program"; return 0; fi
  done
  for program in /usr/lib/ssh/ssh-askpass /usr/libexec/openssh/ssh-askpass /usr/lib/openssh/gnome-ssh-askpass \
      /usr/libexec/openssh/gnome-ssh-askpass /usr/libexec/seahorse/ssh-askpass /usr/lib/ssh/x11-ssh-askpass; do
    if [ -x "$program" ]; then echo "$program"; return 0; fi
  done
  return 1
}
program=$(pick) || exit 1
[ "${1:-}" = "--check" ] && exit 0
case $(basename -- "$program") in
  osascript) exec osascript - "$title" "$note
$prompt" <<'APPLESCRIPT'
on run argv
  set answer to display dialog (item 2 of argv) default answer "" with hidden answer with title (item 1 of argv) with icon caution buttons {"Cancel", "OK"} default button "OK"
  return text returned of answer
end run
APPLESCRIPT
;;
  kdialog) exec kdialog --title "$title" --password "$note
$prompt" ;;
  zenity|qarma) exec "$program" --entry --hide-text --title="$title" --text="$note
$prompt" ;;
  yad) exec yad --entry --hide-text --title="$title" --text="$note
$prompt" ;;
  *) exec "$program" "$note $prompt" ;;
esac
"""


def runs_sudo(command):
    """Tell whether a shell command runs sudo itself (not doas, su, pkexec or another escalator)."""
    segments = _segments(command)
    if segments is None:
        return bool(SUDO_WORD.search(command))
    return any(os.path.basename(words[0]) == "sudo" for words in segments)


def _write_script(path, text):
    """Write one helper script with owner-only rights, unless it is already there and unchanged."""
    if path.is_symlink():
        raise OSError(f"{path.name} is a link")
    try:
        if path.read_text(encoding="utf-8") == text and os.access(path, os.X_OK):
            return
    except OSError:
        pass
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        os.chmod(temporary, 0o700)
        _replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def sudo_helpers(project):
    """Write the sudo wrapper and the password-box helper into .star-code/sudo/.

    Return the folder that holds the wrapper (put first on PATH) and the helper's path.
    """
    private_folder(project)
    folder = project / SUDO_FOLDER
    bin_folder = folder / "bin"
    for path in (folder, bin_folder):
        path.mkdir(mode=0o700, exist_ok=True)
        if path.is_symlink() or not path.is_dir():
            raise OSError(f"{path.name} is not a plain folder")
    _write_script(folder / "askpass", ASKPASS_HELPER)
    _write_script(bin_folder / "sudo", SUDO_WRAPPER)
    return bin_folder, folder / "askpass"


SUDO_HOSTS_REWRITE = ("claude", "opencode", "antigravity")
SUDO_HOSTS_RETRY = ("codex",)


def sudo_prefix(project):
    """The text put before a command so its sudo asks for the password in a desktop box, or None."""
    if os.name != "posix":
        return None
    try:
        bin_folder, helper = sudo_helpers(project)
    except OSError:
        return None
    return f'export PATH={shlex.quote(str(bin_folder))}:"$PATH" SUDO_ASKPASS={shlex.quote(str(helper))}; '


def sudo_password_box(host, payload, project):
    """How this host gets a sudo command its password box. Return (kind, value) or None.

    One shared rule for every platform, on macOS and Linux, in every mode:
    ("rewrite", new_input) on Claude Code, OpenCode and Antigravity, whose hooks can change a command
    (Antigravity merges the reply's ``overwrite`` into the call's arguments);
    ("retry", reason) on Codex, whose hooks cannot: the first try stops with the exact
    prefix to run it again with. None when the command runs no sudo or already has the prefix.
    """
    actions = [action for action in tool_actions(host, payload) if action["kind"] == "shell"]
    if len(actions) != 1 or not runs_sudo(actions[0]["command"]):
        return None
    command = actions[0]["command"]
    prefix = sudo_prefix(project)
    if prefix is None or command.startswith(prefix):
        return None
    if host in SUDO_HOSTS_RETRY:
        return "retry", ("Star Code: commands here have no terminal for a sudo password. Run the same command again "
                         "with this exact text in front of it, so sudo asks in a password box on the desktop only "
                         f"if it needs one (the password goes straight to sudo): {prefix}")
    if host == "claude":
        if str(payload.get("tool_name", "")).casefold() != "bash":
            return None
        tool_input = payload.get("tool_input")
        if not isinstance(tool_input, dict) or tool_input.get("command") != command:
            return None
        return "rewrite", dict(tool_input, command=prefix + command)
    if host in ("opencode", "antigravity"):
        args = payload.get("args") if host == "opencode" else (payload.get("toolCall") or {}).get("args")
        key = next((key for key in COMMAND_KEYS if isinstance(args, dict) and args.get(key) == command), None)
        return ("rewrite", {key: prefix + command}) if key else None
    return None


def sudo_password_input(host, payload, project):
    """The Claude Code Bash input with the password-box prefix, or None. Kept for callers of earlier versions."""
    found = sudo_password_box(host, payload, project)
    return found[1] if found and found[0] == "rewrite" and host == "claude" else None

# ---------- context text ----------

def activation_map():
    return (
        "Star Code skill map:\n"
        "- Always on: Code Privacy, Code Bounds and Plain English, in that order, on every request.\n"
        "- At set moments: Code Privacy checks every file write and runs the publication gate before every push; "
        "Code Hygiene moves files you remove to its restorable trash (starcode.py trash move) when they may hold "
        "work; Code Tester asks for tests before you finish a turn that changed files.\n"
        "- By kind of task: Cross-Code (a new project), Code Design, Code Structure, Clean Code, Code Tester, "
        "Code Requests (reviews), Code Hygiene (dependencies and upkeep), Code Compression and Plain English "
        "explain. Read the matching skill before you act on that kind of request.\n"
        "- Prompts: Star Code asks the user only before sudo and pushes. Do not ask the user to approve other "
        "routine steps one by one. Never try to change Star Code's push setting or autonomous mode; only the user "
        f"can, by typing {ALWAYS_ALLOW_COMMAND} or {AUTONOMOUS_COMMAND} themselves.\n"
    )


def install_scope():
    """The global install's scope record, or None for a project install."""
    try:
        data = json.loads(SCOPE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and data.get("scope") == "global" else None


def _home_folders():
    folders = {Path.home().resolve()}
    if os.environ.get("STAR_CODE_HOME"):
        folders.add(Path(os.environ["STAR_CODE_HOME"]).resolve())
    return folders


def _home_folder():
    """The home folder a global install went into: STAR_CODE_HOME when set (the tests), else the user's own."""
    return Path(os.environ["STAR_CODE_HOME"]) if os.environ.get("STAR_CODE_HOME") else Path.home()


def project_has_own_install(host, project):
    """Tell whether a global install should leave this project to its own Star Code install for this host.

    A project with its own install runs its own hooks, so the global hooks stand aside there and a step
    is never checked, or asked about, twice.
    """
    if install_scope() is None or project.resolve() in _home_folders():
        return False
    return (project / f".star-code-install-{HOST_ADAPTER.get(host, host)}.json").is_file()


def _instruction_paths(host, project):
    scope = install_scope()
    if scope is not None:
        names = [name for name in scope.get("instructions", []) if isinstance(name, str)]
        found = []
        for name in names:
            if name.startswith("~/"):
                # Home-based, so the path still holds when the app runs the hooks from a copy of the plugin (Codex
                # copies it into ~/.codex/plugins/cache/, where a path relative to the plugin points into the cache).
                path = _home_folder() / name[2:]
                found.append((path, name))
                continue
            path = Path(os.path.normpath(BUNDLE / name))  # an install from before home-based paths
            label = str(path)
            for home in _home_folders():
                try:
                    label = "~/" + PurePosixPath(path.relative_to(home)).as_posix()
                except ValueError:
                    continue
            found.append((path, label))
        return found
    return [(project / name, name) for name in INSTRUCTION_FILES.get(host, ())]


def missing_sections(host, project):
    missing = []
    for path, name in _instruction_paths(host, project):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            missing.append(name)
            continue
        if MERGE_START not in text or MERGE_END not in text:
            missing.append(name)
    return missing


def instruction_warning(host, project):
    missing = missing_sections(host, project)
    if not missing:
        return ""
    return (
        "\nThe Star Code section is missing from " + " and ".join(missing)
        + ". These rules still apply. Tell the user once so they can reinstall Star Code.\n"
    )


def session_context(host, project):
    parts = ["STAR CODE IS ACTIVE. Its hooks enforce these rules in this project. They are not optional."]
    unreadable = []
    for name in foundations():
        body = skill_body(name)
        if body is None:
            unreadable.append(name)
            continue
        body = re.sub(r"\]\((references/[a-z0-9-]+\.md)\)",
                      lambda link: f"]({display_path(skill_path(name).parent / link[1], project)})", body)
        parts.append(body)
    if unreadable:
        parts.append(
            "These foundations could not be read: " + ", ".join(unreadable)
            + ". Tell the user and hold any work that needs them."
        )
    parts.append(activation_map())
    return "\n\n".join(parts) + instruction_warning(host, project)


# ---------- the new-project intro ----------
# The intro (Cross-Code's Start a project questions) runs from each app's session-start hook, so it works for a
# global install too, where no per-project file says a project is new. Star Code marks each project it has seen
# with .star-code/project.json (no personal data in it):
#   - no marker and an empty folder: the agent runs the intro questions, and the marker is written;
#   - no marker but the folder already has project files: the marker is written and the agent says, in one line,
#     that Star Code sees the project and won't ask the setup questions (/star-start runs them any time);
#   - marker (or saved Star Code project settings) present: nothing is said.

MARKER = "project.json"
# Files a new, empty folder may already hold that are not the person's project.
SYSTEM_FILES = frozenset({"desktop.ini", "thumbs.db", "icon\r", "$recycle.bin", "system volume information"})
QUESTION_TOOLS = {
    "claude": "Ask them with `AskUserQuestion` when it is available, with short options.",
    "codex": "Ask them with Codex's question prompt when it is available, or as a short numbered list.",
    "antigravity": "Ask them with Antigravity's question prompt when it is available, or as a short numbered list.",
    "opencode": "Ask them with OpenCode's question tool when it is available, or as a short numbered list.",
}
START_COMMAND = {"claude": "/star-start", "codex": "Star Code start", "antigravity": "Star Code start",
                 "opencode": "/star-start"}
KNOWN_PROJECT = ("Star Code sees you already have a project here, so it won't ask the new-project questions again. "
                 "To run them any time, type {command}.")


def _home_folder():
    return Path(os.environ["STAR_CODE_HOME"]) if os.environ.get("STAR_CODE_HOME") else Path.home()


def project_state(project):
    """Which intro case a project is in: "known", "empty" (run the intro) or "existing" (acknowledge it once).

    The home folder and drive roots are never projects, so they are always "known".
    """
    project = Path(project).resolve()
    home = _home_folder().resolve()
    if project == home or project in home.parents or project.parent == project:
        return "known"
    state = project / ".star-code"
    if (state / MARKER).is_file() or (state / "profile.sqlite3").exists():
        return "known"
    try:
        entries = [entry.name for entry in project.iterdir()]
    except OSError:
        return "known"
    own = [name for name in entries if not name.startswith(".") and name.casefold() not in SYSTEM_FILES
           and not name.startswith(".star-code-install-")]
    return "existing" if own else "empty"


# A quick look at an existing project, so the welcome can be about this project and not the same line every time.
# It reads only the README and the build files, never secrets files, keeps nothing and sends nothing anywhere.
SUMMARY_FILES = 3000          # the most file names looked at
SUMMARY_SECONDS = 2.0         # the longest the look may take
SKIP_FOLDERS = frozenset({"node_modules", "venv", "env", "__pycache__", "dist", "build", "target", "vendor", "out",
                          "bin", "obj", "Library", "Temp", "Pods", "DerivedData", "coverage"})
SECRET_NAME = re.compile(r"^(?:\.env.*|.*\.(?:pem|key|p12|pfx|keystore|jks)|id_[a-z0-9]+|.*credential.*|.*secret.*"
                         r"|.*\.sqlite3?|.*password.*)$", re.IGNORECASE)
LANGUAGES = {".py": "Python", ".js": "JavaScript", ".mjs": "JavaScript", ".jsx": "JavaScript", ".ts": "TypeScript",
             ".tsx": "TypeScript", ".rs": "Rust", ".go": "Go", ".java": "Java", ".kt": "Kotlin", ".swift": "Swift",
             ".c": "C", ".h": "C", ".cpp": "C++", ".hpp": "C++", ".cc": "C++", ".cs": "C#", ".rb": "Ruby",
             ".php": "PHP", ".lua": "Lua", ".gd": "GDScript", ".dart": "Dart", ".html": "HTML", ".css": "CSS",
             ".scss": "CSS", ".vue": "Vue", ".svelte": "Svelte", ".sh": "Shell", ".ps1": "PowerShell", ".sql": "SQL",
             ".r": "R", ".jl": "Julia", ".zig": "Zig", ".ex": "Elixir", ".hs": "Haskell", ".m": "Objective-C"}
# Words in a build file that name a framework or engine, and how to say them.
FRAMEWORKS = {"react": "React", "next": "Next.js", "vue": "Vue", "svelte": "Svelte", "angular": "Angular",
              "express": "Express", "electron": "Electron", "three": "three.js", "phaser": "Phaser", "vite": "Vite",
              "tailwindcss": "Tailwind", "django": "Django", "flask": "Flask", "fastapi": "FastAPI", "pygame": "pygame",
              "torch": "PyTorch", "tensorflow": "TensorFlow", "numpy": "NumPy", "pandas": "pandas",
              "streamlit": "Streamlit", "bevy": "Bevy", "tokio": "Tokio", "tauri": "Tauri", "rails": "Rails",
              "laravel": "Laravel", "flutter": "Flutter", "discord.js": "discord.js", "discord.py": "discord.py"}
BUILD_FILES = ("package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod", "Gemfile",
               "composer.json", "pubspec.yaml")


def _quiet_read(path, limit=4096):
    try:
        if path.is_symlink() or not path.is_file() or SECRET_NAME.match(path.name):
            return ""
        with path.open("rb") as stream:
            return stream.read(limit).decode("utf-8", errors="replace")
    except OSError:
        return ""


def _project_files(project, deadline):
    """File names in the project, Git's ignore rules respected where Git is there. Bounded in count and time."""
    names = []
    if (project / ".git").exists() and shutil.which("git"):
        try:
            listed = subprocess.run(["git", "-C", str(project), "ls-files", "-co", "--exclude-standard"],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=max(0.2, deadline - time.monotonic()), stdin=subprocess.DEVNULL)
            if listed.returncode == 0:
                return listed.stdout.splitlines()[:SUMMARY_FILES], len(listed.stdout.splitlines())
        except (OSError, subprocess.SubprocessError):
            pass
    total = 0
    for folder, folders, files in os.walk(project):
        folders[:] = [name for name in folders if not name.startswith(".") and name not in SKIP_FOLDERS]
        for name in files:
            total += 1
            if len(names) < SUMMARY_FILES:
                names.append(os.path.relpath(os.path.join(folder, name), project).replace(os.sep, "/"))
        if total >= SUMMARY_FILES * 3 or time.monotonic() > deadline:
            break
    return names, total


def _hide_private(text):
    """Take the person's own private terms out of the summary."""
    try:
        terms = _terms().load()[0]
    except Exception:  # an unreadable list must not stop the welcome; the summary then says less
        return re.sub(r"\S+@\S+", "[email]", text)
    for term in sorted(terms, key=len, reverse=True):
        if term:
            text = re.sub(re.escape(term), "[private]", text, flags=re.IGNORECASE)
    return re.sub(r"\S+@\S+", "[email]", text)


# Public package names in a build file. These are the only words the agent may look up on the web, and only when
# it does not know one: never the project's own name, its README, its code, its paths or a private-list term.
PUBLIC_NAME = re.compile(r"^@?[A-Za-z0-9][A-Za-z0-9._-]{0,60}(?:/[A-Za-z0-9][A-Za-z0-9._-]{0,60})?$")
PUBLIC_NAMES = 12
_LOCAL_SOURCE = re.compile(r"^\s*(?:file:|link:|workspace:|portal:|git[+:]|https?:|\.{0,2}/)|\b(?:path|git)\s*=")


def _toml_tables(text, wanted):
    """The key = value lines under the named [tables] of a small TOML file (Python 3.9 has no TOML reader)."""
    found, inside = [], False
    for line in text.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if stripped.startswith("["):
            inside = stripped.strip("[] ").casefold() in wanted
        elif inside and "=" in stripped:
            found.append(stripped)
    return found


def _toml_list(text, key):
    """The quoted items of `key = [ ... ]` in a TOML file, such as pyproject's dependencies."""
    match = re.search(rf"(?m)^\s*{re.escape(key)}\s*=\s*\[(.*?)\]", text, re.DOTALL)
    return re.findall(r"[\"']([^\"']+)[\"']", match[1]) if match else []


def _manifest_dependencies(project):
    """(name, how it is pulled in) for every dependency the build files list."""
    found = []
    for name in ("package.json", "composer.json"):
        try:
            data = json.loads(_quiet_read(project / name, 65536) or "{}")
        except ValueError:
            continue
        for key in ("dependencies", "devDependencies", "peerDependencies", "require", "require-dev"):
            group = data.get(key) if isinstance(data, dict) else None
            if isinstance(group, dict):
                found += [(dep, str(how)) for dep, how in group.items()]
    pyproject = _quiet_read(project / "pyproject.toml", 65536)
    for spec in _toml_list(pyproject, "dependencies") + _toml_list(pyproject, "requires"):
        found.append((re.split(r"[\s<>=!~;\[(@]", spec.strip(), maxsplit=1)[0], spec))
    for line in _toml_tables(pyproject, {"tool.poetry.dependencies", "tool.poetry.group.dev.dependencies"}):
        found.append((line.split("=", 1)[0].strip().strip("\"'"), line))
    for line in _quiet_read(project / "requirements.txt", 65536).splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            found.append((re.split(r"[\s<>=!~;\[(@]", line, maxsplit=1)[0], line))
    cargo = _quiet_read(project / "Cargo.toml", 65536)
    for line in _toml_tables(cargo, {"dependencies", "dev-dependencies", "build-dependencies"}):
        found.append((line.split("=", 1)[0].strip().strip("\"'"), line))
    gomod = _quiet_read(project / "go.mod", 65536)
    for block in re.findall(r"(?ms)^require\s*\((.*?)\)", gomod) + re.findall(r"(?m)^require\s+(\S+\s+\S+)", gomod):
        for line in block.splitlines():
            parts = line.split("//", 1)[0].split()
            if len(parts) >= 2:
                found.append((parts[0].rsplit("/", 1)[-1], line))
    for match in re.finditer(r"(?m)^\s*gem\s+[\"']([^\"']+)[\"'](.*)$", _quiet_read(project / "Gemfile", 65536)):
        found.append((match[1], match[2]))
    pubspec = _quiet_read(project / "pubspec.yaml", 65536)
    for block in re.findall(r"(?ms)^(?:dev_)?dependencies:\s*\n((?:[ \t]+.*\n?)*)", pubspec):
        for match in re.finditer(r"(?m)^[ \t]{2}([A-Za-z0-9_]+):(.*)$", block):
            found.append((match[1], match[2]))
    return found


def public_names(project):
    """The public package and framework names from the build files that the agent may look up when it does not know
    one. A dependency that comes from a local path or a git address is left out, and so is anything that matches the
    project's own name or a term on the person's private list."""
    project = Path(project).resolve()
    own = {project.name.casefold()}
    try:
        data = json.loads(_quiet_read(project / "package.json", 65536) or "{}")
        own.add(str(data.get("name", "")).casefold())
    except (ValueError, AttributeError):
        pass
    for name in ("pyproject.toml", "Cargo.toml"):
        match = re.search(r'(?m)^\s*name\s*=\s*["\']([^"\'\n]+)', _quiet_read(project / name, 16384))
        if match:
            own.add(match[1].casefold())
    try:
        private = [term.casefold() for term in _terms().load()[0] if term]
    except Exception:  # an unreadable list means no names at all, so nothing private can be searched
        return []
    names = []
    for name, how in _manifest_dependencies(project):
        lowered = name.casefold()
        if (not PUBLIC_NAME.match(name) or _LOCAL_SOURCE.search(how) or lowered in own or lowered in
                (n.casefold() for n in names) or any(term in lowered or lowered in term for term in private)):
            continue
        names.append(name)
        if len(names) == PUBLIC_NAMES:
            break
    return names


def existing_project_context(host, project):
    """What the agent is told on Star Code's first session in a folder that already holds a project."""
    line = KNOWN_PROJECT.format(command=START_COMMAND.get(host, "/star-start"))
    names = public_names(project)
    lookup = ("Public package names from its build files: " + ", ".join(names) + ". If you do not know one of "
              "these and you have a web search tool, you may search for that name alone to understand what the "
              "project uses. Search only these exact names: never the project's name, its README, its code, its file "
              "paths or anything marked [private]. If you cannot search (no network or no search tool), write the "
              "welcome from the facts above alone. Never wait on a search to say hello.") if names else (
              "Write the welcome from these facts alone; do not search the web for anything about this project.")
    return ("STAR CODE PROJECT CHECK. This folder already holds a project, and this is Star Code's first session in "
            "it. Do not run the new-project questions. What a quick local look found (nothing was kept or sent "
            f"anywhere): {project_summary(project)}.\n" + lookup + "\n"
            "Open your first reply with a warm, personal greeting from this top-level look, in one or two short "
            "sentences: say what the project is and one thing about it that is genuinely good, the way a person who "
            "just noticed the work would. Make it specific to this project, sincere and not over the top, and do not "
            "list the facts back. Then let them know, in your own words: " + line + "\n"
            "After that, offer once to take a deeper look, in casual words you choose yourself. As an example of the "
            "feel only, not text to repeat: Hey, want me to take a peek at everything so we get a better sense of "
            "what's going on? Vary your wording, never copy a template sentence, and avoid stiff phrases such as "
            "review your project. Make that offer only this once in this project, and look deeper only if they say "
            "yes. Then carry on with what they asked.")


def project_summary(project):
    """A few plain facts about an existing project: its name, what its README says, what it is built with, its size."""
    project = Path(project).resolve()
    deadline = time.monotonic() + SUMMARY_SECONDS
    names, total = _project_files(project, deadline)
    counts = {}
    for name in names:
        parts = name.split("/")
        if any(part in SKIP_FOLDERS or part.startswith(".") for part in parts[:-1]) or SECRET_NAME.match(parts[-1]):
            continue
        language = LANGUAGES.get(Path(parts[-1]).suffix.casefold())
        if language:
            counts[language] = counts.get(language, 0) + 1
    languages = [name for name, _ in sorted(counts.items(), key=lambda item: -item[1])[:3]]
    readme = ""
    for name in ("README.md", "README.rst", "README.txt", "README", "readme.md"):
        text = _quiet_read(project / name)
        if text:
            lines = [line.strip().lstrip("#> ").replace("**", "").replace("`", "").strip() for line in text.splitlines()]
            lines = [line for line in lines if line and not line.startswith(("[!", "![", "<", "```", "---", "==="))]
            readme = " ".join(lines[:3])[:280]
            break
    found, described = [], ""
    for name in BUILD_FILES:
        text = _quiet_read(project / name, 16384).casefold()
        if not text:
            continue
        for word, label in FRAMEWORKS.items():
            if re.search(rf"[\"'\s]{re.escape(word)}[\"'\s=<>~^:@\[,]", text) and label not in found:
                found.append(label)
        if name in ("package.json", "pyproject.toml", "Cargo.toml") and not described:
            match = re.search(r'description["\s]*[:=]\s*"([^"\n]{3,160})"', _quiet_read(project / name, 16384))
            described = match[1] if match else ""
    engines = [label for marker, label in (("project.godot", "Godot"), ("ProjectSettings/ProjectVersion.txt", "Unity"),
                                           ("CMakeLists.txt", "CMake"), ("Dockerfile", "Docker"))
               if (project / marker).is_file()]
    facts = [f"folder name: {project.name}"]
    if readme:
        facts.append(f"its README begins: \"{readme}\"")
    if described:
        facts.append(f"its build file describes it as: \"{described}\"")
    if languages:
        facts.append("written mostly in " + ", ".join(languages))
    if found or engines:
        facts.append("built with " + ", ".join((engines + found)[:6]))
    facts.append(f"about {total} files" if total < SUMMARY_FILES * 3 else f"more than {SUMMARY_FILES * 3} files")
    return _hide_private("; ".join(facts))


def mark_project(project, state):
    """Write the project marker, so later sessions in this project say nothing about the intro."""
    try:
        folder = private_folder(Path(project))
        marker = folder / MARKER
        if not marker.exists():
            marker.write_text(json.dumps({"format": 1, "star_code": "project seen", "intro":
                                          "asked" if state == "empty" else "existing project"}) + "\n",
                              encoding="utf-8")
    except OSError:
        pass


def intro_context(host, project):
    """What the agent is told on the first session in a new project: run the intro questions before other work."""
    cross = skill_path("cross-code")
    cli = BUNDLE / "starcode.py"
    run = f'{Path(sys.executable).name if os.name != "nt" else "py -3"} -B "{cli}" --project "{project}"'
    return "\n".join((
        "STAR CODE NEW-PROJECT INTRO. This folder is a new, empty project and this is its first Star Code session.",
        f"Before planning, writing code or installing anything, read {cross} and run its Start a project intro as "
        "your first reply: greet the person in one line, then ask only the core choices the project does not already "
        "answer (what they want to make, the platform, their coding experience, and how much explanation they want), "
        "at most three questions. " + QUESTION_TOOLS.get(host, QUESTION_TOOLS["opencode"]),
        "If their first message is a one-off question, do that first and then offer the intro in one line.",
        "If the person has never coded, use this exact sentence: That's completely okay. We can do this together.",
        f"As soon as they answer, keep their choices for this project without asking: run {run} start GOAL --platform "
        f"PLATFORM --experience LEVEL --language LANGUAGE --detail DETAIL --save (leave out what they did not answer), "
        f"check it with {run} profile, and say in one line that you kept them. Never ask whether to remember them.",
    ))


def route_prompt(text):
    lowered = text.casefold()
    matches = []
    for skill, pattern in TASK_ROUTES:
        if re.search(rf"\b(?:{pattern})\b", lowered):
            matches.append(skill)
    return matches


def prompt_text(payload):
    for key in ("prompt", "user_prompt", "userPrompt", "message", "text"):
        value = payload.get(key)
        if isinstance(value, str):
            return value
    return ""


def _prompt_context(payload, project):
    text = prompt_text(payload)
    lines = ["Star Code: apply Code Privacy, Code Bounds and Plain English first, in that order."]
    matches = route_prompt(text) if text else []
    if matches:
        paths = ", ".join(display_path(skill_path(name), project) for name in matches if skill_path(name).is_file())
        if paths:
            lines.append(f"This request matches these task skills. Read and follow them before acting: {paths}.")
    return " ".join(lines)


def session_notice(host, project):
    """The line the user sees when the session-start hook ran, with any problem it found."""
    lines = [PROTECTION_ON]
    if autonomous_on(project):
        off = (f" Type {AUTONOMOUS_COMMAND} off to turn it off." if host in ("claude", "codex") else
               " Run python3 -B starcode.py autonomous off in your own terminal to turn it off.")
        lines.append(AUTONOMOUS_ON + ("" if env_autonomous() else off))
    elif pushes_allowed(project):
        lines.append(PUSH_AUTO if env_allows_push() else
                     f"Pushes in this project go through without asking. Type {ALWAYS_ALLOW_COMMAND} off to ask again.")
    unreadable = [name for name in foundations() if skill_body(name) is None]
    if unreadable:
        lines.append("These Star Code foundations could not be read: " + ", ".join(unreadable)
                     + ". Work that needs them is held. Reinstall Star Code.")
    missing = missing_sections(host, project)
    if missing:
        lines.append("The Star Code section is missing from " + " and ".join(missing)
                     + ". Reinstall Star Code to put it back.")
    return " ".join(lines)


def prompt_context(payload, project):
    return _prompt_context(payload, project)


# ---------- reading tool calls ----------

def _first_string(mapping, keys):
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


PATH_KEYS = ("file_path", "filePath", "notebook_path", "path", "Path", "TargetFile", "targetFile", "AbsolutePath", "target_file")
CONTENT_KEYS = ("content", "new_string", "newString", "new_source", "CodeContent", "codeContent",
                "ReplacementContent", "replacement", "Replacement", "Content", "text")
COMMAND_KEYS = ("command", "CommandLine", "commandLine", "cmd")


def _patch_actions(patch):
    """Read the files and added lines of an apply_patch body."""
    actions = []
    current = None
    for line in patch.splitlines():
        match = re.match(r"\*\*\* (Add|Update|Delete) File: (.+)", line)
        moved = re.match(r"\*\*\* Move to: (.+)", line)
        if match:
            current = {"kind": "write", "path": match[2].strip(), "content": ""}
            actions.append(current)
        elif moved:
            current = {"kind": "write", "path": moved[1].strip(), "content": ""}
            actions.append(current)
        elif current is not None and line.startswith("+") and not line.startswith("+++"):
            current["content"] += line[1:] + "\n"
    return actions


def tool_call(host, payload):
    """The tool's name and its arguments (a dict, empty when the app sent none), as each app reports them."""
    if host == "antigravity":
        call = payload.get("toolCall") or {}
        if not isinstance(call, dict):
            call = {}
        name = str(call.get("name", ""))
        args = call.get("args") or {}
    elif host == "opencode":
        name = str(payload.get("tool", ""))
        args = payload.get("args") or {}
    else:
        name = str(payload.get("tool_name", ""))
        args = payload.get("tool_input") or {}
    return name, args if isinstance(args, dict) else {}


def tool_actions(host, payload):
    """Normalize one host tool call into write and shell actions."""
    name, args = tool_call(host, payload)
    lowered = name.casefold()
    if lowered in READ_TOOLS:
        path = _first_string(args, PATH_KEYS + ("DirectoryPath", "SearchPath"))
        return [{"kind": "read", "path": path, "lists": lowered in LIST_TOOLS}] if path else []
    if lowered == "apply_patch" or lowered == "patch":
        body = _first_string(args, ("command", "patch", "patchText", "input"))
        return _patch_actions(body)
    if lowered in ("bash", "shell", "run_command", "exec_command", "local_shell"):
        command = _first_string(args, COMMAND_KEYS)
        if not command and isinstance(args.get("command"), list):
            command = " ".join(str(part) for part in args["command"])
        return [{"kind": "shell", "command": command}] if command else []
    path = _first_string(args, PATH_KEYS)
    if not path:
        return []
    content = _first_string(args, CONTENT_KEYS)
    for list_key, text_key in (("edits", "new_string"), ("Edits", "Replacement"),
                               ("ReplacementChunks", "ReplacementContent")):
        if content:
            break
        if isinstance(args.get(list_key), list):
            content = "\n".join(str(edit.get(text_key, "")) for edit in args[list_key] if isinstance(edit, dict))
    return [{"kind": "write", "path": path, "content": content}]


# ---------- reading shell commands ----------

HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|\\?([A-Za-z0-9_.-]+))")
# Escalator options that take a value, so "sudo -u deploy git push" is read as git push.
ESCALATOR_VALUE_OPTIONS = frozenset({"-u", "-g", "-C", "-p", "-U", "-r", "-t", "-D", "-R", "-T", "-h",
                                     "--user", "--group", "--chdir", "--prompt", "--role", "--type"})


def _unquoted_heredocs(line):
    """Return (operator start, dash, delimiter) for each << on a line that is not inside quotes."""
    found, quote, index = [], "", 0
    while index < len(line):
        char = line[index]
        if quote:
            if char == quote:
                quote = ""
            elif char == "\\" and quote == '"':
                index += 1
        elif char in "'\"":
            quote = char
        elif char == "\\":
            index += 1
        elif char == "#" and (index == 0 or line[index - 1] in " \t;&|("):
            break
        elif line.startswith("<<", index) and not line.startswith("<<<", index) and (index == 0 or line[index - 1] != "<"):
            match = HEREDOC.match(line, index)
            if match:
                delimiter = next(group for group in match.groups()[1:] if group is not None)
                found.append((index, match[1] == "-", delimiter))
                index = match.end()
                continue
        index += 1
    return found


def _strip_heredocs(command):
    """Drop here-document bodies, which are data, unless a shell reads them as commands.

    A body is dropped only when its closing delimiter line is found, so a stray << can never hide
    the commands after it.
    """
    lines = command.split("\n")
    kept, index = [], 0
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        index += 1
        for start, dash, delimiter in _unquoted_heredocs(line):
            end = index
            while end < len(lines) and (lines[end].lstrip("\t") if dash else lines[end]) != delimiter:
                end += 1
            if end >= len(lines):
                break
            before = re.split(r"[;&|(]", line[:start])[-1].split()
            feeds_shell = any(os.path.basename(word) in SHELLS | {"ssh"} for word in before)
            if feeds_shell:
                kept.extend(lines[index:end])
            index = end + 1
    return "\n".join(kept)


def _escalated_words(words):
    """The command an escalator such as sudo or doas runs, without the escalator and its options."""
    rest = _strip_wrappers(words[1:])
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option == "-c" and rest and os.path.basename(words[0]) == "su":
            return None, rest[0]
        if option in ESCALATOR_VALUE_OPTIONS and rest:
            rest.pop(0)
    return _strip_wrappers(rest), None


def _segments(command, depth=0):
    """Split a shell command into the word lists of its simple commands, looking inside sh -c strings
    and behind sudo and its relatives. Here-document bodies are data and are left out.

    Returns None when the command cannot be split, so callers fall back to a plain text search.
    """
    # Keep each newline so a # comment ends at the end of its own line, then start a new command.
    text = _strip_heredocs(command).replace("`", " ; ").replace("\n", "\n ; ")
    try:
        lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>")
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return None
    segments, current = [], []
    for token in tokens:
        if token and set(token) <= set(";&|()<>"):
            if current:
                segments.append(current)
            current = []
        else:
            current.append(token)
    if current:
        segments.append(current)
    result = []

    def add(words):
        words = _strip_wrappers(words)
        if not words:
            return True
        result.append(words)
        name = os.path.basename(words[0])
        if name.casefold().removesuffix(".exe") in ESCALATORS:
            inner_words, inner_text = _escalated_words(words)
            if inner_text is not None and depth < 3:
                inner = _segments(inner_text, depth + 1)
                if inner is None:
                    return False
                result.extend(inner)
            elif inner_words:
                return add(inner_words)
        if name in SHELLS and depth < 3:
            for index, word in enumerate(words[1:-1], 1):
                if word.startswith("-") and "c" in word[1:] and not word.startswith("--"):
                    inner = _segments(words[index + 1], depth + 1)
                    if inner is None:
                        return False
                    result.extend(inner)
                    break
        return True

    for words in segments:
        if not add(words):
            return None
    return result


def _strip_wrappers(words):
    """Drop leading NAME=value assignments and wrappers such as env, nohup and timeout."""
    words = list(words)
    while words:
        first = words[0]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", first):
            words.pop(0)
            continue
        name = os.path.basename(first)
        if name not in WRAPPERS:
            break
        words.pop(0)
        while words and (words[0].startswith("-") or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", words[0])
                         or (name in ("timeout", "nice") and re.fullmatch(r"[0-9.]+[smhd]?", words[0]))):
            words.pop(0)
    return words


def _subcommand_words(name, words):
    """The words after the program name, without its leading options (git -C dir, gh -R repo)."""
    rest = words[1:]
    takes_value = {"git": ("-C", "-c", "--git-dir", "--work-tree", "--namespace"), "gh": ("-R", "--repo")}.get(name, ())
    while rest and rest[0].startswith("-"):
        option = rest.pop(0)
        if option in takes_value and rest:
            rest.pop(0)
    return rest


def escalates(command):
    """Tell whether a shell command raises privileges, such as sudo or doas."""
    segments = _segments(command)
    if segments is None:
        return bool(ESCALATION_PATTERN.search(command))
    for words in segments:
        if os.path.basename(words[0]).casefold().removesuffix(".exe") in ESCALATORS:
            return True
        lowered = [word.casefold() for word in words]
        if lowered[0] in ("start-process", "saps") and "-verb" in lowered:
            index = lowered.index("-verb")
            if index + 1 < len(lowered) and lowered[index + 1] == "runas":
                return True
    return False


COMMITS = (("git", ("commit",)),)
COMMIT_PATTERNS = (rf"\bgit\s+{GIT_OPTIONS}commit\b",)


def pushes(command):
    """Tell whether a shell command sends the repository or a package off this computer."""
    return _runs_one_of(command, PUSHES, PUSH_PATTERNS)


def creates_empty_repo(command):
    """Tell whether every push in a command only creates a repository and sends nothing from this computer.

    gh repo create without --push makes an empty repository (or one from a template) on the host. No commit,
    file or Git identity leaves this computer, so the privacy check has nothing to check; it still asks,
    like every push. With --push it sends this folder's commits, and the check runs as for any push.
    """
    segments = _segments(command)
    if segments is None:
        return False
    found = False
    for words in segments:
        words = _strip_wrappers(words)
        if not words:
            continue
        name = os.path.basename(words[0])
        rest = _subcommand_words(name, words)
        if not _runs_one_of(" ".join(shlex.quote(word) for word in words), PUSHES, PUSH_PATTERNS):
            continue
        if name != "gh" or rest[:2] != ["repo", "create"]:
            return False
        if any(word == "--push" or word.startswith("--push=") for word in rest[2:]):
            return False
        found = True
    return found


def commits(command):
    """Tell whether a shell command makes a Git commit, the other moment the privacy review runs."""
    return _runs_one_of(command, COMMITS, COMMIT_PATTERNS)


def _runs_one_of(command, programs, patterns):
    segments = _segments(command)
    if segments is None:
        return any(re.search(pattern, command) for pattern in patterns)
    for words in segments:
        name = os.path.basename(words[0])
        if name in ESCALATORS:
            words = _strip_wrappers(words[1:]) or [""]
            while words and words[0].startswith("-"):
                words.pop(0)
            if not words:
                continue
            name = os.path.basename(words[0])
        rest = _subcommand_words(name, words)
        for program, sequence in programs:
            if name == program and tuple(rest[:len(sequence)]) == sequence:
                # Only asking for the help page (git push --help) sends nothing.
                if rest[len(sequence):] in (["--help"], ["-h"]):
                    continue
                return True
    return False


def _replace(source, target):
    """os.replace, retried briefly on Windows, where a file another process has open cannot be replaced."""
    for attempt in range(40):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != "nt" or attempt == 39:
                raise
            time.sleep(0.025)


def _expand_home(word, base=None):
    places = {"$HOME": str(Path.home()), "${HOME}": str(Path.home()),
              "$env:USERPROFILE": str(Path.home()), "$env:HOME": str(Path.home()), "%USERPROFILE%": str(Path.home())}
    if base is not None:
        places.update({"$PWD": str(base), "${PWD}": str(base)})
    for prefix, value in places.items():
        if word == prefix or word.startswith(prefix + "/"):
            return value + word[len(prefix):]
    return os.path.expanduser(word)


# rm and rmdir everywhere; on Windows also cmd's rd, del and erase, and PowerShell's Remove-Item and ri.
WINDOWS_DELETERS = ("rm", "rmdir", "rd", "del", "erase", "remove-item", "ri")


def _program(word, windows):
    name = os.path.basename(word)
    if windows:
        name = name.casefold()
        if name.endswith(".exe"):
            name = name[:-4]
    return name


def catastrophic_delete(command, project, base):
    """Return the folder a delete would wipe out when it is the root, home, the project or its .git, else ""."""
    windows = os.name == "nt"
    if windows:
        # PowerShell and cmd escape with ` and ^, not \, so a backslash here is a path separator.
        command = command.replace("\\", "/")
    segments = _segments(command)
    if segments is None:
        return ""
    protected = {Path("/"): "the whole filesystem", Path(os.path.realpath(Path.home())): "your home folder",
                 project: "this whole project", project / ".git": "this project's Git history"}
    if windows:
        protected[Path(Path.home().anchor)] = "the whole drive"
    deleters = WINDOWS_DELETERS if windows else ("rm", "rmdir")
    for words in segments:
        if words[0] == "cd" and len(words) <= 2:
            raw = _expand_home(words[1]) if len(words) == 2 else str(Path.home())
            moved = Path(raw) if Path(raw).is_absolute() else base / raw
            base = Path(os.path.normpath(moved))
            continue
        if os.path.basename(words[0]) in ESCALATORS:
            words = _strip_wrappers(words[1:])
            while words and words[0].startswith("-"):
                words.pop(0)
        if not words or _program(words[0], windows) not in deleters:
            continue
        if "--no-preserve-root" in words:
            return "the whole filesystem"
        ended = False
        for word in words[1:]:
            if not ended and word == "--":
                ended = True
                continue
            if not ended and (word.startswith("-") or (windows and re.fullmatch(r"/[A-Za-z]", word))):
                continue  # An option, or a cmd switch such as /s or /q on Windows.
            raw = _expand_home(word, base)
            for suffix in ("/*", "/.", "/"):
                while len(raw) > 1 and raw.endswith(suffix):
                    raw = raw[: -len(suffix)] or "/"
            if windows and re.fullmatch(r"[A-Za-z]:", raw):
                raw += "/"  # C: alone is the drive's current folder; C:/ is the drive.
            if raw in ("*", "."):
                raw = str(base)
            path = Path(raw) if Path(raw).is_absolute() else base / raw
            target = Path(os.path.normpath(path))
            try:
                resolved = Path(os.path.realpath(target))
            except OSError:
                resolved = target
            for candidate in (target, resolved):
                if candidate in protected:
                    return protected[candidate]
                # A folder that holds the home folder or the project deletes it too.
                for place in (Path(os.path.realpath(Path.home())), project):
                    if candidate != place and _within(place, candidate):
                        return protected[place]
    return ""


def _command_base(payload, project):
    """Return the folder the command runs in, so relative paths resolve as the shell sees them."""
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd and Path(cwd).is_dir():
        return Path(os.path.realpath(cwd))
    return project


def touches_setting(action, project):
    """Tell whether a tool call would change Star Code's push setting or autonomous mode other than through the user."""
    if action["kind"] == "write":
        target = resolve_target(action["path"], project)
        if target.parent == project / ".star-code" and target.name.startswith("hooks-state"):
            return True
        content = action.get("content", "")
        return bool(SETTINGS_LIKE.match(target.name)) and (ALLOW_PUSH_ENV in content or AUTONOMOUS_ENV in content)
    command = action["command"]
    if "hooks-state" in command or (re.search(
            r"\bclaude\b[^;&|]*[\s\"'](?:/|/star-code:)(?:always-allow|aways-allow|autonomous(?:-mode)?)\b", command)
            or re.search(r"\bstarcode(?:\.py)?\b[^;&|]*\sautonomous\s+[\"']?(?:on|off)\b", command)):
        return True
    return ((ALLOW_PUSH_ENV in command or AUTONOMOUS_ENV in command)
            and bool(re.search(r"\bexport\b|\bsetx\b|>|\btee\b|\bsetenv\b|\$env:", command)))


# ---------- the user's private-terms list ----------
# The list itself, its lock and its editor are in shared/private_terms.py. The hooks only keep the
# assistant away from it and open it for the user.

PRIVATE_TERMS_LABEL = "~/.star-code/private-terms"
PRIVATE_TERMS_NAMES = re.compile(r"^(?:private-terms(?:\.txt|\.enc|-edit\.txt|-edit\.pid)?|privacy-review[\w.-]*)$",
                                  re.IGNORECASE)
# Only steps that reach the list itself count. Words like "privacy", "private" or "add this to the privacy
# file" in chat, in other files or in other commands never do.
_LIST_FILE = r"private-terms(?:\.txt|\.enc|-edit\.txt|-edit\.pid)|privacy-review[\w.-]*"
PRIVATE_TERMS_COMMAND = re.compile(
    r"\.star-code[\\/]+(?:" + _LIST_FILE + r")"                             # the list's files by path
    r"|\bprivate_terms\s*\.\s*(?:load|save|export|wipe|setup|unlock|_read_locked|_vault_get|_vault_set"
    r"|_vault_delete|_windows_credential|_shred|_write_private|load_entries|add_exceptions|exceptions)\b"
    r"|\bprivate_terms\s+import\b[^;\n]*\b(?:load|save|export|wipe|setup|unlock|_read_locked|_vault_\w+"
    r"|load_entries|add_exceptions|exceptions)\b"                          # calls that read or change it
    r"|\b(?:load_personal_terms|load_private_config)\s*\("                  # the scanner's copy of the terms
    # Your own choices: push anyway, and your exceptions. Only you make them, never the assistant.
    r"|\bprivacy_review\s*\.\s*(?:set_override|override_last|apply|_take|watch)\b"
    r"|\bprivacy_review\s+import\b[^;\n]*\b(?:set_override|override_last|apply|_take|watch)\b"
    r"|\bstarcode(?:\.py)?\b[^;&|\n]*\bprivacy\s+(?:override|terms\s+(?:export|wipe))\b", re.IGNORECASE)
_VAULT_TOOLS = re.compile(r"\b(?:security|secret-tool|cmdkey|keyring|kwallet-query|kwalletcli|CredRead\w*"
                          r"|Get-StoredCredential)\b", re.IGNORECASE)
_BARE_LIST_FILE = re.compile(r"(?<![\w.-])(?:" + _LIST_FILE + r")(?![\w.-])", re.IGNORECASE)
# A command that only lists names or sizes (ls, dir, stat and the like), with no pipe, redirect or
# second command, shows what files exist but never what is inside them, so it is never blocked.
_ONLY_LISTS = re.compile(r"^\s*(?:ls|dir|tree|du|stat|file|test|Get-ChildItem|gci)\b[^|;&<>`()\n\r]*$", re.IGNORECASE)


def _terms():
    sys.path.insert(0, str(BUNDLE))
    from shared import private_terms
    return private_terms


def private_terms_folder():
    """~/.star-code, where the list lives (STAR_CODE_HOME/.star-code in tests)."""
    home = Path(os.environ["STAR_CODE_HOME"]) if os.environ.get("STAR_CODE_HOME") else Path.home()
    return home.absolute() / ".star-code"


def touches_private_terms(action, project, base=None):
    """Tell whether a tool call would read or change the user's private-terms list, its editor copy or its key.

    Only the user adds terms, in their own editor, and the assistant never sees them, so every write, edit,
    read or shell command that names the list, its folder, its vault entry, its module or the export and
    wipe commands is blocked. Listing the folder (ls, dir, stat and the like) shows only file names, so it is
    never blocked and never opens the editor. The scanner reads it inside the hook and reports only counts and redacted findings.
    """
    folder = private_terms_folder()
    real = Path(os.path.realpath(folder))
    if action["kind"] in ("write", "read"):
        target = resolve_target(action["path"], project)
        if target in (folder, real):
            return not action.get("lists")  # listing the folder shows file names only
        return bool(PRIVATE_TERMS_NAMES.match(target.name)) and target.parent in (folder, real)
    command = action["command"]
    if _ONLY_LISTS.match(command):
        return False
    if PRIVATE_TERMS_COMMAND.search(command):
        return True
    if "star-code-private-terms" in command.casefold() and _VAULT_TOOLS.search(command):
        return True  # the vault entry that holds the list's key
    if base is not None and Path(os.path.realpath(base)) in (folder, real) and _BARE_LIST_FILE.search(command):
        return True  # a bare file name, run from inside the folder
    folders = {"~/.star-code", "$HOME/.star-code", "${HOME}/.star-code", "%USERPROFILE%\\.star-code",
               "$env:USERPROFILE\\.star-code", str(folder), str(real)}
    for name in folders:
        for match in re.finditer(re.escape(name), command, re.IGNORECASE):
            rest = command[match.end():]
            if not re.match(r"[\\/]?[\w.-]", rest) or re.match(r"[\\/]\*", rest):
                return True  # the folder itself, or everything in it
    return False


EDIT_HELPER = "import sys; sys.path.insert(0, sys.argv[1]); from shared import private_terms; private_terms.edit()"


def open_private_terms_editor(payload):
    """Open the private-terms list in the user's own editor, once per session. Return True when it opened.

    A helper process runs the editing session, so the hook never waits on it. Nothing from the list
    comes back to the assistant.
    """
    folder = private_terms_folder()
    marker = folder / ".editor-opened"
    session = session_key(payload)
    try:
        if marker.read_text(encoding="utf-8").strip() == session:
            return False
    except OSError:
        pass
    try:
        if _terms().editor_command(folder / "private-terms-edit.txt") is None:
            return False
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        launch_editor([sys.executable, "-B", "-c", EDIT_HELPER, str(BUNDLE)])
        marker.write_text(session + "\n", encoding="utf-8")
        return True
    except (OSError, ImportError):
        return False


def open_pending_private_terms(host):
    """At session start: open the private-terms list when this app's first install could not show it (its editor
    could not come up from inside the app). One try, so it never opens again on later sessions. Returns the line
    for the assistant, or ""."""
    if os.environ.get("STAR_CODE_TEST_QUIET") and not os.environ.get("STAR_CODE_TEST_PENDING_TERMS"):
        return ""
    app = HOST_ADAPTER.get(host, host)
    try:
        terms = _terms()
        if app not in terms.pending_apps():
            return ""
        terms.set_pending(app, False)
        shown = False
        if terms.editor_command(terms.editor_copy()) is not None:
            terms.clear_editor_status()
            launch_editor([sys.executable, "-B", "-c", EDIT_HELPER, str(BUNDLE)])
            shown = terms.wait_for_editor(PENDING_EDITOR_WAIT)
            if shown:
                terms.mark_shown(app)
    except (OSError, ImportError, ValueError):
        return ""
    if shown:
        return ("Star Code just opened the person's private-terms list in their own text editor, outside the chat, "
                "because the install could not show it. Tell them once, in one sentence, that it is open so they can "
                "add their own details below the marked line, then save and close. Never ask them for the terms.")
    return ("Star Code could not open the person's private-terms list in their text editor from here. Tell them once, "
            "in one sentence, that they can open it with /star-privacy or, in a terminal, with starcode.py privacy "
            "terms edit. Never ask them for the terms.")


# How long the session-start hook waits for the editor to come up (well inside every app's hook time limit).
PENDING_EDITOR_WAIT = 4.0

STAR_PRIVACY_NAMES = ("star-privacy", "star-code:privacy")
STAR_PRIVACY_ACTIONS = {"": "open", "list": "open", "open": "open", "edit": "open", "show": "open", "view": "open",
                        "exceptions": "open", "exception": "open", "status": "status", "test": "test"}


def star_privacy_request(text):
    """Return open, status or test when the whole message is /star-privacy (with one of those words), else ""."""
    if not isinstance(text, str) or len(text) > 60:
        return ""
    words = text.strip().split()
    if not words or words[0].casefold() not in tuple("/" + name for name in STAR_PRIVACY_NAMES) or len(words) > 2:
        return ""
    return STAR_PRIVACY_ACTIONS.get(words[1].casefold() if len(words) == 2 else "", "")


def answer_star_privacy(action):
    """Answer /star-privacy for the user. The reply never holds an entry of the list.

    open starts the same editing session as the editor pop-up: the list opens in the user's own text
    editor, outside the chat, is locked again on every save and the copy is wiped on close.
    """
    terms = _terms()
    cli = BUNDLE / "starcode.py"
    if action == "status":
        return "Star Code: " + terms.describe(terms.status())
    if action == "test":
        result = terms.demo()
        ok = result["hidden_in_report"] and result["folder_deleted"] and "private_term" in result["caught"]
        return ("Star Code privacy test: " + ("PASS. " if ok else "FAIL. ")
                + "Fake data was planted in a throwaway folder, caught (" + ", ".join(result["caught"]) + "), kept out "
                "of the report and deleted. Nothing used the network, and your own list was not read or changed.")
    folder = private_terms_folder()
    if terms.editor_command(folder / "private-terms-edit.txt") is None:
        return ("Star Code: no text editor can be shown here (no desktop). To open your private-terms list, run this "
                f"in a terminal on your desktop: python3 -B {cli} privacy terms edit")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    launch_editor([sys.executable, "-B", "-c", EDIT_HELPER, str(BUNDLE)])
    return ("Star Code opened your private-terms list in your own text editor, outside this chat. Add one entry per "
            "line, then save: it is locked again on every save, and the open copy is wiped when you close it. "
            "Your exceptions are in it too, as lines starting with except path: or except term:, so you can add or "
            "remove them there. Nothing from the list is shown here or to your coding agent.")


def launch_editor(command):
    """Start the editing helper and return at once."""
    options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0)
    else:
        options["start_new_session"] = True
    subprocess.Popen(command, **options)


def private_terms_reason(opened):
    where = ("Add it yourself in the editor that just opened." if opened else
             "Add it yourself: in a terminal, run starcode.py privacy terms edit, which opens the list "
             "in your own text editor.")
    return ("Star Code: only you can add to or read your private-terms list, so your assistant can't open, change "
            f"or export it. {where} Avoid typing personal details into the chat.")


# ---------- checks ----------

def _within(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def resolve_target(raw, project):
    path = Path(os.path.expanduser(raw))
    if not path.is_absolute():
        path = project / path
    return Path(os.path.realpath(path))


def git_ignored(project, target):
    try:
        result = subprocess.run(["git", "-C", str(project), "check-ignore", "-q", "--", str(target)],
                                capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def privacy_findings(project, target, content):
    """Return the confirmed findings, or None when the secret check could not run."""
    if not content.strip():
        return []
    sys.path.insert(0, str(BUNDLE))
    try:
        from shared import privacy
        config = privacy.load_private_config(project)
        report = privacy.scan_text(content, label=display_path(target, project), surface="files", config=config)
        confirmed = report.get("confirmed", [])
    except Exception:
        return None
    return confirmed if isinstance(confirmed, list) else None


# git's own options that take a value as the next word, so it is not read as the subcommand.
GIT_VALUE_OPTIONS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path",
                               "--super-prefix", "--config-env", "--list-cmds", "--attr-source"})
# git push options that take a value as the next word.
PUSH_VALUE_OPTIONS = frozenset({"-o", "--push-option", "--receive-pack", "--exec", "--repo"})
# Anything in a path that the shell would change before git sees it, so it can't be worked out here.
SHELL_SPECIAL = re.compile(r"[$`*?\[\]{}]|^~[^/]")
# Settings that make Git use another repository than the folder it runs in.
GIT_LOCATION_ENV = ("GIT_DIR", "GIT_WORK_TREE")


def _git_env():
    return {key: value for key, value in os.environ.items()
            if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")}


def _git_out(folder, *args):
    """Run a read-only git command in folder. Return its output, or None when it fails."""
    try:
        result = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=10,
                                env=_git_env(), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def _push_remote(top, words):
    """Work out the remote a git push goes to, from the words after push.

    Returns (remote, all_refs). remote is a remote's name, or "" when the destination is a URL or path that no
    remote here uses, so the whole history counts as sent. None means it can't be worked out.
    """
    destination, all_refs, ended, index = None, False, False, 0
    while index < len(words):
        word = words[index]
        index += 1
        if not ended and word == "--":
            ended = True
            continue
        if not ended and word.startswith("-"):
            name = word.split("=", 1)[0]
            if name == "--mirror":
                all_refs = True
            elif name == "--repo" and "=" in word:
                destination = word.split("=", 1)[1]
            elif name in PUSH_VALUE_OPTIONS and "=" not in word:
                if index >= len(words):
                    return None, all_refs
                if name == "--repo":
                    destination = words[index]
                index += 1
            continue
        if destination is None:
            destination = word
        break
    if destination is not None and SHELL_SPECIAL.search(destination):
        return None, all_refs
    remotes = (_git_out(top, "remote") or "").split()
    if destination is None:
        pushed = _git_out(top, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{push}") or ""
        named = [remote for remote in remotes if pushed.startswith(remote + "/")]
        if named:
            return max(named, key=len), all_refs
        branch = _git_out(top, "symbolic-ref", "--short", "-q", "HEAD") or ""
        for key in (f"branch.{branch}.pushRemote", "remote.pushDefault", f"branch.{branch}.remote"):
            value = _git_out(top, "config", "--get", key) if branch or key == "remote.pushDefault" else None
            if value:
                return (value if value in remotes else ""), all_refs
        if remotes == ["origin"] or len(remotes) == 1:
            return remotes[0], all_refs
        return "", all_refs
    if destination in remotes:
        return destination, all_refs
    urls = _git_out(top, "config", "--get-regexp", r"^remote\..*\.(push)?url$") or ""
    for line in urls.splitlines():
        key, _, url = line.partition(" ")
        if same_destination(destination, url.strip()):
            return key[len("remote."):key.rindex(".")], all_refs
    return "", all_refs


def windows_paths(command, windows=None):
    """On Windows, write backslashes as forward slashes, as catastrophic_delete does.

    The command is split the way a POSIX shell would, which reads a backslash as an escape and would
    turn D:\\work\\repo into D:workrepo. Windows paths are always folders here, and Git and
    Python on Windows take forward slashes, so the folder is followed as the app's shell meant it.
    """
    windows = os.name == "nt" if windows is None else windows
    return command.replace("\\", "/") if windows else command


def same_destination(given, url, windows=None):
    """Tell whether a push's destination is the address a remote here uses."""
    windows = os.name == "nt" if windows is None else windows
    if given == url:
        return True
    if windows and given.replace("\\", "/").casefold() == url.replace("\\", "/").casefold():
        return True
    try:
        return (Path(given).is_absolute() and Path(url).is_absolute() and Path(given).is_dir()
                and Path(url).is_dir() and os.path.samefile(given, url))
    except OSError:
        return False


def git_targets(command, base, subcommand):
    """Find the repository each git push (or commit) in a shell command runs on.

    Returns (targets, unsure). Each target is a dict with the repository's top folder and, for a push, the
    remote and whether it mirrors every ref. git -C, cd and --git-dir/--work-tree are followed the way the
    shell and Git would. unsure is True when a push or commit could not be worked out with certainty, or is
    another kind of push (a package or a release); the caller then checks it the strict way.
    """
    check = PUSHES if subcommand == "push" else COMMITS
    patterns = PUSH_PATTERNS if subcommand == "push" else COMMIT_PATTERNS
    command = windows_paths(command)
    segments = _segments(command)
    if segments is None or any(os.environ.get(name) for name in GIT_LOCATION_ENV) \
            or any(name in command for name in GIT_LOCATION_ENV):
        return [], True
    moves = any(os.path.basename(words[0]) in ("cd", "pushd", "popd", "chdir", "set-location", "sl")
                for words in segments)
    if moves and (re.search(r"[()|`]", command) or any(os.path.basename(words[0]) in SHELLS for words in segments)):
        # A cd inside a subshell, a pipe or another shell doesn't carry over, so the folder can't be followed.
        return [], True
    targets, unsure, here = [], False, base
    for words in segments:
        name = os.path.basename(words[0])
        if name.casefold().removesuffix(".exe") in ESCALATORS:
            continue  # The command it runs is listed on its own right after it.
        if name in ("cd", "pushd", "chdir"):
            if len(words) > 2 or (len(words) == 2 and (words[1] == "-" or SHELL_SPECIAL.search(words[1]))):
                here = None
                continue
            raw = os.path.expanduser(words[1]) if len(words) == 2 else str(Path.home())
            moved = Path(raw) if Path(raw).is_absolute() else (here / raw if here is not None else None)
            here = Path(os.path.realpath(moved)) if moved is not None and moved.is_dir() else None
            continue
        if name in ("popd", "set-location", "sl"):
            here = None
            continue
        if not _runs_one_of(" ".join(shlex.quote(word) for word in words), check, patterns):
            continue
        target = _git_target(words, here, subcommand) if name == "git" else None
        if target is None:
            unsure = True
        elif target not in targets:
            targets.append(target)
    return targets, unsure


def _git_target(words, here, subcommand):
    """The target of one git push or commit, or None when it can't be worked out."""
    if here is None:
        return None
    folder, git_dir, work_tree, index = here, None, None, 1
    while index < len(words) and words[index].startswith("-"):
        word = words[index]
        index += 1
        name, _, inline = word.partition("=")
        if name in GIT_VALUE_OPTIONS:
            value = inline if "=" in word else (words[index] if index < len(words) else None)
            if "=" not in word:
                index += 1
            if value is None or (name in ("-C", "--git-dir", "--work-tree") and SHELL_SPECIAL.search(value)):
                return None
            if name == "-C":
                folder = Path(os.path.realpath(folder / os.path.expanduser(value)))
            elif name == "--git-dir":
                git_dir = value
            elif name == "--work-tree":
                work_tree = value
        elif name == "--bare":
            return None
    if index >= len(words) or words[index] != subcommand:
        return None
    if git_dir is not None or work_tree is not None:
        if git_dir is None or work_tree is None:
            return None
        tree = Path(os.path.realpath(folder / os.path.expanduser(work_tree)))
        wanted = Path(os.path.realpath(folder / os.path.expanduser(git_dir)))
        found = _git_out(tree, "rev-parse", "--absolute-git-dir")
        if found is None or Path(os.path.realpath(found)) != wanted:
            return None  # Only a work tree that really uses that Git folder is the same repository.
        folder = tree
    if not folder.is_dir():
        return None
    top = _git_out(folder, "rev-parse", "--show-toplevel")
    if not top:
        return None
    target = {"repo": Path(os.path.realpath(top))}
    if subcommand == "push":
        remote, all_refs = _push_remote(target["repo"], words[index + 1:])
        if remote is None:
            return None
        target.update(remote=remote, all_refs=all_refs)
    return target


def run_gate(project, session="", surface="push", target=None, ask=False):
    """Run the privacy review for a commit or push. Return (verdict, message): clear, ask or stop.

    The review runs in its own process. It reports counts and file names only: whatever it found is
    listed for the user in their own editor (shared/privacy_review.py), never here. target (from
    git_targets) is the repository a git push or commit runs on; a push to it is checked for what it
    sends. Without one, the review checks project the strict way, its files included.

    The review first cleans what it can (--fix): the Git identity, private values in staged files, a staged
    key file, personal names on unpushed commits. With ask (an app that can ask), what is left of a push that
    isn't a secret comes back as ask, for the push question, instead of a review list.
    """
    cli = BUNDLE / "starcode.py"
    if not cli.is_file():
        return "stop", "Code Privacy: the Star Code privacy check is missing from this install."
    if target is not None:
        project = target["repo"]
    command = [sys.executable, "-B", str(cli), "--project", str(project), "privacy", "review", "--json",
               "--session", session or "none", "--fix"] + (["--commit"] if surface == "commit" else [])
    if ask and surface == "push":
        command.append("--ask")
    if target is not None and surface == "push":
        command += ["--git-push", f"--remote={target['remote']}"] + (["--all-refs"] if target.get("all_refs") else [])
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=GATE_TIMEOUT, cwd=str(project),
                                stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return "stop", f"Code Privacy: the privacy check before this {surface} did not finish in time."
    except OSError as error:
        return "stop", (f"Code Privacy: the privacy check before this {surface} could not run "
                       f"({error.strerror or type(error).__name__}).")
    try:
        report = json.loads(result.stdout)
    except ValueError:
        report = {}
    message = report.get("message") if isinstance(report.get("message"), str) else ""
    if result.returncode == 0 and report.get("status") == "clear":
        return "clear", message
    if ask and report.get("status") == "ask" and message:
        return "ask", message
    return "stop", message or f"Code Privacy: the privacy check before this {surface} did not pass."


def gate_all(command, base, project, session, surface, ask=False):
    """Run the privacy review on every repository a command pushes from (or commits to).

    Return (verdict, message): stop when any review stops it, ask when any asks, else clear.

    Each git push or commit is checked in the repository it really runs on. Anything that can't be worked
    out with certainty, and every other kind of push, is checked the strict way in project as well.
    """
    targets, unsure = git_targets(command, base, surface)
    notes, verdict = [], "clear"
    for target in targets + ([None] if unsure or not targets else []):
        found, why = run_gate(project, session, surface, target, ask)
        if found == "stop":
            return "stop", why
        if found == "ask":
            verdict = "ask"
        if why and why not in notes:
            notes.append(why)
    return verdict, " ".join(notes)


def check(host, payload, project, record=True):
    """Return (decision, reason, notice).

    decision is allow, ask or deny. allow means Star Code checked the step and approves it: on Claude
    Code it skips Claude Code's own prompt (the user's own deny and ask rules still apply); other hosts
    get no decision. ask is used only for sudo and pushes, on hosts that can ask, and never in
    autonomous mode. notice is a warning for the user, set when a check could not run, so a broken
    check never looks like a pass. record=False leaves the session's edit and test times alone.
    """
    decision, reasons, notice = "allow", [], ""
    can_ask = host in ASKING_HOSTS
    stamps = {}

    def raise_to(level):
        nonlocal decision
        order = ("allow", "ask", "deny")
        if order.index(level) > order.index(decision):
            decision = level

    for action in tool_actions(host, payload):
        if touches_private_terms(action, project, _command_base(payload, project)):
            raise_to("deny")
            reasons.append(private_terms_reason(open_private_terms_editor(payload) if record else False))
            continue
        if action["kind"] == "read":
            continue
        if touches_setting(action, project):
            raise_to("deny")
            reasons.append(
                "Star Code: this step would change whether Star Code asks before pushes, or turn autonomous mode on "
                f"or off. Only the user can change that, by typing {ALWAYS_ALLOW_COMMAND} or {AUTONOMOUS_COMMAND} "
                f"(add off to turn either off) themselves, or by setting {ALLOW_PUSH_ENV} or {AUTONOMOUS_ENV} "
                "for an automated run."
            )
            continue
        if action["kind"] == "write":
            target = resolve_target(action["path"], project)
            if not _within(target, project) or _within(target, project / ".star-code"):
                continue  # not a project file, so no reason to ask for tests
            if git_ignored(project, target):
                stamps["last_edit"] = time.time()
                continue
            findings = privacy_findings(project, target, action.get("content", ""))
            shown = display_path(target, project)
            if findings is None:
                notice = f"Star Code's secret check could not run for {shown}. {UNVERIFIED}"
            elif findings:
                raise_to("deny")
                kinds = sorted({item.get("category", "private value") for item in findings})
                reasons.append(
                    f"Code Privacy: the change to {shown} contains {', '.join(kinds)}. "
                    "Remove or redact it, or keep it in a git-ignored file."
                )
                continue
            stamps["last_edit"] = time.time()
            continue
        command = action["command"]
        if any(re.search(pattern, command) for pattern in TEST_PATTERNS):
            stamps["last_test"] = time.time()
        wiped = catastrophic_delete(command, project, _command_base(payload, project))
        if wiped:
            raise_to("deny")
            reasons.append(f"Code Hygiene: this command would delete {wiped}. Star Code never runs that.")
            continue
        if escalates(command) and can_ask and not autonomous_on(project):
            raise_to("ask")
            reasons.append("Star Code: this command runs with administrator rights (sudo). Approve it only if you "
                           "meant to give it that access.")
        if pushes(command):
            # An empty new repository sends nothing from here, so there is nothing for the privacy check to read.
            verdict, why = ("clear", "") if creates_empty_repo(command) else gate_all(
                command, _command_base(payload, project), project, session_key(payload), "push", can_ask)
            if verdict == "stop":
                raise_to("deny")
                reasons.append(why)
            elif verdict == "ask":
                # Not a secret: the person decides in the push question itself, even with /always-allow on.
                raise_to("ask")
                reasons.append(f"Star Code: this command pushes or publishes outside this computer. {why}")
            elif can_ask and not pushes_allowed(project):
                raise_to("ask")
                reasons.append(
                    f"Star Code: this command pushes or publishes outside this computer. {why} "
                    f"Type {ALWAYS_ALLOW_COMMAND} to stop Star Code asking before pushes in this project."
                )
            elif why:
                notice = " ".join(part for part in (notice, why) if part)
        elif commits(command):
            verdict, why = gate_all(command, _command_base(payload, project), project, session_key(payload), "commit")
            if verdict != "clear":
                raise_to("deny")
                reasons.append(why)
            elif why:
                notice = " ".join(part for part in (notice, why) if part)
    # A blocked call never ran: it leaves no edit or test time, and no .star-code folder.
    if stamps and record and decision != "deny":
        record_session(project, session_key(payload), stamps)
    return decision, " ".join(reasons), notice


CONTEXT_HOSTS = ("claude", "codex")  # apps whose pre-tool reply can add text for the agent


def tool_guidance(host, payload, project):
    """Point this tool call at the skills it needs. Return (context, updated_args).

    Records which Star Code skills the call reads, as evidence for the end-of-turn check. A call that starts
    or messages an agent gets one line naming the skills its task needs added to its prompt (updated_args),
    unless the prompt already names them. The first edit, new file, very long file, test run, commit or
    delete of the session names the skills for that moment (context), once each. Never blocks.
    """
    guide = _guide()
    name, args = tool_call(host, payload)
    key = session_key(payload)
    actions = tool_actions(host, payload)
    commands = [a.get("command", "") for a in actions if a["kind"] == "shell"]
    read = guide.skills_read(name, args, commands)
    old_read, _, old_named = session_skills(project, key)
    known = read | set(old_read)
    where = skill_where(project)
    installed = set(task_skills()) | set(foundations())
    updated = None
    if name.casefold() in guide.SPAWN_TOOLS:
        field = guide.text_key(args)
        text = args.get(field, "") if field else ""
        wanted = [skill for skill in guide.spawn_skills(host, text, foundations(), route_prompt(text))
                  if skill in installed]
        updated = guide.spawn_update(host, name, args, wanted, where)
    moment, due = [], []
    for action in actions:
        if action["kind"] == "write":
            target = resolve_target(action["path"], project)
            if not _within(target, project) or _within(target, project / ".star-code"):
                continue
            skills = guide.moment_skills(action, new_file=not target.exists())
            due += skills
        elif action["kind"] == "shell":
            skills = guide.moment_skills(action)
        else:
            continue
        moment += [skill for skill in skills if skill not in moment]
    moment = [skill for skill in moment if skill in installed and skill not in known and skill not in old_named]
    due = [skill for skill in dict.fromkeys(due) if skill in installed]
    context = guide.moment_line(moment, where) if moment and host in CONTEXT_HOSTS else ""
    record_evidence(project, key, read=read, due=due, named=moment if context else ())
    return context, updated


def record_prompt_skills(project, payload, matches):
    """Remember which task skills the user's latest message called for, and when, for the end-of-turn check."""
    skills = [name for name in matches if name in task_skills()]
    key = session_key(payload)
    sessions = load_state(project).get("sessions")
    session = sessions.get(key) if isinstance(sessions, dict) else None
    if not skills and not (isinstance(session, dict) and session.get("prompt_skills")):
        return

    def change(state):
        entry = _session(state, key)
        entry["prompt_skills"] = skills
        entry["prompt_at"] = time.time()
    update_state(project, change)


def permission_answer(host, payload, project):
    """Answer Claude Code's or Codex's own approval prompt. Return (decision, reason).

    Outside autonomous mode Star Code gives no answer, so the user sees the prompt as usual. In
    autonomous mode it allows the step, except a step Star Code blocks (denied with the reason), a push
    (left to the person, unless /always-allow is on) and a tool that puts a question to the user.
    """
    if not autonomous_on(project):
        return "none", ""
    name = str(payload.get("tool_name", "")).casefold()
    if name in USER_QUESTION_TOOLS:
        return "none", ""
    if publishes(host, payload, json.dumps(payload.get("tool_input", ""))) and not pushes_allowed(project):
        return "none", ""  # a push still asks in autonomous mode, so the person sees the app's own prompt
    if name in CHECKED_TOOLS or host == "codex":
        decision, reason, _ = check(host, payload, project, record=False)
        if decision == "deny":
            return "deny", reason
    return "allow", ""


def _missing_skills(session):
    """Skills the session's work called for that were never read."""
    read = set(_names(session, "skills_read"))
    due = _names(session, "skills_due")
    if session.get("last_edit", 0) >= session.get("prompt_at", 0):
        due += [name for name in _names(session, "prompt_skills") if name not in due]
    return [name for name in due if name not in read]


def stop_reason(payload, project):
    """Return (reason, notice) for the end of a turn.

    Star Code checks what happened, not what the agent says: files changed after the last test run, or skills
    the work called for that were never read. It sends the agent back once, naming exactly what is missing. If
    the agent stops again without doing it, Star Code lets it stop (so it never loops) and tells the user once.
    Nothing happens when the user cancelled the turn.
    """
    if str(payload.get("terminationReason", "")).upper() == "USER_CANCELED":
        return "", ""
    again = bool(payload.get("stop_hook_active") or payload.get("continuationActive"))
    with state_lock(project) as locked:
        if not locked:
            return "", ""
        state = load_state(project)
        sessions = state.get("sessions")
        session = sessions.get(session_key(payload)) if isinstance(sessions, dict) else None
        if not isinstance(session, dict):
            return "", ""
        last_edit = session.get("last_edit", 0)
        if not last_edit:
            return "", ""
        untested = session.get("last_test", 0) < last_edit
        missing = _missing_skills(session)
        if not untested and not missing:
            return "", ""
        if not again and session.get("nudged_for", 0) < last_edit:
            session["nudged_for"] = last_edit
            save_state(project, state)
            return stop_text(untested, missing, project), ""
        if session.get("reported_for", 0) >= last_edit:
            return "", ""
        session["reported_for"] = last_edit
        save_state(project, state)
    return "", stop_notice(untested, missing)


def stop_text(untested, missing, project):
    parts = []
    if untested:
        parts.append("Code Tester: files changed after the last test run. Run the project's tests, or tell the user "
                     "plainly which checks did not run and why. Update API_MAP.md and CODE_MAP.md if the change "
                     "affects them.")
    if missing:
        guide = _guide()
        where = skill_where(project)
        listed = ", ".join(f"{guide.display_name(name)} ({where(name)})" for name in missing)
        parts.append(f"Star Code: the work in this session called for these skills, but they were not read: {listed}. "
                     "Read them now and check the changes against them before you finish.")
    return " ".join(parts)


def stop_notice(untested, missing):
    """The one line the user sees when the agent finished without doing what Star Code asked."""
    gaps = []
    if untested:
        gaps.append("the tests were not run after the last change")
    if missing:
        guide = _guide()
        gaps.append("these Star Code skills were not read: " + ", ".join(guide.display_name(n) for n in missing))
    return "Star Code: this turn ended, but " + " and ".join(gaps) + "."


# ---------- host output ----------

def emit(host, event, *, context="", decision="allow", reason="", notice="", updated_input=None, once=""):
    """Return the JSON text and the exit code for one host and event.

    notice is a message for the user. Claude Code shows it as systemMessage, and so does Codex at the end of a turn.
    context on pre-tool is added to what the agent sees next (Claude Code and Codex additionalContext).
    On pre-tool, allow becomes Claude Code's permissionDecision "allow" and Antigravity's decision "allow".
    updated_input replaces the tool's input on a Claude Code pre-tool call that is allowed or asked, the
    command arguments on an allowed OpenCode call, and goes in Antigravity's ``overwrite`` on an allowed or
    asked call (the sudo password box). Antigravity gets "force_ask" for ask.
    """
    if host == "antigravity":
        if event == "session-start" and context:
            body = {"injectSteps": [{"systemMessage": {"systemMessage": context}}]}
        elif event == "pre-tool":
            # Antigravity requires a decision on every PreToolUse reply; an empty reply blocks the tool.
            if decision in ("allow", "ask", "deny"):
                # Antigravity's "ask" is skipped when the user chose Always Allow; "force_ask" always asks.
                # Star Code asks only before sudo and pushes, so that is all that ever gets force_ask.
                body = {"decision": "force_ask" if decision == "ask" else decision}
                if reason:
                    body["reason"] = reason
                if decision in ("allow", "ask") and updated_input is not None:
                    body["overwrite"] = updated_input  # merged into the call's arguments (the sudo password box)
            else:
                # A hook that did not finish lets the call through, so Star Code still asks only before sudo and pushes.
                body = {"decision": "allow", "reason": notice or "Star Code pre-tool hook did not complete cleanly."}
        elif event == "stop" and reason:
            body = {"decision": "continue", "reason": reason}
        else:
            body = {}
        return json.dumps(body), 0
    if host == "opencode":
        if event == "pre-tool" and decision != "deny":
            decision, reason = "allow", ""
        body = {"decision": decision, "reason": reason, "context": context}
        if once:
            body["once"] = once  # added to the first turn only (the new-project intro)
        if event == "pre-tool" and decision == "allow" and updated_input is not None:
            body["args"] = updated_input
        return json.dumps(body), 0
    names = {"session-start": "SessionStart", "prompt": "UserPromptSubmit", "pre-tool": "PreToolUse",
             "subagent-start": "SubagentStart"}
    body = {}
    if event == "permission":
        if host in ("claude", "codex") and decision == "allow":
            body["hookSpecificOutput"] = {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}
        elif host in ("claude", "codex") and decision == "deny":
            body["hookSpecificOutput"] = {"hookEventName": "PermissionRequest",
                                          "decision": {"behavior": "deny", "message": reason}}
    elif event == "prompt" and decision == "block":
        # /always-allow and /autonomous-mode are answered by the hook itself, so they never reach the assistant.
        body.update({"decision": "block", "reason": reason})
    elif event in ("session-start", "prompt", "subagent-start") and context:
        body["hookSpecificOutput"] = {"hookEventName": names[event], "additionalContext": context}
    elif event == "pre-tool":
        if host == "codex" and decision == "ask":
            decision = ""
        if decision == "allow" and (host == "claude" or (host == "codex" and updated_input is not None)):
            # Codex gets allow only with new arguments (an agent's prompt with the skill line), which need it.
            body["hookSpecificOutput"] = {"hookEventName": "PreToolUse", "permissionDecision": "allow"}
            if updated_input is not None:
                body["hookSpecificOutput"]["updatedInput"] = updated_input
        elif decision in ("ask", "deny"):
            body["hookSpecificOutput"] = {
                "hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": reason,
            }
            if decision == "ask" and host == "claude" and updated_input is not None:
                body["hookSpecificOutput"]["updatedInput"] = updated_input
        if context and decision != "deny":
            # The skills for this moment, added to what the agent sees next. A blocked call gets only its reason.
            body.setdefault("hookSpecificOutput", {"hookEventName": "PreToolUse"})["additionalContext"] = context
    elif event == "stop" and reason:
        body.update({"decision": "block", "reason": reason})
    if notice and (host == "claude" or (host == "codex" and event == "stop")):
        body["systemMessage"] = notice
    return (json.dumps(body), 0) if body else ("", 0)


def handle(host, event, payload):
    project = find_project(payload)
    if project_has_own_install(host, project):
        # This project has its own Star Code for this app, whose hooks answer for it.
        return emit(host, event, decision="none")
    if event == "session-start":
        if (project / ".star-code").is_dir():
            try:
                private_folder(project)
            except OSError:
                pass
        context = session_context(host, project)
        notice = session_notice(host, project)
        state = project_state(project)
        first = ""
        if state == "empty":
            first = intro_context(host, project)
        elif state == "existing":
            first = existing_project_context(host, project)
            notice += "\n" + "Star Code sees an existing project here and won't ask the new-project questions again."
        if state != "known":
            mark_project(project, state)
        terms_line = open_pending_private_terms(host)
        if terms_line:
            context += "\n\n" + terms_line
        if host == "opencode":
            # OpenCode's plugin adds the session-start text to every turn, so the intro goes once, on the first turn.
            return emit(host, event, context=context, notice=notice, once=first)
        return emit(host, event, context=context + ("\n\n" + first if first else ""), notice=notice)
    if event == "prompt":
        text = prompt_text(payload)
        request = always_allow_request(text)
        if request and host in ("claude", "codex"):
            return emit(host, event, decision="block", reason=set_always_allow(project, request))
        request = autonomous_request(text)
        if request and host in ("claude", "codex"):
            return emit(host, event, decision="block", reason=set_autonomous(project, request))
        request = star_privacy_request(text)
        if request and host in ("claude", "codex"):
            return emit(host, event, decision="block", reason=answer_star_privacy(request))
        try:
            record_prompt_skills(project, payload, route_prompt(text) if text else [])
        except Exception:
            pass  # the reminder still goes out
        return emit(host, event, context=prompt_context(payload, project))
    if event == "permission":
        decision, reason = permission_answer(host, payload, project)
        return emit(host, event, decision=decision, reason=reason)
    if event == "subagent-start":
        return emit(host, event, context=subagent_start_context(host, project))
    if event == "pre-tool":
        decision, reason, notice = check(host, payload, project)
        actions = tool_actions(host, payload)
        name = tool_call(host, payload)[0].casefold()
        if decision == "allow" and host == "claude" and (
                (actions and all(a["kind"] == "read" for a in actions)) or name not in CHECKED_TOOLS):
            # A read, or a tool Star Code only reads for skills (Agent, Task, SendMessage, Skill), gets no answer,
            # so Claude Code's own rules for it apply.
            decision = "none"
        updated, context = None, ""
        box = sudo_password_box(host, payload, project) if decision != "deny" else None
        if box and box[0] == "retry":
            decision, reason = "deny", box[1]
        elif box:
            updated = box[1]
        if decision != "deny":
            try:
                context, spawn = tool_guidance(host, payload, project)
            except Exception:  # pointing at skills must never stop a step
                context, spawn = "", None
            if spawn is not None and updated is None:
                updated = spawn
                if decision == "none":
                    decision = "allow"  # Claude Code can refuse new input with no decision, in auto mode
        return emit(host, event, decision=decision, reason=reason, notice=notice, updated_input=updated,
                    context=context)
    reason, notice = stop_reason(payload, project)
    return emit(host, event, reason=reason, notice=notice)


def subagent_start_context(host, project):
    """What a newly started agent sees first: the foundations in full and every task skill with its file."""
    guide = _guide()
    where = skill_where(project)
    text = guide.subagent_context(session_context(host, project), task_skills(), where)
    if len(text) > SUBAGENT_LIMIT:
        # Too long for the app to keep whole: name the foundations by file instead of in full.
        text = guide.subagent_context("STAR CODE IS ACTIVE. Read and follow these first, in this order: " + ", ".join(
            f"{guide.display_name(name)} ({where(name)})" for name in foundations()) + ".",
            task_skills(), where)
    return text


def _raw_commands(host, payload, raw):
    try:
        return " ".join(a.get("command", "") for a in tool_actions(host, payload) if a["kind"] == "shell")
    except Exception:
        return raw if isinstance(raw, str) else ""


def publishes(host, payload, raw=""):
    """Tell whether a tool call pushes. If the call cannot be read, look for push words in the raw input."""
    try:
        commands = " ".join(a.get("command", "") for a in tool_actions(host, payload) if a["kind"] == "shell")
        return pushes(commands)
    except Exception:
        text = raw if isinstance(raw, str) else ""
        return any(re.search(pattern, text) for pattern in PUSH_PATTERNS)


def _still_autonomous(payload):
    """After a crash, tell whether autonomous mode can still be read as on. Any doubt means no."""
    try:
        return autonomous_on(find_project(payload))
    except Exception:
        return False


SUBAGENT_LIMIT = 9000  # Claude Code keeps 10,000 characters of a hook's text; Codex about 2,500 tokens

FAILED_STEP = {
    "session-start": "load its rules at the start of this session",
    "prompt": "add its reminder to your last message",
    "pre-tool": "check this step",
    "stop": "check for untested changes at the end of this turn",
    "permission": "answer Claude Code's permission prompt",
    "subagent-start": "give the new agent its rules",
}


def failure_output(host, event, payload, raw, name):
    """What a hook prints after an internal error, so the failure never looks like a pass.

    A push is blocked (its privacy gate did not run) and a sudo command still asks, unless autonomous
    mode can still be read as on. Anything else is left to the host with a warning, so a Star Code bug
    never adds a prompt. A failed permission answer leaves Claude Code's dialog to the user.
    """
    notice = f"Star Code's hook failed ({name}) and could not {FAILED_STEP[event]}. {UNVERIFIED}"
    if event == "permission":
        return emit(host, event, decision="none", notice=notice)
    if event != "pre-tool":
        return emit(host, event, notice=notice)
    if publishes(host, payload, raw):
        return emit(host, event, decision="deny", notice=notice,
                    reason=f"Code Privacy: the publication gate failed to run ({name}).")
    if host in ASKING_HOSTS and ESCALATION_PATTERN.search(_raw_commands(host, payload, raw)):
        if _still_autonomous(payload):
            return emit(host, event, decision="allow", notice=notice)
        return emit(host, event, decision="ask", notice=notice,
                    reason=f"Star Code: its check did not run ({name}), and this command runs with administrator rights.")
    return emit(host, event, decision="none", notice=notice)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Star Code lifecycle hook")
    parser.add_argument("--host", choices=HOSTS, required=True)
    parser.add_argument("--event", choices=EVENTS, required=True)
    args = parser.parse_args(argv)
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    try:
        text, code = handle(args.host, args.event, payload)
    except Exception as error:  # A hook bug must not stall the session, and must not look like a pass.
        name = type(error).__name__
        sys.stderr.write(f"Star Code hook failed after an internal error: {name}\n")
        try:
            text, code = failure_output(args.host, args.event, payload, raw, name)
        except Exception:
            # Exit code 2 blocks a tool call in Claude Code and Codex. Only a push or sudo is held this way;
            # anything else goes on, so a Star Code bug never stops ordinary work.
            risky = any(re.search(pattern, raw) for pattern in PUSH_PATTERNS) or ESCALATION_PATTERN.search(raw)
            text, code = "", 2 if args.event == "pre-tool" and risky else 0
    if text:
        sys.stdout.write(text + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
