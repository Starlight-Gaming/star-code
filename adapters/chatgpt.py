"""Render a project marketplace and ordinary-request guidance for the desktop app."""

import json
from pathlib import Path

from adapters.common import core_files, foundation_text, onboarding_text


PLUGIN = "plugins/star-code"
CATALOG = ".agents/plugins/marketplace.json"


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def render(bundle: Path, *, include_onboarding: bool = True) -> dict[str, bytes]:
    files = core_files(bundle, PLUGIN)
    registry = json.loads(files[f"{PLUGIN}/shared/commands.json"])
    manifest_path = bundle / "plugin.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ValueError("Missing regular plugin.json in the canonical bundle")
    manifest = json.loads(manifest_path.read_bytes())
    if manifest["name"] != "star-code" or manifest["version"] != registry["version"]:
        raise ValueError("Plugin identity differs from the command registry")
    manifest["extensions"] = {
        "com.openai": {
            "onboardingSkill": "./skills/cross-code/SKILL.md",
            "interface": {
                "displayName": "Star Code",
                "category": "Developer Tools",
                "defaultPrompt": ["Start a project with Star Code."],
            },
        }
    }
    files[f"{PLUGIN}/plugin.json"] = json_bytes(manifest)
    files[CATALOG] = json_bytes({
        "name": "star-code-local",
        "interface": {"displayName": "Star Code"},
        "plugins": [{
            "name": manifest["name"],
            "source": {"source": "local", "path": f"./{PLUGIN}"},
            "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
            "category": "Developer Tools",
        }],
    })

    routes = []
    for command, owner in registry["commands"].items():
        if owner in {"status", "quality", "starcode-pass"}:
            target = f"{PLUGIN}/shared/protocol.md"
        else:
            target = f"{PLUGIN}/skills/{owner}/SKILL.md"
        routes.append(f"- `Star Code {command}` → `{target}`")
    onboarding_block = (
        "\n" + onboarding_text(
            f"{PLUGIN}/skills",
            "Call request_user_input_async when the session exposes it. Otherwise call "
            "request_user_input if the active mode supports it. Group the missing choices "
            "in one form using the tool's supported question and option fields. Wait for "
            "the user's submitted answers, including after an asynchronous call.",
        )
        if include_onboarding else ""
    )
    instructions = (
        "# Star Code project instructions\n\n"
        + foundation_text(f"{PLUGIN}/skills", bundle)
        + onboarding_block
        + "\nWhen the user names a Star Code command, read its instructions below. "
        "Use the project profile for known answers. A request for explain is read-only. "
        "Run any local helper from the selected project only "
        "when its action and effects are covered.\n\n"
        + "\n".join(routes)
        + "\n"
    )
    files["AGENTS.md"] = instructions.encode("utf-8")
    return files
