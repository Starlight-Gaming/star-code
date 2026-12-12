"""Point the agent, and every agent it starts, at the right Star Code skill at the right moment.

No coding app lets a hook load a skill: a hook can only add text that names it (research-hooks-4-agents.md,
section 3). So Star Code names the skill where it matters and never blocks for it:
- when an agent is started or sent a new task: the spawn prompt gets one line naming the skills its task needs,
  unless it already names them (``spawn_update``);
- the first time in a session the agent edits code, starts a file, runs tests, commits or deletes, or writes a
  very long file: the matching skills are named once (``moment_skills``);
- a read of a skill's SKILL.md, or a call of the app's skill tool, is recorded as evidence (``skills_read``), so the
  end-of-turn check can tell a skill that was read from one that was only named.

This module only reads. It decides nothing about permissions: shared/hooks.py does that.
"""

from __future__ import annotations

import re

# Tools that start an agent or hand one a new task, by app (lower case). Codex also reports spawn_agent as Agent.
SPAWN_TOOLS = frozenset({
    "agent", "task", "sendmessage",                                  # Claude Code
    "spawn_agent", "send_input", "send_message", "followup_task",   # Codex (and Antigravity's send_message)
    "subagent",                                                      # OpenCode V2 (task in V1)
    "invoke_subagent",                                               # Antigravity
})
# The tool an app offers for loading a skill by name.
SKILL_TOOLS = frozenset({"skill"})
# Where a spawn or message tool keeps the text of the task, tried in this order.
TEXT_KEYS = ("prompt", "Prompt", "message", "Message", "task", "Task", "instructions", "Instructions",
             "content", "Content", "text", "Text", "input")
SKILL_NAME_KEYS = ("skill", "name", "id", "skill_name", "skillName", "command")
# Apps with no hook that runs when an agent starts: their spawn line also names the three foundations.
NO_SUBAGENT_START = ("antigravity", "opencode")
LONG_WRITE_LINES = 400
SKILL_FILE = re.compile(r"(?:^|[\\/])skills[\\/]([a-z][a-z0-9-]*)[\\/](?:SKILL\.md|references[\\/])", re.IGNORECASE)
SPAWN_MARK = "Star Code: before you start"

TEST_COMMAND = re.compile(
    r"\b(?:pytest|tox|nox|jest|vitest|mocha|ctest|rspec|phpunit)\b|\bpython3?\s+(?:-\S+\s+)*-m\s+(?:unittest|pytest)\b"
    r"|\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b|\b(?:cargo|go|dotnet|swift)\s+test\b|\bmake\s+(?:test|check)\b"
    r"|\bgradlew?\s+(?:\S+\s+)*test\b|\bmvn\s+(?:\S+\s+)*test\b|\btests?[\\/]run\.py\b")
UPKEEP_COMMAND = re.compile(
    r"\bgit\s+(?:\S+\s+)*?(?:commit|branch\s+-[dD]|clean|stash\s+(?:drop|clear)|reset\s+--hard)\b"
    r"|\b(?:rm|rmdir|del|rd|erase|Remove-Item)\b"
    r"|\b(?:npm|pnpm|yarn|bun)\s+(?:install|add|remove|uninstall|update|upgrade)\b"
    r"|\b(?:pip3?|uv\s+pip|poetry|cargo|gem|brew)\s+(?:install|add|remove|uninstall|update|upgrade)\b")
REVIEW_COMMAND = re.compile(r"\bgit\s+(?:\S+\s+)*?diff\b|\bgh\s+pr\s+(?:view|diff|review|checks)\b")


def display_name(name: str) -> str:
    """code-tester -> Code Tester, cross-code -> Cross-Code."""
    return "Cross-Code" if name == "cross-code" else " ".join(part.capitalize() for part in name.split("-"))


def named_in(text: str, name: str) -> bool:
    """Tell whether text already points at a skill, by its name, its display name or its folder."""
    lowered = text.casefold()
    return (name in lowered or display_name(name).casefold() in lowered
            or f"skills/{name}" in lowered.replace("\\", "/"))


def text_key(args: dict) -> str | None:
    """The argument that holds a spawn or message tool's task text, or None if there is none to add to."""
    for key in TEXT_KEYS:
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            return key
    return None


def spawn_line(names, where) -> str:
    """The one line added to a spawn prompt. where(name) gives the path to show for a skill."""
    listed = ", ".join(f"{display_name(name)} ({where(name)})" for name in names)
    return (f"{SPAWN_MARK}, read and follow these Star Code skills, in this order: {listed}. Code Privacy, "
            "Code Bounds and Plain English apply to everything you do.")


def spawn_update(host, name, args, wanted, where):
    """Return the tool arguments with the skill line added, or None when nothing needs adding.

    wanted is the skills the task needs, in order. Only skills the text doesn't already name are added, and
    nothing is added twice: a prompt that already carries Star Code's line is left alone.
    """
    if name.casefold() not in SPAWN_TOOLS or not isinstance(args, dict):
        return None
    key = text_key(args)
    if key is None or SPAWN_MARK in args[key]:
        return None
    missing = [skill for skill in wanted if not named_in(args[key], skill)]
    if not missing:
        return None
    return dict(args, **{key: args[key].rstrip() + "\n\n" + spawn_line(missing, where)})


def spawn_skills(host, text, foundations, routed):
    """The skills a spawned agent's task needs: the task skills its text matches, after the foundations
    on apps where no hook can add them when the agent starts."""
    first = list(foundations) if host in NO_SUBAGENT_START else []
    return first + [skill for skill in routed if skill not in first]


def skills_read(name, args, commands=()):
    """Which skills a tool call reads: a SKILL.md (or its references) read by path or by a shell command,
    or the app's skill tool called by name."""
    found = set()
    lowered = name.casefold()
    if not isinstance(args, dict):
        args = {}
    if lowered in SKILL_TOOLS:
        for key in SKILL_NAME_KEYS:
            value = args.get(key)
            if isinstance(value, str) and value.strip():
                found.add(value.strip().split(":")[-1].strip("/ ").casefold())
                break
    for value in list(args.values()) + list(commands):
        if isinstance(value, str):
            found.update(match.casefold() for match in SKILL_FILE.findall(value))
    return found


def moment_skills(action, new_file=False):
    """The task skills a tool call's moment calls for, before any are taken out as already read or named."""
    if action["kind"] == "write":
        skills = ["clean-code"]
        if new_file:
            skills += ["code-structure", "code-design"]
        if action.get("content", "").count("\n") >= LONG_WRITE_LINES:
            skills.append("code-compression")
        return skills
    if action["kind"] != "shell":
        return []
    command = action.get("command", "")
    skills = []
    if TEST_COMMAND.search(command):
        skills.append("code-tester")
    if UPKEEP_COMMAND.search(command):
        skills.append("code-hygiene")
    if REVIEW_COMMAND.search(command):
        skills.append("code-requests")
    return skills


def moment_line(names, where) -> str:
    listed = ", ".join(f"{display_name(name)} ({where(name)})" for name in names)
    return (f"Star Code: this step is the kind of work these skills cover: {listed}. Read them now if you have not, "
            "and follow them for the rest of this task.")


def subagent_context(foundation_text: str, names, where) -> str:
    """What a newly started agent is told: the foundations in full, then every task skill and its file."""
    index = "\n".join(f"- {display_name(name)}: {where(name)}" for name in names)
    return (foundation_text + "\n\nYou were started by another agent. Star Code applies to you too. Before you act, "
            "read the Star Code skill for your kind of task and follow it:\n" + index + "\n")

