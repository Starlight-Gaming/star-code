"""Render project files for local coding sessions and an optional desktop upload."""

import io
import json
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from adapters.common import (
    command_steps,
    claude_style_hooks, core_files, foundation_text, foundations_for, marked_section, onboarding_text, user_level,
)
from shared import system as os_layer


# Shell commands are checked in a group that holds the step if the hook cannot run (a push may be in it). The
# rest fail open: Star Code reads them for privacy and for skills, and a broken hook must not stop them.
TOOL_MATCHER = ("Bash", "Write|Edit|MultiEdit|NotebookEdit|Read|Grep|Glob|Agent|Task|SendMessage|Skill")
# Each hook is (the variable Claude Code sets for the folder, the script's path under it).
LOCAL_SCRIPT = ("CLAUDE_PROJECT_DIR", ".claude/shared/hooks.py")
PLUGIN_SCRIPT = ("CLAUDE_PLUGIN_ROOT", "shared/hooks.py")
CLAUDE_SECTION = (
    "# Star Code\n\n"
    "Star Code guides every request in this project and is not optional. Before planning, answering "
    "or acting, read `.claude/rules/star-code.md` and apply Code Privacy, Code Bounds and Plain English, "
    "in that order. Read the matching skill in `.claude/skills/` before a task of that kind.\n\n"
    "The hooks in `.claude/settings.json` load these rules at the start of each session, check file "
    "writes and shell commands, run the privacy gate before every push, and ask for tests before a turn "
    "ends with untested changes. Star Code asks you only before sudo and pushes; type /always-allow to stop "
    "it asking before pushes in this project, or /autonomous-mode for a run with no prompts at all. HOOKS.md in the Star Code package explains how to turn the "
    "hooks on.\n"
)


def _json(value):
    return (json.dumps(value, indent=2) + "\n").encode()


NATIVE_QUESTION = (
    "Call `AskUserQuestion` if it is available in this session. If the person has already "
    "said they have never coded, begin `questions[0].question` with this exact prefix: "
    "That's completely okay. We can do this together. You can select code from your project "
    "and ask me to explain what it does. Append the first unanswered onboarding question "
    "in that same field. Show the welcome only once, inside that question. Keep it out "
    "of a separate chat introduction, headers, options and the recap. Give each missing "
    "question a short header and selectable options with clear labels and descriptions. "
    "Allow multiple selections for platforms. Use the control's answered choices, and "
    "treat a dismissal or timeout as unanswered."
)


def _archive(files):
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        for path, data in sorted(files.items()):
            member = ZipInfo(path, (1980, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            member.compress_type = ZIP_DEFLATED
            archive.writestr(member, data)
    return output.getvalue()


def _command(name, skill, foundations, protocol, local, onboarding):
    if name == "quality":
        # protocol.md links its schemas as siblings; from commands/ they must point at shared/.
        shared = ".claude/shared/" if local else "../shared/"
        action = re.sub(r"\]\(([a-z]+\.schema\.json)\)", lambda link: f"]({shared}{link[1]})", protocol)
    elif name == "status":
        action = (
            "Read the current project profile and scope, findings and coverage records "
            "where access is authorized. Report completed, current, next and blocked "
            "work, source identity, test outcomes and reasons. Keep this read-only. "
            "If records are unavailable, report exactly what you could inspect."
        )
    elif name == "starcode-pass":
        action = (
            "Run a coordinated, strictly read-only engineering assessment under Code Privacy, Code Bounds, "
            "and Plain English without modifying files, installing, committing, or publishing. "
            "Offer three selectable modes (not mandatory consecutive stages): Quick health check (`quick`), "
            "Comprehensive assessment (`comprehensive`), or Follow-up verification (`followup`). "
            + (command_steps(name, ".claude/starcode.py", "`AskUserQuestion`") if local else
               "Start with a lightweight inventory of authorized inputs, invoke only relevant existing specialist skills, "
               "report exact coverage limits, and offer an optional staged improvement roadmap only after the assessment.")
        )
    else:
        target = f".claude/skills/{skill}/SKILL.md" if local else f"star-code:{skill}"
        action = f"Load and follow {target}. Apply its on-demand references when needed."
    if name == "start":
        explanation = "/star-explain" if local else "/star-code:explain"
        action += f"\n{onboarding}\nIntroduce {explanation} to beginners."
    if name == "explain":
        action += (
            "\nShow the exact selected project code unless private values require redaction, then explain what it does, why it is "
            "there and where it fits. If the selection is inaccessible, ask for the "
            "bounded snippet. Keep the operation read-only."
        )
    elif name in ("privacy", "update", "upgrade", "versions"):
        offline = {
            "privacy": "With no request (or list, open, edit, status or test), Star Code's hook answers this command by "
                       "opening the user's private-terms list in their own editor; never read, print or change that "
                       "list yourself. Otherwise run a read-only privacy review of the supplied files, metadata or "
                       "draft publication text and redact sensitive values by default.",
            "update": "Check the installed and latest compatible official Star Code versions read-only without "
                      "changing files.",
            "upgrade": "Preview the latest compatible official Star Code upgrade and wait for explicit approval before "
                       "applying.",
            "versions": "List compatible official Star Code versions using `AskUserQuestion` (or plain-text choices), "
                        "preview the chosen version, and apply only after approval.",
        }
        action += "\n" + (command_steps(name, ".claude/starcode.py", "`AskUserQuestion`") if local else offline[name])
    metadata = f"description: Run the Star Code {name} workflow in the current project."
    if name == "start":
        metadata = 'description: Start a project from your idea and choose how to build it.\nargument-hint: "[your idea]"'
    elif name == "privacy":
        metadata = ("description: Open your private-terms list in your own editor (status or test to check it), or run "
                    "local read-only privacy checks before committing, pushing or publishing.\n"
                    'argument-hint: "[list|status|test|what to check]"')
    elif name == "starcode-pass":
        metadata = 'description: Run a coordinated read-only project assessment (quick, comprehensive, or followup).\nargument-hint: "[quick|comprehensive|followup]"'
    elif name == "update":
        metadata = "description: Check installed and latest compatible official Star Code versions (read-only)."
    elif name == "upgrade":
        metadata = "description: Preview and install the latest compatible official Star Code release with approval."
    elif name == "versions":
        metadata = "description: Pick a compatible official Star Code version to preview or install, including older releases."
    return (
        f"---\n{metadata}\n---\n\n"
        f"{foundations}\n{action}\n\nTreat the user's request as ordinary text. "
        "Keep its authorized scope, mode, revision, constraints and allowed outputs. "
        "A command invocation grants no new permission.\n"
    ).encode()


# /always-allow is answered by Star Code's UserPromptSubmit hook, which blocks the message and records the
# choice, so the command body only runs when that hook did not. Claude cannot run it itself.
ALWAYS_ALLOW = (
    "---\n"
    "description: Stop Star Code asking before pushes in this project (add off to ask again, status to check)\n"
    "argument-hint: \"[off|status]\"\n"
    "disable-model-invocation: true\n"
    "---\n\n"
    "Star Code's hook did not answer this command, so nothing changed: Star Code still asks before every push "
    "in this project. Tell the user that in one sentence, and that HOOKS.md explains how to turn the hooks on. "
    "Do not change any setting or file yourself.\n"
).encode()


# /autonomous-mode works the same way: only the user's own message, answered by the hook, changes it.
AUTONOMOUS = (
    "---\n"
    "description: Let Star Code run with no prompts in this project: sudo, pushes that pass the privacy check and "
    "Claude Code's own prompts go through (add off to turn it off, status to check)\n"
    "argument-hint: \"[off|status]\"\n"
    "disable-model-invocation: true\n"
    "---\n\n"
    "Star Code's hook did not answer this command, so nothing changed: autonomous mode is still off in this "
    "project. Tell the user that in one sentence, and that HOOKS.md explains how to turn the hooks on. "
    "Do not change any setting or file yourself.\n"
).encode()


def render(bundle, *, include_onboarding: bool = True, scope: str = "project"):
    """Render the project layout, or with scope="global" the same files in ~/.claude for every project."""
    files = _render(bundle, include_onboarding)
    if scope == "project":
        return files
    if scope != "global":
        raise ValueError(f"Unknown install scope: {scope}")
    files = user_level(files, set(core_files(bundle, ".claude")), {".claude": ".claude", "CLAUDE.md": ".claude/CLAUDE.md",
                       "star-code-import": ".claude/star-code-import"}, {".claude": "~/.claude"}, ".claude",
                       [".claude/CLAUDE.md"])
    # Claude Code runs user-level hooks in every project, so they name the script by the home folder.
    home = "USERPROFILE" if os_layer.current() == "windows" else "HOME"
    files[".claude/settings.json"] = _json({"hooks": claude_style_hooks("claude", home, ".claude/shared/hooks.py",
                                                                        TOOL_MATCHER)})
    files[".claude/CLAUDE.md"] = marked_section(GLOBAL_SECTION).encode()
    return files


GLOBAL_SECTION = CLAUDE_SECTION.replace("every request in this project", "every request in every project").replace(
    "`.claude/", "`~/.claude/")


def _render(bundle, include_onboarding):
    local_root = ".claude"
    local_files = core_files(bundle, local_root)
    plugin_files = {path[len(local_root) + 1:]: data for path, data in local_files.items()}
    registry = json.loads(plugin_files["shared/commands.json"])
    protocol = plugin_files["shared/protocol.md"].decode()
    local_command_foundations = "Apply Code Privacy, Code Bounds and Plain English in order from .claude/rules/star-code.md."
    account_foundations = (
        "For every request, including ordinary conversation, first load and apply "
        "star-code:code-privacy, then star-code:code-bounds and star-code:plain-english. Keep the current privacy policy, scope, "
        "approvals and project profile. If a foundation is unavailable, explain the "
        "gap and hold the work that needs it."
    )
    manifest = {
        "name": "star-code",
        "displayName": "Star Code",
        "author": {"name": "Star Code"},
        "version": registry["version"],
        "license": "MIT",
        "description": "Welcome new developers, protect privacy, review and test software, and explain real project code.",
    }
    plugin_files[".claude-plugin/plugin.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    plugin_files["hooks/hooks.json"] = _json({"hooks": claude_style_hooks("claude", *PLUGIN_SCRIPT, TOOL_MATCHER)})
    plugin_files["commands/always-allow.md"] = ALWAYS_ALLOW
    local_files[".claude/commands/always-allow.md"] = ALWAYS_ALLOW
    plugin_files["commands/autonomous-mode.md"] = AUTONOMOUS
    local_files[".claude/commands/autonomous-mode.md"] = AUTONOMOUS
    local_files[".claude/settings.json"] = _json({"hooks": claude_style_hooks("claude", *LOCAL_SCRIPT, TOOL_MATCHER)})
    local_files["CLAUDE.md"] = marked_section(CLAUDE_SECTION).encode()
    plugin_files["README.md"] = (
        "# Star Code\n\nChoose a project and describe what you want to build. "
        "Use the plugin menu to select start, or select explain with a piece of your own code. "
        "The eleven skills support privacy protection, project design, testing, review and stewardship. Add the "
        "supplied project instructions to the selected project's settings so Code Privacy, Code Bounds and "
        "Plain English guide ordinary conversations. See PROJECT-INSTRUCTIONS.txt in this archive."
    ).encode()
    local_onboarding = onboarding_text(".claude/skills", NATIVE_QUESTION)
    account_onboarding = "Load star-code:cross-code for first-project onboarding.\n" + onboarding_text(
        None, NATIVE_QUESTION
    )
    instructions = [account_foundations]
    for skill in foundations_for(bundle):
        source = plugin_files[f"skills/{skill}/SKILL.md"].decode()
        body = source.split("\n---\n", 1)[1].strip()
        instructions.append(re.sub(r"\[([^\]]+)\]\(references/[^)]+\)", r"\1", body))
    if include_onboarding:
        instructions.append(account_onboarding)
    instructions.append(
        "Use only project data actually available in this session. If the host cannot read or "
        "save a project profile, say so and use the supplied preferences within this conversation."
    )
    account_instructions = ("\n\n".join(instructions) + "\n").encode()
    plugin_files["PROJECT-INSTRUCTIONS.txt"] = account_instructions
    for name, skill in registry["commands"].items():
        local_cmd = "starcode-pass.md" if name == "starcode-pass" else f"star-{name}.md"
        local_files[f".claude/commands/{local_cmd}"] = _command(
            name, skill, local_command_foundations, protocol, local=True, onboarding=local_onboarding
        )
        plugin_files[f"commands/{name}.md"] = _command(
            name, skill, account_foundations, protocol, local=False, onboarding=account_onboarding
        )
    local_files[".claude/rules/star-code.md"] = (
        foundation_text(".claude/skills", bundle) + ("\n" + local_onboarding if include_onboarding else "")
    ).encode()
    local_files["star-code-import/project-instructions.txt"] = account_instructions
    local_files["star-code-import/star-code.zip"] = _archive(plugin_files)
    return local_files
