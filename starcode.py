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
    "Package.swift": "Swift",
    "tsconfig.json": "TypeScript",
    "package.json": "JavaScript tooling",
    "build.gradle.kts": "a build configured with Kotlin",
}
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
    return [description for filename, description in MANIFESTS.items()
            if not (root / filename).is_symlink() and (root / filename).is_file()]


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
    if path.name == ".env" or (path.name.startswith(".env.") and path.suffix not in {".example", ".sample", ".template"}):
        raise ValueError("This file may contain private configuration. Select source code that is safe to display.")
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
            sys.path.insert(0, str(BUNDLE))
            from shared.workflow import run
            print(json.dumps(run(scope, "status"), indent=2, ensure_ascii=False))
    else:
        route(scope, command, registry, args)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error) as exc:
        print("Star Code could not finish this request. " + str(exc), file=sys.stderr)
        sys.exit(2)
