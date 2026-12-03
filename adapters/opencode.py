"""Project-scoped OpenCode v2 files rendered from the portable bundle."""

import json
from pathlib import Path

from adapters.common import core_files, foundation_text, onboarding_text


def render(bundle: Path) -> dict[str, bytes]:
    files = core_files(bundle, ".opencode")
    registry = json.loads((bundle / "shared/commands.json").read_text(encoding="utf-8"))
    startup = foundation_text(".opencode/skills", bundle)
    startup += (
        "\nUse the skill tool for code-bounds and plain-english before acting on ordinary "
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
        else:
            instruction = f"Use the skill tool to load {skill}. Follow it for this request."
        if command == "explain":
            instruction += (
                " Show the exact selected source followed immediately by its Plain English "
                "explanation. Recover source text from the scoped file when a preview "
                "has shortened or numbered the lines. Keep the source untouched."
            )
        elif command == "start":
            instruction += "\n\n" + onboarding
        description = "Start a project with Star Code" if command == "start" else f"Star Code {command}"
        template = (
            f"---\ndescription: {description}\n---\n"
            f"Apply code-bounds and plain-english. {instruction}\n\n$ARGUMENTS\n"
        )
        files[f".opencode/commands/star-{command}.md"] = template.encode("utf-8")
    return files
