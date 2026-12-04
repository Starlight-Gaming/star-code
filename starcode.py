"""Portable project interface for Star Code."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys

BUNDLE = Path(__file__).resolve().parent
FOUNDATIONS = ("code-bounds", "plain-english")
EXPERIENCE = ("never", "beginner", "intermediate", "experienced", "undisclosed")
PROFILE_ID = 0x53545046
QUESTIONS = {
    "platform": ("Where would you like your project to run?", ["Web", "Desktop", "Phone", "Several platforms", "Unsure"]),
    "experience": ("How much experience do you have with coding?", ["Never coded", "Beginner", "Intermediate", "Experienced", "Prefer not to say"]),
    "language": ("Do you have a programming language in mind, or would you like help choosing one?", ["Choose a language", "Recommend one", "Decide later"]),
}
MANIFESTS = {
    "Cargo.toml": "Rust",
    "go.mod": "Go",
    "pyproject.toml": "Python",
    "requirements.txt": "Python",
    "setup.py": "Python",
    "Package.swift": "Swift",
    "tsconfig.json": "TypeScript",
    "package.json": "JavaScript tooling",
    "build.gradle.kts": "a build configured with Kotlin",
    "build.gradle": "a Gradle build",
    "pom.xml": "Java (Maven)",
    "CMakeLists.txt": "C/C++ (CMake)",
    "meson.build": "C/C++ (Meson)",
    "Makefile": "a Make-based build",
    "Gemfile": "Ruby",
    "composer.json": "PHP",
}
PRIVATE_FILENAMES = frozenset({".npmrc", ".pypirc", ".netrc", "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"})
PRIVATE_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx", ".kdbx"})
INLINE_SECRET = re.compile(
    rb"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16}"
    rb"|sk-[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9-]{15,})\b"
)
SHORTCUT_PATTERN = re.compile(r"(?:#|//|/\*)\s*(shortcut|ponytail)\s*:\s*(.+?)(?:\*/)?\s*$", re.I)
SKIP_AUDIT_DIRS = frozenset({".git", ".star-code", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", "target"})
LANGUAGE_OPTIONS = {
    "web": (
        "JavaScript can build an interactive page that runs in a browser. It is a good first choice for a web interface.",
        "Python can handle work on a server. A browser interface still needs web code.",
    ),
    "swift": (
        "Swift can build a native desktop or phone interface for this platform. Start here if that is your main audience.",
        "A web interface can reach more devices. Some device features will require extra work.",
    ),
    "android": (
        "Kotlin can build a native Android app and use phone features directly. This is a practical choice for an Android-first app.",
        "A web interface can reach several phone platforms, with fewer options for some device features.",
    ),
    "windows": (
        "C# is a practical choice for a Windows desktop interface. Packaging for other systems needs separate planning.",
        "Python works well for a small tool. A full desktop interface usually needs a separate interface library.",
    ),
    "general": (
        "Python is a practical starting point for scripts and small tools. Shipping a desktop interface takes extra setup.",
        "Go can make a small tool easy to distribute as one program. Its interface options depend on where the program will run.",
    ),
}


def command_registry():
    return json.loads((BUNDLE / "shared" / "commands.json").read_text(encoding="utf-8"))["commands"]


def safe_path(root, relative):
    path = Path(relative)
    if path.anchor or ".." in path.parts:
        raise ValueError("Use a project-relative path inside the selected scope.")
    current = root
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("This path contains a symbolic link. Select a file inside the approved project.")
    return current


def project_root(value):
    root = Path(os.path.abspath(value))
    safe_path(Path(root.anchor), root.relative_to(root.anchor))
    if not root.is_dir():
        raise ValueError("Choose an existing project directory.")
    return root


def profile_snapshot(project, changes=None, inferred=None):
    folder = safe_path(project, ".star-code")
    db = safe_path(project, ".star-code/profile.sqlite3")
    existed = db.exists()
    for suffix in ("", "-journal", "-wal", "-shm"):
        path = safe_path(project, ".star-code/profile.sqlite3" + suffix)
        if path.exists():
            if not path.is_file() or path.stat().st_nlink != 1:
                raise ValueError("The profile and its transaction files must belong only to this project.")
            if suffix:
                if suffix != "-journal" or not existed:
                    raise ValueError("An unexpected transaction file is present. Existing project files were preserved.")
                with path.open("rb") as journal:
                    if journal.read(8) != bytes.fromhex("d9d505f920a163d7"):
                        raise ValueError("The profile has a busy or unfamiliar transaction file. Retry after any active save finishes.")
    if changes is None and not existed:
        return {}
    if changes is not None:
        folder.mkdir(mode=0o700, exist_ok=True)
    mode = "ro" if changes is None else "rwc"
    connection = sqlite3.connect(db.as_uri() + "?mode=" + mode, uri=True)
    try:
        with connection:
            connection.execute("PRAGMA trusted_schema=OFF")
            connection.execute("PRAGMA temp_store=MEMORY")
            if changes is not None:
                connection.execute("BEGIN IMMEDIATE")
            identity = connection.execute("PRAGMA application_id").fetchone()[0]
            if identity == 0 and changes is not None and not existed:
                if connection.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                    raise ValueError("The selected profile file already belongs to another application.")
                connection.execute("CREATE TABLE choices (field TEXT PRIMARY KEY, value TEXT NOT NULL)")
                connection.execute(f"PRAGMA application_id={PROFILE_ID}")
            elif identity != PROFILE_ID:
                raise ValueError("The profile file has an unfamiliar format. Existing data was preserved.")
            if changes is not None:
                connection.executemany("INSERT OR REPLACE INTO choices VALUES (?, ?)", (inferred or {}).items())
                connection.executemany("INSERT OR REPLACE INTO choices VALUES (?, ?)", changes.items())
            return dict(connection.execute("SELECT field, value FROM choices"))
    finally:
        connection.close()


def existing_stack(root):
    found = []
    for filename, description in MANIFESTS.items():
        candidate = root / filename
        if not candidate.is_symlink() and candidate.is_file() and description not in found:
            found.append(description)
    try:
        entries = sorted(root.iterdir(), key=lambda p: p.name)
    except OSError:
        entries = []
    for entry in entries:
        if not entry.is_symlink() and entry.is_file() and entry.suffix.lower() in {".csproj", ".sln"}:
            if "C# (.NET)" not in found:
                found.append("C# (.NET)")
            break
    return found


def supplied_answers(args):
    answers = {}
    for key in ("goal", "platform", "experience", "language", "detail"):
        value = getattr(args, key)
        if value is not None:
            if not value.strip():
                raise ValueError("An answer is blank. Omit it or provide the intended choice.")
            answers[key] = value.strip()
    return answers


def introduces_project(request):
    """Recognize common first-idea openings. The host can supply a semantic intent."""
    if not request:
        return False
    text = request.casefold().replace("’", "'")
    ongoing = r"\b(?:explain|fix|debug|repair|review|refactor|test|summarize|document|inspect|compile|rebuild)\b"
    opening = (
        r"\b(?:i(?:'d| would) (?:like|love) to|i (?:want|plan|hope) to|"
        r"(?:can (?:we|you) |please )?help me|let's|(?:can|could|would) (?:we|you)) "
        r"(?:make|create|start|develop|build|design) (?:me |us )?(?:an? |my |our |something )"
        r"|(?:^|[.!?]\s*)(?:please )?(?:build|create|design|make) (?:me |us )?(?:an? |my first |something )"
        r"|\b(?:i have (?:an?|this) (?:project )?idea for|(?:my|our) (?:first|new) project is)\b"
        r"|\b(?:i want|i need|i(?:'d| would) (?:love|like)) (?:an? |my own )(?:[\w-]+ ){0,3}"
        r"(?:app|game|website|tracker|tool|project|journal|planner|organizer)\b"
    )
    match = re.search(opening, text)
    if not match or re.search(ongoing, text[:match.start()]):
        return False
    phrase = text[match.start():].split(".", 1)[0]
    if re.search(r"\b(?:for|in|to) (?:this|the|my|our|an?) (?:existing )?(?:app|repo|project|codebase|site|library)\b", phrase):
        return False
    return not re.search(r"\b(?:build|create) (?:(?:my|our|the|this) (?:project|codebase|repo|release)\b|(?:an? )?(?:release build|test|patch|binary|documentation|pull request|commit)\b)", phrase)


def declines_onboarding(request):
    return bool(request and re.search(
        r"\b(?:skip|omit|bypass|without|no) (?:the )?(?:onboarding|setup questions|intro(?:ductory)? questions)\b"
        r"|\b(?:don['’]t|do not) (?:start onboarding|ask (?:me )?(?:the |any )?(?:setup |onboarding )?questions)\b",
        request, re.I))


def infer_choices(goal):
    choices = {}
    if re.search(r"\bi(?:['’]ve| have) never (?:coded|programmed|written (?:any )?code)\b|\bi have no (?:coding|programming) experience\b", goal, re.I):
        choices["experience"] = "never"
    else:
        level = re.search(r"\bi(?:['’]m| am) (?:an? )?(beginner|intermediate|experienced)\b", goal, re.I)
        if level:
            choices["experience"] = level.group(1).lower()
    if re.search(r"\b(?:help (?:me )?(?:choose|choosing|pick)|recommend) (?:an? |the )?(?:programming )?language\b", goal, re.I):
        choices["language"] = "recommend"
    for sentence in re.split(r"[.;!?]", goal):
        platform = re.search(r"\b(?:web app|website|web page|browser (?:app|game|puzzle|tool))\b", sentence, re.I)
        negative = r"\b(?:avoid|without|except|instead of|rather than|not|don['’]t)\b"
        if platform and not re.search(negative, sentence[:platform.start()], re.I):
            choices["platform"] = "web"
        device = re.search(r"\b(Windows|Linux|macOS|iOS|Android|iPhone|iPad|desktop|mobile) (?:app|application|game|tool)\b", sentence, re.I)
        if device and not re.search(negative, sentence[:device.start()], re.I):
            choices["platform"] = device.group(1)
        target = re.search(r"\b(?:for|on|run on) (?:my |an? )?(Windows|Linux|macOS|iOS|Android|iPhone|iPad|desktop|phone|mobile|the web|the browser)\b", sentence, re.I)
        if target and not re.search(negative, sentence[:target.start()], re.I):
            value = target.group(1)
            choices["platform"] = "web" if value.casefold() in {"the web", "the browser"} else value
        named = re.search(
            r"\b(?:using|written in|want to use|like to use|prefer to use|prefer)\s+(JavaScript|TypeScript|Python|Rust|Go|Swift|Kotlin|C\+\+|C#)(?![\w+])",
            sentence, re.I,
        )
        if (named and not re.search(negative, sentence[:named.start()], re.I)
                and not re.search(r"\bor\b", sentence[named.end():], re.I)):
            choices["language"] = named.group(1)
    return choices


def language_options(platform):
    platform = platform.lower()
    if re.search(r"\b(web|website|browser)\b", platform):
        return LANGUAGE_OPTIONS["web"]
    if re.search(r"\b(ios|macos|iphone|ipad|mac)\b", platform):
        return LANGUAGE_OPTIONS["swift"]
    if "android" in platform:
        return LANGUAGE_OPTIONS["android"]
    if "windows" in platform:
        return LANGUAGE_OPTIONS["windows"]
    return LANGUAGE_OPTIONS["general"]


def detail(profile):
    if profile.get("detail"):
        return profile["detail"]
    if profile.get("experience") in {"never", "beginner"}:
        return "beginner-friendly, with one clear step at a time"
    return "plain language, with exact technical detail when it helps"


def onboarding(scope, changes, save=False, form=False, reuse_goal=False):
    if save and not changes:
        raise ValueError("To save a profile, supply at least one project choice.")
    inferred = infer_choices(changes.get("goal", ""))
    known = profile_snapshot(scope, changes if save else None, inferred)
    profile = {**known, **inferred, **changes}
    if reuse_goal and known.get("goal"):
        profile["goal"] = known["goal"]
    stack = existing_stack(scope)
    questions = [{"field": field, "prompt": question, "options": options}
                 for field, (question, options) in QUESTIONS.items()
                 if field not in profile and not (field == "language" and stack)]
    welcome = ""
    if profile.get("experience") == "never" and ("experience" in changes or "experience" in inferred):
        welcome = "That's completely okay. We can do this together."
    if form:
        print(json.dumps({"profile": profile, "questions": questions, "foundations": list(FOUNDATIONS),
                          "welcome": welcome, "detail": detail(profile), "existing_stack": stack,
                          "saved": save}, ensure_ascii=False))
        return
    if reuse_goal and known.get("goal") and all(key in known or (key == "language" and stack) for key in QUESTIONS):
        return profile
    print("Welcome to Star Code! Cross-Code is helping you get started.")
    print("Code Bounds and Plain English are active.")
    if profile.get("goal"):
        print("Your project goal:", profile["goal"])
    if reuse_goal and changes.get("goal") and changes["goal"] != profile.get("goal"):
        print("Your current request:", changes["goal"])
    if welcome:
        print(welcome)
    print("Plain English is active. I'll use " + detail(profile) + ".")
    if profile.get("experience") in {"never", "beginner"}:
        print("Select a few lines in your own project and ask /explain to see what they do and why they matter.")
    if stack:
        print("Existing project files point to " + ", ".join(stack) + ". Confirm the current stack before suggesting a change.")
    for question in questions:
        print(question["prompt"])
        print("  " + " · ".join(question["options"]))
    for field in QUESTIONS:
        if field in profile:
            print(field.capitalize() + ": " + profile[field])
    if profile.get("language", "").lower() in {"recommend", "not sure", "help"} and profile.get("platform"):
        if stack:
            print("Start with the working stack to keep existing code and deployment options useful.")
        else:
            for option in language_options(profile["platform"]):
                print("  " + option)
    answers = len(QUESTIONS) - len(questions)
    print(f"Completed · {answers} of 3 project choices are available.")
    if questions:
        print("Now · Choose what fits your idea.")
    else:
        print("Now · Your project choices are ready to guide the first step.")
    print("Next · Define one small result together and how you'll know it works.")
    if save:
        print("Your choices were saved. You can change any of them with start and --save.")
    elif changes:
        print("This is a preview. Add --save when you want to keep these choices.")


def source_selection(scope, name, first, last):
    if first < 1 or last < first:
        raise ValueError("Choose a range starting at line 1 or later, with the last line at or after the first.")
    path = safe_path(scope, name)
    lowered = path.name.lower()
    if (lowered == ".env"
            or (lowered.startswith(".env.") and path.suffix.lower() not in {".example", ".sample", ".template"})
            or lowered in PRIVATE_FILENAMES
            or path.suffix.lower() in PRIVATE_SUFFIXES):
        raise ValueError("This file may contain private configuration or credentials. Select source code that is safe to display.")
    if not path.is_file():
        raise ValueError("Choose an existing regular source file in this scope.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        file_info = os.fstat(source.fileno())
        if not stat.S_ISREG(file_info.st_mode) or file_info.st_nlink != 1:
            raise ValueError("Choose a regular source file with a single project location.")
        selected = []
        in_key = False
        for number, line in enumerate(source, 1):
            if re.search(rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----", line):
                in_key = True
            if number >= first:
                if in_key:
                    raise ValueError("This selection includes private key material. Select a different source range.")
                if INLINE_SECRET.search(line):
                    raise ValueError("This selection appears to include an API token or credential. Select a safe smaller range.")
                selected.append(line)
            if number == last:
                break
            if re.search(rb"-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----", line):
                in_key = False
        if len(selected) != last - first + 1:
            raise ValueError("The selected range extends beyond the source file.")
    data = b"".join(selected)
    if b"\x00" in data:
        raise ValueError("Select text source rather than binary data.")
    data.decode("utf-8")
    return data


def explain(scope, args):
    data = source_selection(scope, args.file, args.first, args.last)
    prose = args.explanation
    if prose is not None and not prose.strip():
        raise ValueError("The supplied explanation is empty.")
    if prose is None:
        prose = ("Host instruction: Explain these exact lines in everyday language here. "
                 "Tell the person what the code does, why it exists, and what it contributes to their own project. "
                 "Read only approved context for the last two points. Identify anything the source leaves uncertain.")
    output = sys.stdout.buffer
    output.write(data)
    if not data.endswith(b"\n"):
        output.write(b"\n")
    output.write(prose.encode("utf-8") + b"\n")


def skill_body(identifier):
    path = BUNDLE / "skills" / identifier / "SKILL.md"
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---\n") or "\n---\n" not in text[4:]:
        raise ValueError(f"The packaged skill {identifier} has invalid front matter.")
    body = text.split("\n---\n", 1)[1].strip()
    return f"Skill source: skills/{identifier}/SKILL.md. Resolve references from this skill folder.\n{body}"


def route(project, command, registry, args, profile=None):
    if profile is None:
        profile = profile_snapshot(project)
        if command == "ask" and args.request:
            profile.update(infer_choices(args.request))
    print("Code Bounds and Plain English are active.")
    print("Explanation preference: " + detail(profile) + ".")
    if profile.get("goal"):
        print("Project goal: " + profile["goal"])
    for field in ("platform", "language"):
        if profile.get(field):
            print(field.capitalize() + ": " + profile[field])
    print(f"Workspace scope: {args.scope}. Requested mode: {args.mode}.")
    if args.revision:
        print("Source identity supplied by the requester: " + args.revision)
    if args.constraint:
        print("Constraints: " + " | ".join(args.constraint))
    if args.output:
        print("Allowed outputs: " + " | ".join(args.output))
    if args.request:
        print("Project request: " + args.request)
    print("The person and the host control permissions. These instructions authorize no changes.")
    for skill in FOUNDATIONS:
        print("\n" + skill_body(skill))
    if command == "quality":
        print("\n" + (BUNDLE / "shared" / "protocol.md").read_text(encoding="utf-8").strip())
    elif command != "ask" and registry[command] not in FOUNDATIONS:
        print("\n" + skill_body(registry[command]))
    elif command == "ask":
        print("\nApply these two foundations to the request. Read the relevant specialist skill when its work is needed.")


def _workflow_run(scope, command, payload=None):
    sys.path.insert(0, str(BUNDLE))
    from shared.workflow import run
    return run(scope, command, payload)


def run_workflow_cli(scope, args):
    action = args.wf_action
    if action in {"status", "morning"}:
        result = _workflow_run(scope, action)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    if action == "init":
        payload = {
            "run_id": args.run_id,
            "target": args.target,
            "revision": args.revision,
            "source_owner": args.source_owner,
        }
        print(json.dumps(_workflow_run(scope, "init", payload), indent=2, ensure_ascii=False))
        return 0
    if action == "handoff":
        payload = {"skill": args.skill, "next_owner": args.next_owner}
        print(json.dumps(_workflow_run(scope, "handoff", payload), indent=2, ensure_ascii=False))
        return 0
    snap = _workflow_run(scope, "status")
    seq = snap["sequence"]
    rev = args.rev or snap["revision"]
    gen = args.generation if getattr(args, "generation", None) is not None else (
        snap["approval"]["generation"] if snap["approval"] else 0
    )
    if action == "admit":
        payload = {
            "run_id": snap["run_id"],
            "target": snap["target"],
            "revision": rev,
            "generation": gen,
            "instruction": args.instruction,
            "task": args.task,
            "owner": args.owner,
            "action": args.op,
            "path": args.path,
            "controls": args.controls,
            "contained": args.contained,
            "unattended": args.unattended,
            "supervised": args.supervised,
            "sensitive": args.sensitive,
            "satisfied": args.satisfied or [],
        }
        result = _workflow_run(scope, "admit", payload)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 3 if result["decision"] == "held" else 0
    if action == "grant":
        payload = {
            "kind": "grant",
            "expected_sequence": seq,
            "target": snap["target"],
            "revision": rev,
            "generation": gen,
            "source": "owner",
            "decision": args.decision,
            "instruction": args.instruction,
            "tasks": args.task,
            "roots": args.root,
            "actions": args.op,
            "exclude": args.exclude or [],
            "conditions": args.condition or [],
            "sensitive": args.sensitive or [],
            "unattended": args.unattended,
        }
        if args.until is not None:
            payload["until"] = args.until
    elif action == "task":
        payload = {
            "kind": "task",
            "expected_sequence": seq,
            "generation": gen,
            "id": args.id,
            "owner": args.owner,
            "roots": args.root,
            "actions": args.op,
            "depends": args.depends or [],
        }
    elif action == "finish":
        payload = {
            "kind": "finish",
            "expected_sequence": seq,
            "generation": gen,
            "revision": rev,
            "task": args.task,
            "owner": args.owner,
        }
    elif action in {"pause", "resume", "revoke"}:
        payload = {
            "kind": action,
            "expected_sequence": seq,
            "generation": gen,
            "source": "owner",
            "decision": args.decision,
        }
        if args.task:
            payload["task"] = args.task
    elif action == "criterion":
        payload = {
            "kind": "criterion",
            "expected_sequence": seq,
            "revision": rev,
            "id": args.id,
            "expectation": args.expectation,
            "method": args.method,
            "owner": args.owner,
            "paths": args.path or [],
        }
    elif action == "check":
        payload = {
            "kind": "check",
            "expected_sequence": seq,
            "revision": rev,
            "id": args.id,
            "criterion": args.criterion,
            "source": args.source,
            "outcome": args.outcome,
            "observer": args.observer,
            "procedure": args.procedure,
            "observation": args.observation,
            "limits": args.limit or [],
        }
        if args.exit_code is not None:
            payload["exit_code"] = args.exit_code
        if args.artifact:
            payload["artifact"] = args.artifact
        if args.resolves:
            payload["resolves"] = args.resolves
    elif action == "finding":
        payload = {
            "kind": "finding",
            "expected_sequence": seq,
            "revision": rev,
            "cause": args.cause,
            "report": args.report,
            "owner": args.owner,
            "expected": args.expected,
            "observed": args.observed,
            "impact": args.impact,
            "severity": args.severity,
            "confidence": args.confidence,
            "paths": args.path,
            "criterion": args.criterion,
            "source": args.source,
            "observer": args.observer,
        }
        if args.artifact:
            payload["artifact"] = args.artifact
    elif action == "disposition":
        payload = {
            "kind": "disposition",
            "expected_sequence": seq,
            "revision": rev,
            "cause": args.cause,
            "status": args.status,
            "reason": args.reason,
            "reviewer": args.reviewer,
        }
        if args.check:
            payload["check"] = args.check
    elif action == "revision":
        payload = {
            "kind": "revision",
            "expected_sequence": seq,
            "revision": rev,
            "next_revision": args.next_revision,
            "source_owner": args.source_owner,
            "changed_paths": args.changed_path or [],
        }
        if args.complete_changes:
            payload["complete_changes"] = True
    elif action == "signoff":
        reviewed = args.reviewed or sorted(snap["requirements"].keys())
        payload = {
            "kind": "signoff",
            "expected_sequence": seq,
            "revision": rev,
            "reviewer": args.reviewer,
            "reviewed": reviewed,
            "statement": args.statement,
        }
    else:
        raise ValueError(f"Unknown workflow action: {action}")
    print(json.dumps(_workflow_run(scope, "apply", payload), indent=2, ensure_ascii=False))
    return 0


def audit_instructions(scope):
    """Read-only footprint and conflict check over project instruction files."""
    candidates = [
        "AGENTS.md", "CLAUDE.md", "GEMINI.md", ".opencode/AGENTS.md",
    ]
    found = []
    for rel in candidates:
        path = safe_path(scope, rel)
        if not path.is_symlink() and path.is_file():
            found.append(path)
    for pattern in (".claude/rules/*.md", ".agents/plugins/*/rules/*.md"):
        for match in sorted(scope.glob(pattern)):
            rel = match.relative_to(scope).as_posix()
            checked = safe_path(scope, rel)
            if checked.is_file() and checked not in found:
                found.append(checked)
    files = []
    seen_paragraphs = {}
    duplicates = []
    broken_links = []
    total_bytes = 0
    for path in found:
        rel = path.relative_to(scope).as_posix()
        data = path.read_bytes()
        text = data.decode("utf-8", errors="replace")
        total_bytes += len(data)
        files.append({"path": rel, "bytes": len(data), "lines": text.count("\n") + (1 if text else 0)})
        for block in re.split(r"\n\s*\n", text):
            cleaned = " ".join(block.split())
            if len(cleaned) >= 80:
                prior = seen_paragraphs.get(cleaned)
                if prior is not None and prior != rel:
                    duplicates.append({"first": prior, "duplicate": rel, "excerpt": cleaned[:100]})
                else:
                    seen_paragraphs[cleaned] = rel
        for link in re.findall(r"\]\(([^)#\s]+)\)", text):
            if "://" in link or link.startswith(("mailto:", "#")):
                continue
            try:
                rel_base = Path(rel).parent
                rel_target = Path(link) if link.startswith(".") else (rel_base / link)
                checked_target = safe_path(scope, rel_target.as_posix())
                if not checked_target.exists():
                    broken_links.append({"file": rel, "reference": link})
            except ValueError:
                broken_links.append({"file": rel, "reference": link})
    return {
        "mode": "read-only",
        "files": files,
        "total_bytes": total_bytes,
        "competing_files": len(files) > 1,
        "duplicate_paragraphs": duplicates,
        "broken_references": broken_links,
    }


def audit_shortcuts(scope):
    """Read-only inventory of inline shortcut: debt markers inside the approved scope."""
    entries = []
    no_trigger = 0
    for folder, dirs, filenames in os.walk(scope):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_AUDIT_DIRS and not (Path(folder) / d).is_symlink())
        for filename in sorted(filenames):
            path = Path(folder) / filename
            if path.is_symlink() or not path.is_file():
                continue
            try:
                raw = path.read_bytes()
            except OSError:
                continue
            if len(raw) > 512 * 1024 or b"\x00" in raw:
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            rel = path.relative_to(scope).as_posix()
            for lineno, line in enumerate(text.splitlines(), 1):
                match = SHORTCUT_PATTERN.search(line)
                if not match:
                    continue
                body = match.group(2).strip()
                parts = [p.strip() for p in body.split(",", 1)]
                has_trigger = len(parts) == 2 and bool(parts[1])
                if not has_trigger:
                    no_trigger += 1
                entries.append({
                    "file": rel,
                    "line": lineno,
                    "marker": match.group(1).lower(),
                    "limit": parts[0],
                    "upgrade_trigger": parts[1] if has_trigger else None,
                    "status": "ok" if has_trigger else "no-trigger",
                })
    return {
        "mode": "read-only",
        "count": len(entries),
        "no_trigger": no_trigger,
        "entries": entries,
    }


def _add_workflow_parser(sub):
    wf = sub.add_parser("workflow", help="ergonomic wrapper over shared/workflow.py with auto-sequence handling")
    wsub = wf.add_subparsers(dest="wf_action", required=True)
    wsub.add_parser("status")
    wsub.add_parser("morning")
    p_init = wsub.add_parser("init")
    p_init.add_argument("--run-id", required=True)
    p_init.add_argument("--target", required=True)
    p_init.add_argument("--revision", required=True)
    p_init.add_argument("--source-owner", required=True)
    p_hand = wsub.add_parser("handoff")
    p_hand.add_argument("--skill", required=True)
    p_hand.add_argument("--next-owner", required=True)

    p_grant = wsub.add_parser("grant")
    p_grant.add_argument("--decision", required=True)
    p_grant.add_argument("--instruction", required=True)
    p_grant.add_argument("--task", action="append", required=True)
    p_grant.add_argument("--root", action="append", required=True)
    p_grant.add_argument("--action", dest="op", action="append", required=True)
    p_grant.add_argument("--exclude", action="append")
    p_grant.add_argument("--condition", action="append")
    p_grant.add_argument("--sensitive", action="append")
    p_grant.add_argument("--unattended", action="store_true")
    p_grant.add_argument("--until")
    p_grant.add_argument("--rev")
    p_grant.add_argument("--generation", type=int)

    p_task = wsub.add_parser("task")
    p_task.add_argument("--id", required=True)
    p_task.add_argument("--owner", required=True)
    p_task.add_argument("--root", action="append", required=True)
    p_task.add_argument("--action", dest="op", action="append", required=True)
    p_task.add_argument("--depends", action="append")
    p_task.add_argument("--rev")
    p_task.add_argument("--generation", type=int)

    p_admit = wsub.add_parser("admit")
    p_admit.add_argument("--instruction", required=True)
    p_admit.add_argument("--task", required=True)
    p_admit.add_argument("--owner", required=True)
    p_admit.add_argument("--action", dest="op", required=True)
    p_admit.add_argument("--path", required=True)
    p_admit.add_argument("--controls", action="store_true")
    p_admit.add_argument("--contained", action="store_true")
    p_admit.add_argument("--unattended", action="store_true")
    p_admit.add_argument("--supervised", action="store_true")
    p_admit.add_argument("--sensitive", action="store_true")
    p_admit.add_argument("--satisfied", action="append")
    p_admit.add_argument("--rev")
    p_admit.add_argument("--generation", type=int)

    p_fin = wsub.add_parser("finish")
    p_fin.add_argument("--task", required=True)
    p_fin.add_argument("--owner", required=True)
    p_fin.add_argument("--rev")
    p_fin.add_argument("--generation", type=int)

    for name in ("pause", "resume", "revoke"):
        pt = wsub.add_parser(name)
        pt.add_argument("--decision", required=True)
        pt.add_argument("--task")
        pt.add_argument("--rev")
        pt.add_argument("--generation", type=int)

    p_crit = wsub.add_parser("criterion")
    p_crit.add_argument("--id", required=True)
    p_crit.add_argument("--expectation", required=True)
    p_crit.add_argument("--method", choices=("executed", "static"), required=True)
    p_crit.add_argument("--owner", required=True)
    p_crit.add_argument("--path", action="append")
    p_crit.add_argument("--rev")

    p_chk = wsub.add_parser("check")
    p_chk.add_argument("--id", required=True)
    p_chk.add_argument("--criterion", required=True)
    p_chk.add_argument("--source", choices=("executed", "static", "reported"), required=True)
    p_chk.add_argument("--outcome", choices=("passed", "failed", "skipped", "expected-failure", "blocked"), required=True)
    p_chk.add_argument("--observer", required=True)
    p_chk.add_argument("--procedure", required=True)
    p_chk.add_argument("--observation", required=True)
    p_chk.add_argument("--limit", action="append")
    p_chk.add_argument("--exit-code", type=int)
    p_chk.add_argument("--artifact")
    p_chk.add_argument("--resolves", action="append")
    p_chk.add_argument("--rev")

    p_find = wsub.add_parser("finding")
    p_find.add_argument("--cause", required=True)
    p_find.add_argument("--report", required=True)
    p_find.add_argument("--owner", required=True)
    p_find.add_argument("--expected", required=True)
    p_find.add_argument("--observed", required=True)
    p_find.add_argument("--impact", required=True)
    p_find.add_argument("--severity", choices=("low", "moderate", "high", "critical"), required=True)
    p_find.add_argument("--confidence", choices=("low", "medium", "high"), required=True)
    p_find.add_argument("--path", action="append", required=True)
    p_find.add_argument("--criterion", required=True)
    p_find.add_argument("--source", choices=("executed", "static", "reported"), required=True)
    p_find.add_argument("--observer", required=True)
    p_find.add_argument("--artifact")
    p_find.add_argument("--rev")

    p_disp = wsub.add_parser("disposition")
    p_disp.add_argument("--cause", required=True)
    p_disp.add_argument("--status", choices=("open", "accepted", "deferred", "rejected", "blocked", "fixed-pending-verification", "verified"), required=True)
    p_disp.add_argument("--reason", required=True)
    p_disp.add_argument("--reviewer", required=True)
    p_disp.add_argument("--check")
    p_disp.add_argument("--rev")

    p_rev = wsub.add_parser("revision")
    p_rev.add_argument("--next-revision", required=True)
    p_rev.add_argument("--source-owner", required=True)
    p_rev.add_argument("--changed-path", action="append")
    p_rev.add_argument("--complete-changes", action="store_true")
    p_rev.add_argument("--rev")

    p_sign = wsub.add_parser("signoff")
    p_sign.add_argument("--reviewer", required=True)
    p_sign.add_argument("--statement", required=True)
    p_sign.add_argument("--reviewed", action="append")
    p_sign.add_argument("--rev")


def parser_for(registry):
    parser = argparse.ArgumentParser(description="Use Star Code with the project you selected.")
    parser.add_argument("--project", default=".", help="existing project directory (default: current directory)")
    parser.add_argument("--scope", default=".", help="approved subdirectory relative to the project")
    parser.add_argument("--revision", help="exact source identity supplied to the host")
    parser.add_argument("--mode", choices=("read-only", "approved-changes"), default="read-only")
    parser.add_argument("--constraint", action="append", help="condition the host must preserve")
    parser.add_argument("--output", action="append", help="allowed output for the host")
    parser.set_defaults(request=None)
    sub = parser.add_subparsers(dest="command")
    for command in ["ask", "profile", *registry]:
        child = sub.add_parser(command)
        if command == "start":
            child.add_argument("goal", nargs="?", help="the original project idea")
            child.add_argument("--form", action="store_true", help="return only missing choices and the profile as JSON")
            child.add_argument("--platform")
            child.add_argument("--experience", choices=EXPERIENCE)
            child.add_argument("--language", help="your choice, recommend, or decide later")
            child.add_argument("--detail", choices=("beginner-friendly", "concise", "detailed"))
            child.add_argument("--save", action="store_true", help="record only the supplied project choices")
        elif command == "explain":
            child.add_argument("file", help="relative source file inside the approved scope")
            child.add_argument("first", type=int, help="first line (inclusive)")
            child.add_argument("last", type=int, help="last line (inclusive)")
            child.add_argument("--explanation", help="grounded explanation already written by the host")
        elif command not in {"profile", "status"}:
            child.add_argument("request", nargs="?")
            if command == "ask":
                child.add_argument("--intent", choices=("new-project", "ongoing"),
                                   help="use the host's interpretation of the person's request")
    _add_workflow_parser(sub)
    p_audit = sub.add_parser("audit", help="read-only project instruction footprint and shortcut-debt checks")
    p_audit.add_argument("target", choices=("instructions", "shortcuts"))
    return parser


def main(argv=None):
    registry = command_registry()
    args = parser_for(registry).parse_args(argv)
    project = project_root(args.project)
    scope = safe_path(project, args.scope)
    if not scope.is_dir():
        raise ValueError("The requested scope must be an existing project directory.")
    command = args.command or "ask"
    if command == "start":
        onboarding(scope, supplied_answers(args), save=args.save, form=args.form)
    elif command == "profile":
        print(json.dumps(profile_snapshot(scope), ensure_ascii=False, sort_keys=True))
    elif command == "workflow":
        return run_workflow_cli(scope, args)
    elif command == "audit":
        result = audit_instructions(scope) if args.target == "instructions" else audit_shortcuts(scope)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif (command == "ask" and not declines_onboarding(args.request)
          and (getattr(args, "intent", None) == "new-project"
               or (getattr(args, "intent", None) != "ongoing" and introduces_project(args.request)))):
        profile = onboarding(scope, {"goal": args.request} if args.request else {}, reuse_goal=True)
        if profile is not None:
            route(scope, command, registry, args, profile)
    elif command == "explain":
        explain(scope, args)
    elif command == "status":
        if not safe_path(scope, ".star-code/workflow.sqlite3").exists():
            print("This project has no recorded workflow yet. No checks or changes are recorded.")
        else:
            print(json.dumps(_workflow_run(scope, "status"), indent=2, ensure_ascii=False))
    else:
        route(scope, command, registry, args)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error) as exc:
        print("Star Code could not finish this request. " + str(exc), file=sys.stderr)
        sys.exit(2)
