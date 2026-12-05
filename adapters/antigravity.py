"""Render a workspace-scoped Antigravity plugin from the portable bundle."""

import json
from pathlib import Path

from adapters.common import core_files, foundation_text, onboarding_text


PLUGIN = ".agents/plugins/star-code"


def render(bundle: Path, *, include_onboarding: bool = True) -> dict[str, bytes]:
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
            route = (
                f"Follow the read-only Star Code Pass protocol in `{PLUGIN}/shared/protocol.md` and start "
                f"with a lightweight inventory via `python3 -B {PLUGIN}/starcode.py --project . starcode-pass --mode quick --json` "
                "(selectable modes: `quick`, `comprehensive`, `followup`; zero writes during initial assessment)."
            )
        else:
            route = f"Read and follow `{PLUGIN}/skills/{owner}/SKILL.md`."
        if command == "start":
            route += " Use the first-project instructions in the startup rule to collect missing choices."
        elif command == "privacy":
            route += (
                f" Run `python3 -B {PLUGIN}/starcode.py --project . privacy gate` (read-only local check) "
                "before committing, pushing, opening PRs/issues or publishing."
            )
        elif command == "update":
            route += (
                f" Run `python3 -B {PLUGIN}/starcode.py --project . update` (read-only) "
                "to show installed and latest compatible official versions and changelog."
            )
        elif command == "upgrade":
            route += (
                f" Run `python3 -B {PLUGIN}/starcode.py --project . upgrade` to preview first; "
                "re-run with `--apply --preview-token TOKEN` only after explicit owner approval."
            )
        elif command == "versions":
            route += (
                f" Run `python3 -B {PLUGIN}/starcode.py --project . versions --form`, present choices "
                "via `ask_question` (or plain-text options if unavailable), preview `--select VERSION`, "
                "and add `--apply --preview-token TOKEN` only after explicit owner approval."
            )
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
