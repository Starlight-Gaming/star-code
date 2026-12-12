"""Render a workspace-scoped Antigravity plugin from the portable bundle."""

import json
from pathlib import Path

from adapters.common import command_steps, core_files, foundation_text, hook_command, onboarding_text, user_level


PLUGIN = ".agents/plugins/star-code"
# Antigravity loads a plugin in this folder of the home folder in every workspace.
GLOBAL_PLUGIN = ".gemini/config/plugins/star-code"


def antigravity_hooks():
    """Antigravity runs plugin hooks from the plugin root, so the script path is relative.

    SessionStart and Stop take a flat list of handlers; only tool events use matcher groups.
    """
    def entry(event, timeout=30):
        return {"type": "command", **hook_command("antigravity", event, "shared/hooks.py"), "timeout": timeout}
    return {
        "star-code": {
            "SessionStart": [entry("session-start")],
            "PreToolUse": [{"matcher": "write_file|edit_file|run_command|write_to_file|replace_file_content|multi_replace_file_content|view_file|read_file|list_dir|invoke_subagent|send_message", "hooks": [entry("pre-tool", 150)]}],
            "Stop": [entry("stop")],
        }
    }


def render(bundle: Path, *, include_onboarding: bool = True, scope: str = "project") -> dict[str, bytes]:
    """Render the workspace plugin, or with scope="global" the same plugin in ~/.gemini/config/plugins."""
    files = _render(bundle, include_onboarding)
    if scope == "project":
        return files
    if scope != "global":
        raise ValueError(f"Unknown install scope: {scope}")
    return user_level(files, set(core_files(bundle, PLUGIN)), {PLUGIN: GLOBAL_PLUGIN}, {PLUGIN: "~/" + GLOBAL_PLUGIN},
                      GLOBAL_PLUGIN, [])


def _render(bundle: Path, include_onboarding: bool) -> dict[str, bytes]:
    files = core_files(bundle, PLUGIN)
    registry = json.loads(files[f"{PLUGIN}/shared/commands.json"])
    manifest = {
        "$schema": "https://antigravity.google/schemas/v1/plugin.json",
        "name": "star-code",
        "displayName": "Star Code",
        "version": registry["version"],
        "license": "MIT",
        "description": "Plan, build, explain, and verify software within the scope you choose.",
        "suggestedPrompts": [
            "Start a project",
            "Explain the selected lines in my project.",
            "Show me which checks actually ran.",
        ],
    }
    files[f"{PLUGIN}/plugin.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    files[f"{PLUGIN}/hooks.json"] = (json.dumps(antigravity_hooks(), indent=2) + "\n").encode()
    skill_root = f"{PLUGIN}/skills"
    native_question = (
        "Call `ask_question` with a questions array containing each missing question, "
        "its options and is_multi_select. Allow multiple platforms and a single choice "
        "for experience or language guidance. If the tool is unavailable, offer the "
        "choices in chat."
    )
    rules = foundation_text(skill_root, bundle) + (
        "\n" + onboarding_text(skill_root, native_question) if include_onboarding else ""
    )
    files[f"{PLUGIN}/rules/AGENTS.md"] = rules.encode()
    routes = []
    for command, owner in registry["commands"].items():
        if owner == "quality":
            route = f"Follow the bounded coordinated workflow in `{PLUGIN}/shared/protocol.md`."
        elif owner == "status":
            route = (
                f"Use the read-only status operation in `{PLUGIN}/shared/workflow.py` "
                "for the selected project. Report missing records and unrun checks."
            )
        elif owner == "starcode-pass":
            route = (f"Follow the read-only Star Code Pass protocol in `{PLUGIN}/shared/protocol.md`. "
                     + command_steps(command, f"{PLUGIN}/starcode.py", "`ask_question`"))
        else:
            route = f"Read and follow `{PLUGIN}/skills/{owner}/SKILL.md`."
        if command == "start":
            route += " Use the first-project instructions in the startup rule to collect missing choices."
        elif command in ("privacy", "update", "upgrade", "versions"):
            route += " " + command_steps(command, f"{PLUGIN}/starcode.py", "`ask_question`")
        routes.append(f"- `{command}` — {route}")
    dispatcher = (
        "---\nname: star-code\n"
        "description: Route an explicit Star Code command to its project skill or coordinated workflow.\n"
        "---\n\n# Star Code\n\n"
        f"Apply the project's foundation rule in `{PLUGIN}/rules/AGENTS.md`. "
        "Use the first word after the skill name to select the action. Keep the "
        "remaining request, selected code, target revision and owner limits attached. "
        "If the action is missing or unknown, show the available choices.\n\n"
        + "\n".join(routes) + "\n"
    )
    files[f"{PLUGIN}/skills/star-code/SKILL.md"] = dispatcher.encode()
    return files
