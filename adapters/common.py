"""Project-relative resources shared by the optional integration adapters."""

import json
from pathlib import Path, PurePosixPath
import re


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
        "shared/releases.py",
        "shared/scope.schema.json",
        "shared/evidence.schema.json",
        "shared/handoff.schema.json",
        "shared/protocol.md",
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
    sections = [
        f"Apply all three foundations below in order on every project request—starting with Code Privacy "
        f"(sources: {sources}; paths project-relative). "
        f"Carry current privacy policy, scope, approvals and preferences forward. When relevant and authorized, inspect saved state read-only with "
        f"`python3 -B {cli} --project . profile`, `python3 -B {cli} --project . status`, and `python3 -B {cli} --project . privacy gate` "
        "(pass `--scope SUBDIR` for a narrower folder). "
        "In text-only sessions, use only supplied facts and hold work that needs missing inputs.",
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
        cli = f"python3 -B {root.parent}/starcode.py --project ."
        context = (
            f"Read `{root}/cross-code/SKILL.md` for new projects, check `{cli} profile` read-only, "
            f"and preview missing choices with `{cli} start GOAL --form` if useful."
        )
        save = (
            f"Only after permission to remember choices, run `{cli} start GOAL --platform PLATFORM "
            f"--experience LEVEL --language LANGUAGE --save` (omitting unanswered flags) and verify with `{cli} profile`."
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
        "Then keep Plain English active, introduce explain on their own code, recap confirmed choices, and ask before saving. "
        + save,
    )) + "\n"
