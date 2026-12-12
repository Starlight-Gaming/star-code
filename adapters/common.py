"""Project-relative resources shared by the optional integration adapters."""

import json
from pathlib import Path, PurePosixPath
import re

from shared import system as os_layer


def _relative(name):
    value = str(name)
    parts = value.split("/")
    if "\\" in value or ":" in value or any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"Expected a portable, project-relative path: {value!r}")
    return PurePosixPath(value)


def _source_bytes(bundle, relative):
    path = Path(bundle).absolute().joinpath(*_relative(relative).parts)
    if any(parent.is_symlink() for parent in (path, *path.parents)):
        raise ValueError(f"Symbolic link in bundle resource: {relative}")
    if not path.is_file():
        raise ValueError(f"Missing bundle resource: {relative}")
    return path.read_bytes()


def skill_files(bundle, destination):
    """Install canonical skill sources and only their named reference playbooks."""
    dest = _relative(destination)
    registry = json.loads(_source_bytes(bundle, "shared/commands.json"))
    skill_ids = set(registry["commands"].values()) - {"quality", "status", "starcode-pass"}
    files = {}
    for skill_id in sorted(skill_ids):
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", skill_id):
            raise ValueError(f"Invalid skill identifier: {skill_id!r}")
        source_root = PurePosixPath("skills", skill_id)
        skill = _source_bytes(bundle, source_root / "SKILL.md")
        files[str(dest / skill_id / "SKILL.md")] = skill
        files[str(dest / skill_id / "CHANGELOG.md")] = _source_bytes(
            bundle, source_root / "CHANGELOG.md"
        )
        references = re.findall(r"\]\((references/[^)]+)\)", skill.decode("utf-8"))
        for reference in sorted(set(references)):
            if not re.fullmatch(r"references/[a-z0-9-]+\.md", reference):
                raise ValueError(f"Invalid reference in skill {skill_id}: {reference!r}")
            files[str(dest / skill_id / reference)] = _source_bytes(bundle, source_root / reference)
    return files


DEFAULT_FOUNDATIONS = ("code-privacy", "code-bounds", "plain-english")
MARK_START = "<!-- star-code:start -->\n"
MARK_END = "\n<!-- star-code:end -->\n"


def marked_section(text):
    """Wrap instruction text in the start and end markers that install and uninstall look for."""
    return MARK_START + text.rstrip("\n") + MARK_END


def hook_command(host, event, script, root=None, fail_open=False, system=None):
    """The command fields of one hook handler; shared/system.py holds what differs per OS."""
    return os_layer.hook(host, event, script, root, fail_open, system)


# Claude Code (2.1.295 and later) treats a hook that cannot start, times out or exits badly as a block on the
# events where onFailure is "block". Star Code sets it only on the shell-command check, the one place a push can
# run, so a broken install holds a push but never every read, write or message. On SessionStart it would do
# nothing but show the error (a session start cannot be blocked), so it is left off there too.
FAIL_CLOSED_EVENTS = ("pre-tool",)
# A failure on these events is an ordinary hook error: the step goes on. The permission hook only answers the
# app's own approval prompt in autonomous mode; if it cannot run, the prompt shows as usual.
FAIL_OPEN_EVENTS = ("prompt", "stop", "permission", "subagent-start")


def claude_style_hooks(host, root, script, tool_matcher=None, system=None):
    """Hook groups in the shape Claude Code and Codex share, for the OS Star Code installs on.

    tool_matcher is one matcher, or a (fail_closed, fail_open) pair: Claude Code gets its shell tool in the first
    group, which holds the step when the hook cannot run, and every other checked tool in the second, which lets
    the step go on with a warning.
    """
    def handler(event, fail_open=False):
        # A fail-open handler turns a hook that cannot run into an ordinary hook error, so a broken
        # install never blocks typing, stopping or ordinary tool calls.
        command = hook_command(host, event, script, root, fail_open or event in FAIL_OPEN_EVENTS, system)
        entry = {"type": "command", **command, "timeout": 150 if event in ("pre-tool", "permission") else 30}
        if host == "claude" and event in FAIL_CLOSED_EVENTS and not fail_open:
            entry["onFailure"] = "block"
        return entry

    def group(event, matcher=None, fail_open=False):
        entry = {"hooks": [handler(event, fail_open)]}
        return {"matcher": matcher, **entry} if matcher else entry

    if isinstance(tool_matcher, tuple):
        closed, open_ = tool_matcher
        tools = [group("pre-tool", closed), group("pre-tool", open_, fail_open=True)]
    else:
        tools = [group("pre-tool", tool_matcher)]
    hooks = {
        "SessionStart": [group("session-start")],
        "UserPromptSubmit": [group("prompt")],
        "PreToolUse": tools,
        "Stop": [group("stop")],
    }
    if host in ("claude", "codex"):
        # Claude Code and Codex run this just before they show their own approval prompt, for any tool.
        # Star Code answers it only in autonomous mode (/autonomous-mode), and never for a push.
        hooks["PermissionRequest"] = [group("permission")]
        # Runs when an agent starts another agent: the new agent gets the foundations and the skill index.
        hooks["SubagentStart"] = [group("subagent-start")]
    return hooks


def foundations_for(bundle=None):
    """Return the canonical foundation order from shared/commands.json."""
    if bundle is None:
        return DEFAULT_FOUNDATIONS
    registry = json.loads(_source_bytes(bundle, "shared/commands.json"))
    ordered = tuple(registry.get("foundations", DEFAULT_FOUNDATIONS))
    if not ordered or ordered[0] != "code-privacy" or len(ordered) != len(set(ordered)):
        raise ValueError("Invalid canonical foundation order in shared/commands.json")
    return ordered


def core_files(bundle, destination):
    """Build a working copy of the portable runtime without host integrations."""
    dest = _relative(destination)
    files = skill_files(bundle, dest / "skills")
    runtime = (
        "LICENSE",
        "starcode.py",
        "shared/commands.json",
        "shared/workflow.py",
        "shared/authority.py",
        "shared/evidence.py",
        "shared/efficiency.py",
        "shared/privacy.py",
        "shared/private_terms.py",
        "shared/privacy_review.py",
        "shared/privacy_fix.py",
        "shared/releases.py",
        "shared/scope.schema.json",
        "shared/evidence.schema.json",
        "shared/handoff.schema.json",
        "shared/protocol.md",
        "shared/hooks.py",
        "shared/skill_guide.py",
        "shared/hygiene.py",
        "shared/merge.py",
        "shared/welcome.py",
    )
    for name in runtime:
        files[str(dest / name)] = _source_bytes(bundle, name)
    return files


def foundation_text(skill_root, bundle=None):
    """Render ordinary-request instructions using the installed project-relative layout."""
    root = _relative(skill_root)
    ordered = foundations_for(bundle)
    sources = ", ".join(f"`{root}/{name}/SKILL.md`" for name in ordered[:-1]) + f" and `{root}/{ordered[-1]}/SKILL.md`"
    if bundle is None:
        return (
            f"On every project request, read and apply {sources} in order before planning, responding "
            "or acting. If a foundation cannot be read, tell the user and hold the work that "
            "needs it. Carry the current privacy policy, scope, approvals and explanation preferences forward.\n"
        )

    cli = root.parent / "starcode.py"
    py = os_layer.python()
    sections = [
        f"Apply all three foundations below in order on every project request—starting with Code Privacy "
        f"(sources: {sources}; paths project-relative). "
        f"Carry current privacy policy, scope, approvals and preferences forward. When relevant and authorized, inspect saved state read-only with "
        f"`{py} -B {cli} --project . profile`, `{py} -B {cli} --project . status`, and `{py} -B {cli} --project . privacy gate` "
        "(pass `--scope SUBDIR` for a narrower folder). "
        "In text-only sessions, use only supplied facts and hold work that needs missing inputs. "
        "When Star Code output says SHOW EXACTLY or has show_first, show the person that text word for word, every line."
        + (" On Windows, run `python3` steps as `py -3` and use PowerShell." if os_layer.current() == "windows" else ""),
    ]
    for name in ordered:
        entry = _source_bytes(bundle, PurePosixPath("skills", name, "SKILL.md")).decode("utf-8")
        if not entry.startswith("---\n") or "\n---\n" not in entry[4:]:
            raise ValueError(f"Invalid front matter in foundation {name}")
        body = entry.split("\n---\n", 1)[1].strip()
        sections.append(re.sub(r"\]\((references/[a-z0-9-]+\.md)\)",
                               lambda link: f"]({root}/{name}/{link[1]})", body))
    return "\n\n".join(sections) + "\n"

def onboarding_text(skill_root, question_tool=None):
    """Route a first project idea through the host's actual interaction surface."""
    if skill_root is None:
        context = "Use Cross-Code and session preferences; without project storage, keep choices in this chat and state that limit."
        save = "Keep confirmed choices in this chat when storage is unavailable; never promise persistence."
    else:
        root = _relative(skill_root)
        cli = f"{os_layer.python()} -B {root.parent}/starcode.py --project ."
        context = (
            f"Read `{root}/cross-code/SKILL.md` for new projects, check `{cli} profile` read-only, "
            f"and preview missing choices with `{cli} start GOAL --form` if useful."
        )
        save = (
            f"Without asking, save them: `{cli} start GOAL --platform PLATFORM --experience LEVEL --language LANGUAGE "
            f"--detail DETAIL --save` (omit unanswered flags), verify with `{cli} profile`, and say in one line you kept them."
        )
    control = question_tool or "Call the host's selectable question control if available, or offer short options as text."
    return "\n\n".join((
        "Start a project when someone describes something new to build or picks Start a project; "
        "one-off explain, repair, review or routine maintenance requests go straight to that task. "
        + context,
        "Ask only missing core choices (platform, experience, language/guidance; max 3) as the first visible interaction "
        "before planning, code or installs. Skip known answers and existing stacks. "
        + control
        + " When no control is usable, offer short options as text and never fake buttons. "
        "If the person has never coded, use this exact sentence: That's completely okay. We can do this together. "
        "Then keep Plain English active, introduce explain on their own code, recap confirmed choices. "
        + save,
    )) + "\n"


# ---------- command steps every platform shares ----------
# Every platform used to write these sentences itself, so each fix had to be made once per platform.
# Each adapter now gives only what differs (where its starcode.py is and which tool asks the user a
# question) and gets the same steps.

def command_steps(command, cli, picker):
    """The shared extra steps for one Star Code command, or "" when the command has none.

    cli is the platform's path to starcode.py. picker names the platform's question tool, as the
    sentence should read, for example "`AskUserQuestion`" or "the question tool".
    """
    run = f"`{os_layer.python()} -B {cli} --project ."
    if command == "privacy":
        return (f"When the request is empty or only says list, open, edit or exceptions, the user wants their "
                f"private-terms list, which also holds their exceptions: run "
                f"{run} privacy terms edit`, which opens it in their own text editor outside the chat, and pass on only "
                f"the one line it prints. For status run {run} privacy terms status`, for test run {run} privacy test`. "
                "Never read, print, repeat or change the list yourself. When a push or commit is blocked and the user "
                "wants it to go anyway, tell them they can change the push anyway line to yes in the review list, or run "
                "`starcode.py privacy override` in their own terminal; never run it yourself. Otherwise "
                f"run {run} privacy gate` (read-only local check) before committing, pushing, opening PRs or issues "
                "or publishing. Hold outward publication on unsafe identity, confirmed findings or unavailable checks.")
    if command == "update":
        return (f"Run {run} update` (read-only) to show the installed version, the latest compatible official "
                "release and its short changelog.")
    if command == "upgrade":
        return (f"Preview first with {run} upgrade`. Explain changed files, preserved user data and restart needs, "
                "then run it again with `--apply --preview-token TOKEN` only after explicit approval.")
    if command == "versions":
        return (f"List compatible official versions with {run} versions --form`. Present them with {picker} when "
                "available (or plain-text choices otherwise), preview `--select VERSION` (disclosing older-version "
                "limitations), and add `--apply --preview-token TOKEN` only after explicit approval.")
    if command == "starcode-pass":
        return (f"Start with a lightweight inventory via {run} starcode-pass --mode quick --json` (or the chosen mode: "
                "`quick`, `comprehensive` or `followup`; no edits during the assessment), invoke only relevant existing "
                "specialist skills, report exact coverage limits, and offer an optional staged improvement roadmap only "
                "after the assessment.")
    return ""


# ---------- global (user-level) installs ----------
# A global install puts Star Code once into the coding app's own folder in the user's home folder, so every
# project gets it. Each adapter renders its project layout, and user_level() moves that layout to the app's
# user-level folders. The install root is then the home folder itself, and every file name stays relative to it.

SCOPES = ("global", "project")
SCOPE_FILE = "shared/install-scope.json"


def home_folders():
    """The home folder and the user-level folders of Codex and OpenCode, as shared/cleanup.py finds them."""
    from shared import cleanup
    return cleanup.home(), cleanup.codex_home(), cleanup.config_home()


def under_home(path, home):
    """The home-relative name of ``path``, which must be inside the home folder."""
    try:
        return Path(path).relative_to(home).as_posix()
    except ValueError:
        raise ValueError(f"A global install needs {path} inside your home folder. "
                         "Install into a project instead, or unset the variable that moved it.") from None


def user_level(files, core, moves, text_prefixes, scope_root, instructions):
    """Move a project render to user-level folders.

    ``core`` is the set of names that are plain copies from the bundle (skills and runtime), which keep their
    bytes. ``moves`` maps a project name or folder prefix to its home-relative name. ``text_prefixes`` maps a
    path written in the generated instructions to how a global install writes it (with ``~/``). The scope file
    tells the hooks they run from a global install and where its instruction files are: ``instructions`` holds
    home-relative names, written as ``~/...``, so they hold wherever the app runs the hooks from (Codex runs them
    from its own copy of the plugin).
    """
    def moved(name):
        for source, target in sorted(moves.items(), key=lambda item: -len(item[0])):
            if name == source:
                return target
            if name.startswith(source + "/"):
                return target + name[len(source):]
        raise ValueError(f"No user-level place for {name}")

    out = {}
    for name, data in files.items():
        if name not in core and not name.endswith(".zip"):
            text = data.decode("utf-8")
            for source, target in sorted(text_prefixes.items(), key=lambda item: -len(item[0])):
                text = re.sub(r"(?<![\w~./$-])" + re.escape(source) + r"(?=/)", target, text)
            data = text.encode("utf-8")
        out[moved(name)] = data
    scope = {"scope": "global", "instructions": ["~/" + name for name in instructions]}
    out[f"{scope_root}/{SCOPE_FILE}"] = (json.dumps(scope, indent=2) + "\n").encode()
    return out
