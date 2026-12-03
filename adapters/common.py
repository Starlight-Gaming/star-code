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
    skill_ids = set(registry["commands"].values()) - {"quality", "status"}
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


def core_files(bundle, destination):
    """Build a working copy of the portable runtime without host integrations."""
    dest = _relative(destination)
    files = skill_files(bundle, dest / "skills")
    runtime = (
        "starcode.py",
        "shared/commands.json",
        "shared/workflow.py",
        "shared/authority.py",
        "shared/evidence.py",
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
    sources = f"`{root}/code-bounds/SKILL.md` and `{root}/plain-english/SKILL.md`"
    if bundle is None:
        return (
            f"On every project request, read and apply {sources} before planning, responding "
            "or acting. If a foundation cannot be read, tell the user and hold the work that "
            "needs it. Carry the current scope, approvals and explanation preferences forward.\n"
        )

    cli = root.parent / "starcode.py"
    sections = [
        "Apply both foundations below on every project request, including ordinary conversation "
        f"and standalone skill use. Their installed sources are {sources}. All paths in these "
        "instructions are relative to the project root.",
        "Carry the current scope, approvals and explanation preferences forward. When existing "
        "project records are relevant and local execution is available and authorized, read the "
        f"saved profile with `python3 -B {cli} --project . profile` and the workflow status with "
        f"`python3 -B {cli} --project . status` from the selected project directory. These are "
        "previews. Leave the records untouched. For a narrower approved folder, pass its "
        "project-relative path with --scope before the command. In text-only sessions, use only "
        "the profile, scope and evidence actually supplied. Request a needed playbook or hold "
        "only the work that depends on an unavailable fact.",
    ]
    for name in ("code-bounds", "plain-english"):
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
        context = (
            "Use the Cross-Code skill and the project preferences available in this session. "
            "If you have no approved project storage, use confirmed choices in this conversation "
            "and tell the person what will carry into a new chat."
        )
        save = (
            "When project-local persistence is unavailable, keep the answers in this chat. "
            "Never promise that another session will remember them."
        )
    else:
        root = _relative(skill_root)
        cli = f"python3 -B {root.parent}/starcode.py --project ."
        context = (
            f"Apply `{root}/cross-code/SKILL.md`. When local reads are available and authorized, "
            f"read this project's saved choices with `{cli} profile`. Combine them with facts "
            "already supplied and the existing project stack. A person's newest explicit choice "
            "wins over a saved one. If useful, preview missing fields and suggested choices "
            f"with `{cli} start GOAL --form`, passing known replies as flags. Pass the user's "
            "words as separate arguments. The preview supplies form data to the host."
        )
        save = (
            f"Only after permission to remember the choices in this project, run `{cli} start "
            "GOAL --platform PLATFORM --experience LEVEL --language LANGUAGE --save` with the "
            "actual goal and answered flags. Map experience to never, beginner, intermediate, "
            "experienced or undisclosed. Omit unanswered flags. Verify the saved choices with "
            f"`{cli} profile`. In a text-only session keep them in the conversation and explain "
            "the limit. A profile choice grants no authority to implement, install or publish."
        )
    control = question_tool or (
        "If this environment exposes an authorized selectable question control, call it. "
        "Use ordinary text choices if the control is unavailable."
    )
    return "\n\n".join((
        "Start a project when someone first describes something they want to build in ordinary "
        "language or selects Start a project. They do not need a command. Use their idea as "
        "the goal. A one-off explanation, repair, review or routine maintenance request goes "
        "directly to the requested work. Resume an existing project using its profile.",
        context,
        "Determine which of the three core choices are still missing: target platform, coding "
        "experience, and preferred programming language or help choosing one. Skip known "
        "answers. When choices remain, make onboarding the first visible interaction before "
        "a plan, code, edits or installation. Group only missing questions into the real "
        "selectable form where supported. Each unanswered field is one question. Provide a "
        "free-text or skip option when available. " + control + " When there is no usable "
        "control, present the same short options as text. Never draw fake buttons or print the "
        "tool call or form data as a substitute for opening a supported control. Wait for "
        "submitted answers. Dismissal and preselected defaults give no answers or consent.",
        "If the person has already said they have never coded, introduce the visible questions "
        "with this exact sentence: That's completely okay. We can do this together. Place it "
        "in the form introduction when available, or beside the form in the chat. If they "
        "choose never coded in the form, say it immediately after they submit. Explicitly "
        "apply Plain English and introduce explain using a future selection from their own "
        "project. When all choices were already supplied, skip the form and continue.",
        "Give one short recap of the confirmed choices and the next milestone. If project "
        "storage is available and saving still needs permission, offer Save in this project "
        "or Keep in this chat during that recap. Honor existing permission and an explicit "
        "skip. " + save,
    )) + "\n"
