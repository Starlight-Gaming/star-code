"""Project-scoped OpenCode v2 files rendered from the portable bundle."""

import json
from pathlib import Path

from adapters.common import core_files, foundation_text, onboarding_text


def render(bundle: Path, *, include_onboarding: bool = True) -> dict[str, bytes]:
    files = core_files(bundle, ".opencode")
    registry = json.loads((bundle / "shared/commands.json").read_text(encoding="utf-8"))
    startup = foundation_text(".opencode/skills", bundle)
    startup += (
        "\nUse the skill tool for code-privacy first, then code-bounds and plain-english before acting on ordinary "
        "requests and commands. Honor its permission result. Read the current project "
        "profile when available. A dismissed question pauses the decision it covered.\n"
    )
    onboarding = onboarding_text(
        ".opencode/skills",
        "Call the question tool with one questions array for the missing choices when "
        "the client supports the form and permits the call. Give each entry a short "
        "header, a question and labeled options. Enable multiple selections for targets "
        "when appropriate. A dismissed form leaves those choices open.",
    )
    if include_onboarding:
        startup += "\n" + onboarding
    files["AGENTS.md"] = startup.encode("utf-8")
    for command, skill in registry["commands"].items():
        if command == "quality":
            instruction = (
                "Read .opencode/shared/protocol.md. Coordinate the applicable checks "
                "under the recorded scope and report what was verified."
            )
        elif command == "status":
            instruction = (
                "Read the current project status with python3 -B .opencode/starcode.py "
                "--project . status. Report completed, current, blocked and next work. "
                "Keep this request read-only."
            )
        elif command == "starcode-pass":
            instruction = (
                "Read .opencode/shared/protocol.md for the read-only /starcode-pass workflow. "
                "Start with a lightweight inventory using python3 -B .opencode/starcode.py "
                "--project . starcode-pass --mode quick --json (selectable modes: quick, comprehensive, "
                "followup; zero edits during initial assessment). Invoke only relevant existing specialists "
                "and offer an optional staged roadmap only after reporting findings and coverage limits."
            )
        else:
            instruction = f"Use the skill tool to load {skill}. Follow it for this request."
        if command == "explain":
            instruction += (
                " Show the exact selected source (unless Code Privacy requires refusing or redacting private data) "
                "followed immediately by its Plain English explanation. Recover source text from the scoped file "
                "when a preview has shortened or numbered the lines. Keep the source untouched."
            )
        elif command == "start":
            instruction += "\n\n" + onboarding
        elif command == "privacy":
            instruction += (
                " Run python3 -B .opencode/starcode.py --project . privacy gate (read-only local check) "
                "before committing, pushing, opening PRs/issues or publishing."
            )
        elif command == "update":
            instruction += (
                " Run python3 -B .opencode/starcode.py --project . update (read-only) "
                "to show installed and latest compatible official versions and changelog."
            )
        elif command == "upgrade":
            instruction += (
                " Preview with python3 -B .opencode/starcode.py --project . upgrade first; "
                "add --apply --preview-token TOKEN only after explicit owner approval."
            )
        elif command == "versions":
            instruction += (
                " Run python3 -B .opencode/starcode.py --project . versions --form, present the "
                "compatible versions with the question tool when available (or plain-text choices), "
                "preview --select VERSION, and add --apply --preview-token TOKEN only after explicit approval."
            )
        descriptions = {
            "privacy": "Run local read-only privacy checks before committing, pushing or publishing",
            "start": "Start a project with Star Code",
            "starcode-pass": "Run a coordinated read-only project assessment (quick, comprehensive, or followup)",
            "update": "Check installed and latest compatible official Star Code versions",
            "upgrade": "Preview and install the latest compatible official Star Code release",
            "versions": "Choose a compatible official Star Code version to preview or install",
        }
        description = descriptions.get(command, f"Star Code {command}")
        template = (
            f"---\ndescription: {description}\n---\n"
            f"Apply code-privacy, code-bounds and plain-english in order. {instruction}\n\n$ARGUMENTS\n"
        )
        cmd_file = "starcode-pass.md" if command == "starcode-pass" else f"star-{command}.md"
        files[f".opencode/commands/{cmd_file}"] = template.encode("utf-8")
    return files
