"""Portable project interface for Star Code."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import sqlite3
import stat
import sys

BUNDLE = Path(__file__).resolve().parent
_COMMAND_CONFIG = json.loads((BUNDLE / "shared" / "commands.json").read_text(encoding="utf-8"))
FOUNDATIONS = tuple(_COMMAND_CONFIG.get("foundations", ("code-privacy", "code-bounds", "plain-english")))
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
LEARN_SUFFIXES = frozenset({
    ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".rs", ".go",
    ".c", ".h", ".cpp", ".hpp", ".java", ".kt", ".swift", ".rb", ".sh", ".php", ".cs",
})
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


def keep_out_of_git(folder):
    """Give .star-code/ its own .gitignore (only if it has none), so a saved profile never lands in a commit."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(folder / ".gitignore", flags, 0o600)
    except FileExistsError:
        return
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write("# Star Code keeps this folder private. Nothing in it belongs in Git.\n*\n")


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
        keep_out_of_git(folder)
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
    for key in ("goal", "platform", "experience", "language", "detail", "maps"):
        value = getattr(args, key, None)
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
                          "maps_enabled": profile.get("maps", "on") != "off",
                          "saved": save}, ensure_ascii=False))
        return
    if reuse_goal and known.get("goal") and all(key in known or (key == "language" and stack) for key in QUESTIONS):
        return profile
    print("Welcome to Star Code! Cross-Code is helping you get started.")
    print("Code Privacy, Code Bounds and Plain English are active.")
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
        print("Your choices are kept for this project. You can change any of them with start and --save.")
    elif changes:
        print("This is a preview. Add --save when you want to keep these choices.")


def source_selection(scope, name, first, last, *, project=None):
    if first < 1 or last < first:
        raise ValueError("Choose a range starting at line 1 or later, with the last line at or after the first.")
    path = safe_path(scope, name)
    priv = _privacy_mod()
    cfg = priv.load_private_config(project if project is not None else scope)
    rel_for_check = path.relative_to(project).as_posix() if project is not None and path.is_relative_to(project) else name
    lowered = path.name.lower()
    if (".star-code" in Path(rel_for_check).parts
            or ".star-code" in path.relative_to(scope).parts
            or lowered == ".env"
            or (lowered.startswith(".env.") and path.suffix.lower() not in {".example", ".sample", ".template", ".dist"})
            or lowered in PRIVATE_FILENAMES
            or path.suffix.lower() in PRIVATE_SUFFIXES
            or priv.check_sensitive_filename(rel_for_check, cfg, surface="explain")):
        raise ValueError("This file may contain private configuration, identifiers or credentials. Select source code that is safe to display.")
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
            if re.search(rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY(?: BLOCK)?-----", line):
                in_key = True
            if number >= first:
                if in_key:
                    raise ValueError("This selection includes private key material. Select a different source range.")
                if INLINE_SECRET.search(line):
                    raise ValueError("This selection appears to include an API token or credential. Select a safe smaller range.")
                selected.append(line)
            if number == last:
                break
            if re.search(rb"-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY(?: BLOCK)?-----", line):
                in_key = False
        if len(selected) != last - first + 1:
            raise ValueError("The selected range extends beyond the source file.")
    data = b"".join(selected)
    if b"\x00" in data:
        raise ValueError("Select text source rather than binary data.")
    decoded = data.decode("utf-8")
    report = priv.scan_text(decoded, label=name, surface="explain", config=cfg, reveal=False)
    blocked = [*report["confirmed"], *report["suspected"]]
    if blocked:
        categories = sorted({item["category"] for item in blocked})
        raise ValueError(
            "This selection contains sensitive, secret-like or personal information "
            f"({', '.join(categories)}). Code Privacy redaction overrides verbatim display; "
            "select a safe smaller range."
        )
    return data


def explain(scope, args, *, project=None):
    data = source_selection(scope, args.file, args.first, args.last, project=project)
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


def _describe_snippet(snippet_text):
    """Build grounded, beginner-friendly multiple-choice options from real source lines."""
    if re.search(r"\b(?:print|console\.log|println!?|fmt\.Print|echo)\s*\(?", snippet_text):
        correct = "Shows or prints a message or value as output"
        others = [
            "Deletes files from your project folder",
            "Connects to a remote server to download updates",
        ]
        detail_note = "These lines format or display output when they run."
    elif re.search(r"\b(?:for|while)\b", snippet_text):
        correct = "Repeats a set of steps across items or while a condition holds"
        others = [
            "Stops the entire program immediately without doing work",
            "Renames folders on your computer automatically",
        ]
        detail_note = "These lines use a loop to repeat an action step by step."
    elif re.search(r"\b(?:if|else|switch|match)\b", snippet_text):
        correct = "Checks a condition and chooses what to do next"
        others = [
            "Always runs every branch regardless of the input",
            "Installs external packages from the internet",
        ]
        detail_note = "These lines branch based on a condition before taking action."
    elif re.search(r"\b(?:def|function|fn|func)\b", snippet_text):
        correct = "Defines a reusable step (function) your project can call later"
        others = [
            "Erases saved settings immediately when the file is opened",
            "Replaces your project's configuration file automatically",
        ]
        detail_note = "These lines define a named function so other parts of the project can reuse it."
    elif re.search(r"\breturn\b", snippet_text):
        correct = "Computes a value and hands it back to the caller"
        others = [
            "Prints a warning and exits the whole program",
            "Saves a copy of the project to a remote service",
        ]
        detail_note = "These lines compute a result and return it to whoever called them."
    else:
        correct = "Sets up data, structure or rules used by this part of the project"
        others = [
            "Deletes existing user files from the project",
            "Automatically publishes changes to the internet",
        ]
        detail_note = "These lines declare values or structure that other parts of your project rely on."
    import hashlib
    slot = hashlib.sha256(snippet_text.encode("utf-8")).digest()[0] % 3
    choices = list(others)
    choices.insert(slot, correct)
    return correct, [*choices, "Skip for now"], detail_note


def _pick_learning_snippet(scope, file_arg=None, first=None, last=None, *, project=None):
    priv = _privacy_mod()
    cfg = priv.load_private_config(project if project is not None else scope)
    if file_arg is not None:
        path = safe_path(scope, file_arg)
        if not path.is_file():
            raise ValueError("Choose an existing regular source file in this scope.")
        total = max(1, len(path.read_bytes().splitlines()))
        start = first if first is not None else 1
        end = last if last is not None else min(total, start + 11)
        data = source_selection(scope, file_arg, start, end, project=project)
        return priv._sanitize_label(Path(file_arg).as_posix(), cfg, reveal=False), start, end, data.decode("utf-8")

    preferred, secondary = [], []
    for folder, dirs, filenames in os.walk(scope):
        dirs[:] = sorted(
            d for d in dirs
            if d not in SKIP_AUDIT_DIRS and not d.startswith(".") and not (Path(folder) / d).is_symlink()
        )
        for filename in sorted(filenames):
            if filename.startswith("."):
                continue
            path = Path(folder) / filename
            if path.is_symlink() or not path.is_file() or path.suffix.lower() not in LEARN_SUFFIXES:
                continue
            rel = path.relative_to(scope).as_posix()
            bucket = secondary if ("test" in rel.lower() or "spec" in rel.lower()) else preferred
            bucket.append((rel, path))

    for rel, path in (*preferred, *secondary):
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if not raw or len(raw) > 256 * 1024 or b"\x00" in raw:
            continue
        lines = raw.splitlines()
        if not lines:
            continue
        start = 1
        for idx, raw_line in enumerate(lines, 1):
            stripped = raw_line.strip()
            if stripped and not stripped.startswith((b"#", b"//", b"/*", b"<!--")):
                start = idx
                break
        end = min(len(lines), start + 7)
        try:
            data = source_selection(scope, rel, start, end, project=project)
        except ValueError:
            continue
        text = data.decode("utf-8")
        if text.strip():
            return priv._sanitize_label(rel, cfg, reveal=False), start, end, text
    return None


def learn_challenge(scope, file_arg=None, first=None, last=None, guess=None, skip=False, *, project=None):
    picked = _pick_learning_snippet(scope, file_arg, first, last, project=project)
    if picked is None:
        return {
            "mode": "read-only",
            "optional": True,
            "graded": False,
            "available": False,
            "status": "no-source",
            "observed_execution": False,
            "message": (
                "No safe source file was found in this project yet. "
                "Once you have a small code file, ask anytime—or skip for now."
            ),
        }
    rel, start, end, snippet = picked
    correct, options, detail_note = _describe_snippet(snippet)
    payload = {
        "mode": "read-only",
        "optional": True,
        "graded": False,
        "available": True,
        "file": rel,
        "first": start,
        "last": end,
        "snippet": snippet,
        "question": "What do you think this code does?",
        "options": options,
        "observed_execution": False,
        "explanation_basis": "source-inspection-only",
        "explanation": (
            f"{detail_note} Nothing in your project was changed, and these lines were read without running them."
        ),
    }
    if skip or (guess is not None and guess.strip().casefold() in {"skip", "stop", "skip for now", "4"}):
        payload["status"] = "skipped"
        payload["feedback"] = (
            "No problem at all—skipped. You can ask anytime if you want to try one later, "
            "or use /explain for a direct explanation."
        )
        return payload
    if guess is not None:
        cleaned = guess.strip()
        if cleaned.isdigit() and 1 <= int(cleaned) <= len(options):
            chosen = options[int(cleaned) - 1]
        else:
            chosen = cleaned
        payload["chosen"] = chosen
        payload["status"] = "answered"
        matched = chosen.casefold() == correct.casefold()
        payload["matched_expected"] = matched
        if matched:
            payload["feedback"] = "Nice eye! That matches what these lines do."
        else:
            payload["feedback"] = (
                "Good guess—this snippet actually does something slightly different, "
                "which is completely normal when reading unfamiliar code."
            )
        return payload
    payload["status"] = "ready"
    payload["host_instruction"] = (
        "Show the snippet unchanged with its file and line range, ask the question with selectable choices "
        "(including Skip for now), and after any answer or skip give a warm, ungraded plain-English explanation "
        "grounded in the real code. Do not fabricate execution results or modify any file."
    )
    return payload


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
    print("Code Privacy, Code Bounds and Plain English are active.")
    print("Explanation preference: " + detail(profile) + ".")
    print("Default API/Code maps: " + ("disabled for this project." if profile.get("maps") == "off" else "enabled (API_MAP.md and CODE_MAP.md)."))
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
        print("\nApply these three foundations in order (starting with Code Privacy) to the request. Read the relevant specialist skill when its work is needed.")


def _workflow_run(scope, command, payload=None):
    if str(BUNDLE) not in sys.path:
        sys.path.insert(0, str(BUNDLE))
    from shared.workflow import run
    return run(scope, command, payload)


def _privacy_mod():
    if str(BUNDLE) not in sys.path:
        sys.path.insert(0, str(BUNDLE))
    from shared import privacy
    return privacy


def _efficiency_mod():
    if str(BUNDLE) not in sys.path:
        sys.path.insert(0, str(BUNDLE))
    from shared import efficiency
    return efficiency


def _releases_mod():
    if str(BUNDLE) not in sys.path:
        sys.path.insert(0, str(BUNDLE))
    from shared import releases
    return releases


def _print_release_result(command, result, as_json=False):
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    status = result.get("status", "")
    if command == "update":
        if status in {"up-to-date", "update-available"}:
            inst_label = result.get("installed_display") or result["installed_version"]
            latest_label = result.get("latest_display") or result["latest_version"]
            print(f"Installed: Star Code {inst_label} ({result['adapter']})")
            print(f"Latest compatible official release: {latest_label}" + (f" ({result['latest_date']})" if result.get("latest_date") else ""))
            print("Status:", "Up to date." if status == "up-to-date" else "Update available.")
            if result.get("changelog"):
                print("Changelog:")
                for line in result["changelog"]:
                    print("  - " + line)
            print(result["next_step"])
            return
        print(result.get("message", f"Update check returned {status}."))
        return
    if command == "versions":
        if status == "ok":
            inst_label = result.get("installed_display") or result["installed_version"]
            print(f"Installed: Star Code {inst_label} ({result['adapter']})")
            print("Compatible official versions:")
            for idx, item in enumerate(result["compatible"], 1):
                tags = []
                if item["is_latest"]:
                    tags.append("latest")
                if item["is_installed"]:
                    tags.append("installed")
                elif item["direction"] == "downgrade":
                    tags.append("older")
                suffix = f" ({', '.join(tags)})" if tags else ""
                ver_label = item.get("display_version") or item["version"]
                print(f"  {idx}. {ver_label}{suffix}" + (f" · {item['date']}" if item.get("date") else ""))
            if result.get("incompatible"):
                print("Incompatible versions (held):")
                for item in result["incompatible"]:
                    ver_label = item.get("display_version") or item["version"]
                    print(f"  - {ver_label}: " + "; ".join(item["reasons"]))
            print("Run `versions --select VERSION` to preview a version, or add `--apply` after approving the preview.")
            return
        print(result.get("message", f"Version listing returned {status}."))
        return
    # upgrade or versions --select
    print(result.get("message", f"Version change returned {status}."))
    if status in {"approval-required", "upgraded", "downgraded"}:
        print(f"Transition: {result['installed_version']} -> {result['target_version']} ({result['adapter']})")
        print(f"Files: +{len(result.get('added', []))} added, ~{len(result.get('updated', []))} updated, -{len(result.get('removed', []))} removed")
        if result.get("changelog"):
            print("Changes:")
            for line in result["changelog"]:
                print("  - " + line)
        if result.get("known_limitations"):
            print("Known limitations:")
            for line in result["known_limitations"]:
                print("  - " + line)
        print("Preserved:", ", ".join(result.get("preserves", [])))
        if status == "approval-required":
            print(f"Preview token: {result['preview_token']}")
            print(f"Next step: Re-run with --apply --preview-token {result['preview_token']} after explicit approval, or --cancel to abort.")
    elif status == "preview-stale":
        print(f"Current preview token: {result.get('preview_token')}")
    elif result.get("reasons"):
        for reason in result["reasons"]:
            print("  - " + reason)


def run_release_cli(project, command, args):
    rel = _releases_mod()
    catalog = getattr(args, "catalog", None)
    adapter = getattr(args, "adapter", None)
    as_json = bool(getattr(args, "json", False) or getattr(args, "form", False))
    if command == "update":
        result = rel.check_update(project, adapter=adapter, catalog=catalog)
        _print_release_result("update", result, as_json=as_json)
        return 0 if result["status"] in {"up-to-date", "update-available"} else 1
    if command == "upgrade":
        result = rel.change_version(
            project,
            None,
            adapter=adapter,
            catalog=catalog,
            approve=bool(args.apply),
            preview_token=getattr(args, "preview_token", None),
            cancel=bool(args.cancel),
            merge_instructions=bool(args.merge_instructions),
        )
        _print_release_result("upgrade", result, as_json=as_json)
        success = {"approval-required", "already-current", "no-newer-release", "canceled", "upgraded"}
        return 0 if result["status"] in success else 1
    # versions
    if getattr(args, "select", None) or getattr(args, "cancel", False):
        result = rel.change_version(
            project,
            getattr(args, "select", None),
            adapter=adapter,
            catalog=catalog,
            approve=bool(args.apply),
            preview_token=getattr(args, "preview_token", None),
            cancel=bool(args.cancel),
            merge_instructions=bool(args.merge_instructions),
        )
        _print_release_result("upgrade", result, as_json=as_json)
        return 0 if result["status"] in {"approval-required", "already-current", "canceled", "upgraded", "downgraded"} else 1
    result = rel.list_versions(project, adapter=adapter, catalog=catalog)
    _print_release_result("versions", result, as_json=as_json)
    return 0 if result["status"] == "ok" else 1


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
    if action == "handoff-summary":
        payload = {"task": args.task}
        print(json.dumps(_workflow_run(scope, "handoff-summary", payload), indent=2, ensure_ascii=False))
        return 0
    if action == "passes":
        print(json.dumps(_workflow_run(scope, "passes"), indent=2, ensure_ascii=False))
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
        if getattr(args, "incident_assessment", False):
            payload["incident_assessment"] = True
        result = _workflow_run(scope, "admit", payload)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 3 if result["decision"] == "held" else 0
    if action == "privacy-init":
        priv = _privacy_mod()
        payload = {
            "kind": "privacy-init",
            "expected_sequence": seq,
            "owner": args.owner,
            "policy_digest": args.policy_digest or priv.policy_digest(),
            "revision": rev,
        }
        if args.update_policy:
            payload["update_policy"] = True
    elif action == "privacy-incident":
        payload = {
            "kind": "privacy-incident",
            "expected_sequence": seq,
            "category": args.category,
            "scope": args.incident_scope,
            "exposure": args.exposure,
            "summary": args.summary,
            "revision": rev,
            "reporter": args.reporter,
        }
        if args.commit:
            payload["commit"] = args.commit
        if args.ref:
            payload["ref"] = args.ref
    elif action == "privacy-resolve":
        payload = {
            "kind": "privacy-resolve",
            "expected_sequence": seq,
            "source": "owner",
            "decision": args.decision,
            "remediation": args.remediation,
            "resume": bool(args.resume),
        }
        if args.verified_check:
            payload["verified_check"] = args.verified_check
        if args.incident_id:
            payload["incident_id"] = args.incident_id
        if args.all_incidents:
            payload["all_incidents"] = True
    elif action == "privacy-disclosure":
        payload = {
            "kind": "privacy-disclosure",
            "expected_sequence": seq,
            "source": "owner",
            "decision": args.decision,
            "destination": args.destination,
            "category": args.category,
            "redacted": args.redacted,
        }
        if args.location:
            payload["location"] = args.location
        if args.note:
            payload["note"] = args.note
    elif action == "privacy-disclosure-revoke":
        payload = {
            "kind": "privacy-disclosure-revoke",
            "expected_sequence": seq,
            "source": "owner",
            "decision": args.decision,
            "destination": args.destination,
            "redacted": args.redacted,
        }
    elif action == "map-config":
        payload = {
            "kind": "map-config",
            "expected_sequence": seq,
        }
        if args.enabled is not None:
            payload["enabled"] = args.enabled == "on"
            payload["source"] = "owner"
            payload["decision"] = args.decision
        if args.writer is not None:
            payload["writer"] = None if args.writer == "" else args.writer
    elif action == "pass-record":
        payload = {
            "kind": "pass-record",
            "expected_sequence": seq,
            "pass_id": args.pass_id,
            "mode": args.pass_mode,
            "owner": args.owner,
            "baseline_revision": args.baseline_revision or rev,
            "scope": args.pass_scope or ".",
            "coverage": args.coverage,
            "open_findings": args.open_finding or [],
            "resolved_findings": args.resolved_finding or [],
            "roadmap_offered": bool(args.roadmap_offered),
            "verification_status": args.verification_status or "read-only-assessment",
        }
    elif action == "grant":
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
        if args.require_recheck:
            payload["require_recheck"] = True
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
            if Path(link).anchor or link.startswith(("/", "\\")) or "\\" in link:
                broken_links.append({"file": rel, "reference": link})
                continue
            rel_parent = PurePosixPath(rel).parent.as_posix()
            joined = f"{rel_parent}/{link}" if rel_parent != "." else link
            norm_rel = posixpath.normpath(joined)
            candidates = [norm_rel]
            if not link.startswith(("./", "../")) and link not in {".", ".."}:
                norm_root = posixpath.normpath(link)
                if norm_root not in candidates:
                    candidates.append(norm_root)
            resolved_ok = False
            for cand in candidates:
                if cand in {"", "."} or cand == ".." or cand.startswith("../"):
                    continue
                try:
                    if safe_path(scope, cand).exists():
                        resolved_ok = True
                        break
                except ValueError:
                    continue
            if not resolved_ok:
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


def _read_extra_private_terms(enabled):
    if not enabled:
        return ()
    return tuple(line.strip() for line in sys.stdin.read().splitlines() if line.strip())


def _print_privacy_report(report, as_json=False):
    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    if "decision" in report:
        print(f"Code Privacy gate: {report['decision']} (repository: {report['repository']}, revision: {report['revision']})")
        s = report["summary"]
        print(
            f"Confirmed: {s['confirmed']} | Suspected: {s['suspected']} | Benign: {s['benign']} | "
            f"Scanned: {s['scanned']} | Skipped: {s['skipped']} | Unavailable: {s['unavailable']}"
        )
    else:
        print(
            f"Code Privacy {report.get('surface', 'scan')}: "
            f"confirmed={len(report.get('confirmed', []))}, suspected={len(report.get('suspected', []))}, "
            f"benign={report.get('benign_count', 0)}"
        )
    for item in report.get("confirmed", []):
        loc = item["location"] + (f":{item['line']}" if item.get("line") else "")
        val = f" [{item['value']}]" if "value" in item else ""
        print(f"  [CONFIRMED/{item['exposure']}] {item['category']} at {loc} -> {item['redacted']}{val}: {item['evidence']}")
    for item in report.get("suspected", []):
        loc = item["location"] + (f":{item['line']}" if item.get("line") else "")
        val = f" [{item['value']}]" if "value" in item else ""
        print(f"  [SUSPECTED/{item['exposure']}] {item['category']} at {loc} -> {item['redacted']}{val}: {item['evidence']}")
    for item in report.get("coverage", {}).get("unavailable", []):
        print(f"  [UNAVAILABLE] {item['surface']}: {item['reason']}")
    for step in report.get("recommended_next_steps", []):
        print("  Next: " + step)


def run_trash_cli(project, args):
    """Code Hygiene's recoverable trash: move, list and restore. Nothing is ever deleted here."""
    sys.path.insert(0, str(BUNDLE))
    from shared import hygiene

    if args.trash_action == "move":
        result = hygiene.move_to_trash(project, args.paths, args.reason,
                                       include_uncommitted=args.include_uncommitted, dry_run=args.dry_run)
    elif args.trash_action == "list":
        result = {"batches": hygiene.list_trash(project)}
    else:
        result = hygiene.restore(project, args.batch)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif args.trash_action == "move":
        verb = "Would move" if result["dry_run"] else "Moved"
        for item in result["planned"] if result["dry_run"] else result["moved"]:
            print(f"{verb}: {item['path']} ({item['files']} file(s), {item['bytes']} bytes; {item['detail']})")
        for item in result["held"]:
            print(f"Left in place: {item['path']} ({item['why']})")
        if result["batch"]:
            print(f"Trash batch: {result['batch']}. Undo with: starcode.py --project . trash restore {result['batch']}")
    elif args.trash_action == "list":
        if not result["batches"]:
            print("The Star Code trash is empty.")
        for batch in result["batches"]:
            print(f"{batch['batch']}: {len(batch['items'])} item(s), {batch['bytes']} bytes. {batch['reason']}")
    else:
        for path in result["restored"]:
            print(f"Restored: {path}")
        for item in result["held"]:
            print(f"Not restored: {item['path']} ({item['why']})")
    held = result.get("held") if isinstance(result, dict) else None
    return 3 if held else 0


def run_privacy_cli(project, scope, args):
    priv = _privacy_mod()
    action = args.privacy_action
    if action == "init-config":
        result = priv.init_local_config(project)
        if getattr(args, "json", False):
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            print(result["message"])
        return 0

    if action in ("terms", "status", "test"):
        # Only you add terms, in your own text editor. Star Code never writes your details into the list and never
        # shows them: status counts them, test uses fake values only. Everything here runs on this computer.
        terms = priv._terms_module()
        sub = "status" if action == "status" else ("test" if action == "test" else args.terms_action)
        if sub == "test":
            result = terms.demo()
            lines = ["Privacy test: fake data planted in a throwaway folder and scanned on this computer."]
            lines += [f"  Planted: {item}" for item in result["planted"]]
            lines += [f"  Caught:  {item}" for item in result["findings"]]
            lines.append("  Hidden:  " + ("yes, the report shows neither fake value" if result["hidden_in_report"]
                                         else "NO, a fake value appeared in the report"))
            lines.append("  Cleaned: " + ("the throwaway folder is deleted" if result["folder_deleted"] else "NO"))
            lines.append("  Network: none used. Your own list was not read or changed.")
            ok = result["hidden_in_report"] and result["folder_deleted"] and {"private_term"} <= set(result["caught"])
            print(json.dumps(result, indent=2, ensure_ascii=False) if args.json else "\n".join(lines))
            return 0 if ok else 1
        if sub == "setup":
            result = terms.setup()
        elif sub == "edit":
            result = terms.edit()
        elif sub == "export":
            if not args.destination:
                print("Name the file to write the unlocked copy to, outside every project.", file=sys.stderr)
                return 2
            result = dict(terms.export(args.destination), **terms.status())
        elif sub == "wipe":
            result = dict(terms.wipe(), **terms.status())
        else:
            result = terms.status()
        if sub == "wipe":
            message = "Your private-terms list, any editor copy and its key are deleted."
        else:
            message = terms.describe(result)
        if sub != "wipe" and result["exists"]:
            if sub == "edit" and not result.get("opened") and not result.get("already_open"):
                message += "\nNo text editor could be shown here (no desktop). Run this again from your desktop."
            if sub == "export":
                message = f"Wrote an unlocked copy to {result['exported_to']}. {result['warning']}\n" + message
        for warning in result.get("warnings", []):
            message += f"\nWarning: {warning}"
        print(json.dumps(result, indent=2, ensure_ascii=False) if args.json else message)
        return 0

    if action == "override":
        # Push (or commit) anyway, once, with the items the last privacy check found. Only you run this, in your
        # own terminal: it needs a real terminal and your typed yes, and the hooks block the assistant from it.
        from shared import privacy_review
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("Privacy check: run this yourself, in your own terminal. Your coding agent can't override a push.")
            return 1
        return 0 if privacy_review.override_last() else 1

    if action == "review":
        # The privacy review before a commit or push. It prints counts and file names only: the items
        # themselves are shown only to you, in your own editor or on a real terminal.
        from shared import privacy_review
        terminal = sys.stdin.isatty() and sys.stdout.isatty() and not args.json
        result = privacy_review.run(project, args.session or "terminal", "commit" if args.commit else "push",
                                    terminal=terminal and privacy_review.private_terms.editor_command(
                                        privacy_review.review_file()) is None,
                                    git_push=args.git_push and not args.commit, remote=args.remote,
                                    all_refs=args.all_refs, fix=args.fix, ask=args.ask)
        print(json.dumps(result, indent=2, ensure_ascii=False) if args.json else result["message"] or
              "Privacy check: nothing to check outside a Git repository.")
        return 0 if result["status"] == "clear" else 1

    extra_terms = _read_extra_private_terms(getattr(args, "private_terms_stdin", False))
    if action == "remove-terms":
        cfg = priv.load_private_config(project, extra_terms=extra_terms)
        result = priv.remove_terms_from_files(project, cfg)
        if getattr(args, "json", False):
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif not result["terms"]:
            print("No private terms are set. Add yours with: starcode.py privacy terms edit")
        else:
            print(f"Replaced {result['replacements']} match(es) with [private] in {len(result['files_changed'])} file(s)"
                  + "".join(f"\n  {name}" for name in result["files_changed"])
                  + "\nCheck the change with git diff. Text already in Git history needs a history rewrite before you publish.")
        return 0
    reveal = bool(getattr(args, "reveal", False))
    as_json = bool(getattr(args, "json", False))
    rel_scope = scope.relative_to(project).as_posix() if scope != project else "."

    if action == "scan":
        cfg = priv.load_private_config(project, extra_terms=extra_terms)
        report = priv.scan_files(
            project,
            scope=rel_scope,
            config=cfg,
            reveal=reveal,
            incremental=bool(getattr(args, "incremental", False)),
            bundle=BUNDLE,
        )
        _print_privacy_report(report, as_json=as_json)
        return 3 if (report["confirmed"] or report["suspected"] or report["coverage"]["unavailable"]) else 0
    if action == "staged":
        cfg = priv.load_private_config(project, extra_terms=extra_terms)
        report = priv.scan_staged(project, config=cfg, reveal=reveal)
        _print_privacy_report(report, as_json=as_json)
        return 3 if (report["confirmed"] or report["suspected"] or report["coverage"]["unavailable"]) else 0
    if action == "git":
        cfg = priv.load_private_config(project, extra_terms=extra_terms)
        report = priv.scan_git(
            project, config=cfg, reveal=reveal,
            base_ref=args.base_ref, target_ref=args.target_ref,
            check_history=not args.no_history,
        )
        _print_privacy_report(report, as_json=as_json)
        return 3 if (report["confirmed"] or report["suspected"] or report["coverage"]["unavailable"]) else 0
    if action == "text":
        cfg = priv.load_private_config(project, extra_terms=extra_terms)
        if args.file:
            target = safe_path(scope, args.file)
            if not target.is_file():
                raise ValueError("Choose an existing regular text file inside the approved scope.")
            body = target.read_text(encoding="utf-8")
            label = args.label or args.file
        else:
            if getattr(args, "private_terms_stdin", False):
                raise ValueError("Pass --file when using --private-terms-stdin with privacy text.")
            body = sys.stdin.read()
            label = args.label or "stdin"
        report = priv.scan_text(body, label=label, config=cfg, reveal=reveal)
        _print_privacy_report(report, as_json=as_json)
        return 3 if (report["confirmed"] or report["suspected"]) else 0
    if action == "archive":
        cfg = priv.load_private_config(project, extra_terms=extra_terms)
        target = safe_path(scope, args.archive)
        report = priv.scan_archive(target, config=cfg, reveal=reveal)
        _print_privacy_report(report, as_json=as_json)
        return 3 if (report["confirmed"] or report["suspected"] or report["coverage"]["unavailable"]) else 0
    if action == "gate":
        text_inputs = []
        for item in (args.text_file or []):
            tpath = safe_path(scope, item)
            if not tpath.is_file():
                raise ValueError(f"Text file is missing or not a regular file: {item}")
            text_inputs.append((item, tpath.read_text(encoding="utf-8")))
        archive_paths = [safe_path(scope, item) for item in (args.archive or [])]
        disclosures = ()
        if args.destination and safe_path(project, ".star-code/workflow.sqlite3").exists():
            try:
                snap = _workflow_run(project, "status")
                disclosures = tuple(snap.get("privacy", {}).get("disclosures", ()))
            except (OSError, ValueError, sqlite3.Error):
                disclosures = ()
        report = priv.gate_publication(
            project,
            scope=rel_scope,
            revision=args.revision,
            destination=args.destination,
            check_files=not args.no_files,
            check_staged=bool(args.staged),
            check_git=not args.no_git,
            check_history=not args.no_history,
            require_git=bool(args.require_git),
            base_ref=args.base_ref,
            target_ref=args.target_ref,
            text_inputs=text_inputs,
            archive_paths=archive_paths,
            extra_terms=extra_terms,
            reveal=reveal,
            disclosures=disclosures,
        )
        _print_privacy_report(report, as_json=as_json)
        return 0 if report["ok"] else 3
    raise ValueError(f"Unknown privacy action: {action}")


def _add_workflow_parser(sub):
    wf = sub.add_parser("workflow", help="ergonomic wrapper over shared/workflow.py with auto-sequence handling")
    wsub = wf.add_subparsers(dest="wf_action", required=True)
    wsub.add_parser("status")
    wsub.add_parser("morning")
    wsub.add_parser("passes", help="list recorded /starcode-pass assessments read-only")
    p_init = wsub.add_parser("init")
    p_init.add_argument("--run-id", required=True)
    p_init.add_argument("--target", required=True)
    p_init.add_argument("--revision", required=True)
    p_init.add_argument("--source-owner", required=True)
    p_hand = wsub.add_parser("handoff")
    p_hand.add_argument("--skill", required=True)
    p_hand.add_argument("--next-owner", required=True)
    p_hsum = wsub.add_parser("handoff-summary", help="compact scoped worker handoff context read-only")
    p_hsum.add_argument("--task", required=True)
    p_prec = wsub.add_parser("pass-record", help="record a sanitized /starcode-pass summary in the workflow journal")
    p_prec.add_argument("--pass-id", required=True)
    p_prec.add_argument("--mode", dest="pass_mode", choices=("quick", "comprehensive", "followup"), required=True)
    p_prec.add_argument("--owner", required=True)
    p_prec.add_argument("--baseline-revision")
    p_prec.add_argument("--pass-scope", default=".")
    p_prec.add_argument("--coverage", required=True)
    p_prec.add_argument("--open-finding", action="append")
    p_prec.add_argument("--resolved-finding", action="append")
    p_prec.add_argument("--roadmap-offered", action="store_true")
    p_prec.add_argument("--verification-status", default="read-only-assessment")
    p_prec.add_argument("--rev")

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
    p_admit.add_argument("--incident-assessment", action="store_true",
                         help="supervised read-only incident assessment permitted during an active Code Privacy pause")
    p_admit.add_argument("--satisfied", action="append")
    p_admit.add_argument("--rev")
    p_admit.add_argument("--generation", type=int)

    p_pinit = wsub.add_parser("privacy-init", help="record a worker's verified Code Privacy policy acknowledgment")
    p_pinit.add_argument("--owner", required=True)
    p_pinit.add_argument("--policy-digest")
    p_pinit.add_argument("--update-policy", action="store_true")
    p_pinit.add_argument("--rev")

    p_pinc = wsub.add_parser("privacy-incident", help="record a confirmed privacy leak and pause the entire project")
    p_pinc.add_argument("--category", required=True)
    p_pinc.add_argument("--scope", dest="incident_scope", required=True)
    p_pinc.add_argument("--exposure", choices=("current", "historical", "both"), required=True)
    p_pinc.add_argument("--summary", required=True)
    p_pinc.add_argument("--commit")
    p_pinc.add_argument("--ref")
    p_pinc.add_argument("--reporter", default="coordinator")
    p_pinc.add_argument("--rev")

    p_pres = wsub.add_parser("privacy-resolve", help="record owner-directed remediation and resume decision for a privacy incident")
    p_pres.add_argument("--decision", required=True)
    p_pres.add_argument("--remediation", required=True)
    p_pres.add_argument("--verified-check")
    p_pres.add_argument("--incident-id", help="specific active incident ID to resolve when multiple exist")
    p_pres.add_argument("--all-incidents", action="store_true", help="resolve all active incidents together after verifying all")
    p_pres.add_argument("--resume", action="store_true")
    p_pres.add_argument("--rev")

    p_pdisc = wsub.add_parser("privacy-disclosure", help="record explicit owner consent to disclose one exact redacted finding to one exact destination")
    p_pdisc.add_argument("--decision", required=True)
    p_pdisc.add_argument("--destination", required=True)
    p_pdisc.add_argument("--category", required=True)
    p_pdisc.add_argument("--redacted", required=True, help="exact redacted tag from privacy gate (e.g. [REDACTED:personal_email:a1b2c3d4])")
    p_pdisc.add_argument("--location", help="optional exact project-relative location binding")
    p_pdisc.add_argument("--note")
    p_pdisc.add_argument("--rev")

    p_pdiscr = wsub.add_parser("privacy-disclosure-revoke", help="revoke a previously recorded owner disclosure approval")
    p_pdiscr.add_argument("--decision", required=True)
    p_pdiscr.add_argument("--destination", required=True)
    p_pdiscr.add_argument("--redacted", required=True)
    p_pdiscr.add_argument("--rev")

    p_map = wsub.add_parser("map-config", help="configure default-on API_MAP.md/CODE_MAP.md policy or assign single map writer")
    p_map.add_argument("--enabled", choices=("on", "off"))
    p_map.add_argument("--decision", help="owner decision when enabling or opting out of default maps")
    p_map.add_argument("--writer", help="assigned single map writer id (empty string to clear)")
    p_map.add_argument("--rev")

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
    p_sign.add_argument("--require-recheck", action="store_true",
                        help="opt-in hard gate: refuse sign-off unless a passing executed recheck exists for the current revision")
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
    for command in ["ask", "profile", "welcome", *registry]:
        child = sub.add_parser(command)
        if command == "welcome":
            child.add_argument("--app", choices=("claude", "chatgpt", "antigravity", "opencode"),
                               help="the app to show the commands for (default: the app this copy is installed in)")
        if command == "start":
            child.add_argument("goal", nargs="?", help="the original project idea")
            child.add_argument("--form", action="store_true", help="return only missing choices and the profile as JSON")
            child.add_argument("--platform")
            child.add_argument("--experience", choices=EXPERIENCE)
            child.add_argument("--language", help="your choice, recommend, or decide later")
            child.add_argument("--detail", choices=("beginner-friendly", "concise", "detailed"))
            child.add_argument("--maps", choices=("on", "off"), help="optional project preference for default API_MAP.md and CODE_MAP.md maintenance (default: on)")
            child.add_argument("--save", action="store_true", help="record only the supplied project choices")
        elif command == "privacy":
            psub = child.add_subparsers(dest="privacy_action")
            for sub_name, desc in (
                ("scan", "scan project files and filenames read-only"),
                ("staged", "scan staged Git filenames and diff additions read-only"),
                ("git", "audit Git config identity, refs, author/committer metadata, trailers and reachable history"),
                ("text", "scan PR, issue, review or release text from --file or stdin"),
                ("archive", "scan a ZIP archive's filenames, comments and text members"),
                ("gate", "run the combined fail-closed publication gate"),
                ("init-config", "create a private mode-0600 .star-code/privacy.json template if absent"),
                ("remove-terms", "replace your private terms in the project's text files with [private]"),
            ):
                sp = psub.add_parser(sub_name, help=desc)
                sp.add_argument("--json", action="store_true", help="output machine-readable JSON")
                if sub_name not in {"init-config", "remove-terms"}:
                    sp.add_argument("--reveal", action="store_true", help="privately include matched values for verified owner review")
                    sp.add_argument("--private-terms-stdin", action="store_true", help="read extra private terms from stdin, one per line")
                if sub_name == "remove-terms":
                    sp.add_argument("--private-terms-stdin", action="store_true", help="read extra private terms from stdin, one per line")
                if sub_name == "scan":
                    sp.add_argument("--incremental", action="store_true",
                                    help="reuse non-sensitive local file-hash cache (.star-code/privacy-cache.json) for ordinary local checks")
                if sub_name in {"git", "gate"}:
                    sp.add_argument("--base-ref", help="optional base ref for commit range scan")
                    sp.add_argument("--target-ref", default="HEAD", help="target Git ref (default: HEAD)")
                    sp.add_argument("--no-history", action="store_true", help="check only target-ref tip instead of reachable history")
                if sub_name == "text":
                    sp.add_argument("--file", help="project-relative file containing draft publication text")
                    sp.add_argument("--label", help="display label for scanned text")
                if sub_name == "archive":
                    sp.add_argument("archive", help="project-relative path to ZIP archive")
                if sub_name == "gate":
                    sp.add_argument("--staged", action="store_true", help="also scan staged Git changes")
                    sp.add_argument("--no-files", action="store_true", help="skip working-tree file scan")
                    sp.add_argument("--no-git", action="store_true", help="skip Git identity and history scan")
                    sp.add_argument("--require-git", action="store_true", help="fail closed if Git checks cannot run")
                    sp.add_argument("--destination", help="exact publication destination for owner disclosure matching")
                    sp.add_argument("--text-file", action="append", help="project-relative draft PR/issue/release text file to check")
                    sp.add_argument("--archive", action="append", help="project-relative ZIP archive to check")
            tp = psub.add_parser("terms", help="your own private-terms list in ~/.star-code, used only to keep those terms out of what you publish")
            tp.add_argument("terms_action", choices=("setup", "status", "edit", "export", "wipe"),
                            help="edit opens it in your own text editor; status shows where it is, whether it is locked "
                                 "and how many entries, never the entries; export writes an unlocked copy to a file you "
                                 "name; wipe deletes the list and its key; setup creates an empty list")
            tp.add_argument("destination", nargs="?", help="for export: the file to write the unlocked copy to")
            tp.add_argument("--json", action="store_true", help="output machine-readable JSON")
            rp = psub.add_parser("review", help="the privacy check before a commit or push: anything found is listed "
                                                "for you in your own editor (or on a terminal), never in the output")
            rp.add_argument("--commit", action="store_true", help="check the staged changes for a commit (default: a push)")
            rp.add_argument("--session", help="the coding session, so the same item is never put to you twice")
            rp.add_argument("--json", action="store_true", help="output machine-readable JSON (counts and file names only)")
            rp.add_argument("--git-push", action="store_true", help="a git push from this repository: check only what "
                                                                     "it sends (commits the remote lacks), not uncommitted files")
            rp.add_argument("--remote", help="with --git-push: the remote it goes to; an empty value means an unknown "
                                             "destination, so the whole history is checked")
            rp.add_argument("--all-refs", action="store_true", help="with --git-push: a mirror push, so every ref is checked")
            rp.add_argument("--fix", action="store_true", help="first clean what can be cleaned exactly: the Git identity, "
                                                               "private values in staged files, staged key files, personal "
                                                               "names on unpushed commits (the hooks pass this)")
            rp.add_argument("--ask", action="store_true", help="for a push: report what it would publish as status ask, "
                                                               "for the app's own push question, instead of a review list")
            psub.add_parser("override", help="push (or commit) anyway, once, with the items the last privacy check "
                                             "found; only you, in your own terminal (private keys and tokens stay out)")
            for sub_name, desc in (("status", "where your private-terms list is, whether it is locked, which vault, how many entries"),
                                   ("test", "plant fake private data in a throwaway folder and show the scan catching and hiding it, offline")):
                sp = psub.add_parser(sub_name, help=desc)
                sp.add_argument("--json", action="store_true", help="output machine-readable JSON")
        elif command == "starcode-pass":
            child.add_argument("--mode", dest="pass_mode", choices=("quick", "comprehensive", "followup"), default="quick",
                               help="selectable assessment mode (quick, comprehensive, or followup)")
            child.add_argument("--previous-pass", help="previous pass_id in .star-code/workflow.sqlite3 for followup comparison")
            child.add_argument("--json", action="store_true", help="output machine-readable JSON")
        elif command == "explain":
            child.add_argument("file", help="relative source file inside the approved scope")
            child.add_argument("first", type=int, help="first line (inclusive)")
            child.add_argument("last", type=int, help="last line (inclusive)")
            child.add_argument("--explanation", help="grounded explanation already written by the host")
        elif command == "update":
            child.add_argument("--adapter", help="select a specific installed adapter when more than one is present")
            child.add_argument("--catalog", help="optional local verified release catalog file for offline or fixture checks")
            child.add_argument("--json", action="store_true", help="output machine-readable JSON")
        elif command == "upgrade":
            child.add_argument("--adapter", help="select a specific installed adapter when more than one is present")
            child.add_argument("--catalog", help="optional local verified release catalog file for offline or fixture checks")
            child.add_argument("--apply", action="store_true", help="apply the previewed official upgrade after explicit approval")
            child.add_argument("--preview-token", help="exact preview_token returned by the approved preview")
            child.add_argument("--cancel", action="store_true", help="cancel without changing any files")
            child.add_argument("--merge-instructions", action="store_true", help="merge into an existing AGENTS.md using Star Code delimiters")
            child.add_argument("--json", action="store_true", help="output machine-readable JSON")
        elif command == "versions":
            child.add_argument("--adapter", help="select a specific installed adapter when more than one is present")
            child.add_argument("--catalog", help="optional local verified release catalog file for offline or fixture checks")
            child.add_argument("--form", action="store_true", help="return structured JSON with selectable version picker options")
            child.add_argument("--select", help="choose a specific official version to preview or install")
            child.add_argument("--apply", action="store_true", help="apply the selected version after explicit approval")
            child.add_argument("--preview-token", help="exact preview_token returned by the approved preview")
            child.add_argument("--cancel", action="store_true", help="cancel without changing any files")
            child.add_argument("--merge-instructions", action="store_true", help="merge into an existing AGENTS.md using Star Code delimiters")
            child.add_argument("--json", action="store_true", help="output machine-readable JSON")
        elif command not in {"profile", "status"}:
            child.add_argument("request", nargs="?")
            if command == "ask":
                child.add_argument("--intent", choices=("new-project", "ongoing"),
                                   help="use the host's interpretation of the person's request")
    _add_workflow_parser(sub)
    p_audit = sub.add_parser("audit", help="read-only project instruction footprint and shortcut-debt checks")
    p_audit.add_argument("target", choices=("instructions", "shortcuts"))
    p_learn = sub.add_parser("learn", help="optional read-only guessing game on a safe snippet from this project")
    p_learn.add_argument("file", nargs="?", help="optional relative source file inside the approved scope")
    p_learn.add_argument("--first", type=int, help="first line (inclusive)")
    p_learn.add_argument("--last", type=int, help="last line (inclusive)")
    p_learn.add_argument("--form", action="store_true", help="return structured JSON for native selectable controls")
    p_learn.add_argument("--guess", help="optional answer choice (text or option number 1-4)")
    p_learn.add_argument("--skip", action="store_true", help="skip the challenge cleanly without pressure")
    p_cd = sub.add_parser("context-digest", help="read-only compact verified session context digest")
    p_cd.add_argument("--json", action="store_true", help="output machine-readable JSON")
    p_mi = sub.add_parser("map-index", help="read-only API_MAP.md and CODE_MAP.md navigation lookup with path verification")
    p_mi.add_argument("--query", help="optional case-insensitive filter term")
    p_mi.add_argument("--no-verify", action="store_true", help="skip disk existence checks on referenced map paths")
    p_mi.add_argument("--json", action="store_true", help="output machine-readable JSON")
    p_trash = sub.add_parser("trash", help="Code Hygiene: reviewable, recoverable removals into .star-code/trash/")
    tsub = p_trash.add_subparsers(dest="trash_action", required=True)
    p_tmove = tsub.add_parser("move", help="move items no longer needed into a new trash batch (never deletes)")
    p_tmove.add_argument("paths", nargs="+", help="project-relative files or folders")
    p_tmove.add_argument("--reason", required=True, help="why the current version no longer needs these items")
    p_tmove.add_argument("--dry-run", action="store_true", help="show what would be moved and held, change nothing")
    p_tmove.add_argument("--include-uncommitted", action="store_true",
                         help="also move items holding uncommitted work, only after the owner said so")
    p_tmove.add_argument("--json", action="store_true", help="output machine-readable JSON")
    p_tlist = tsub.add_parser("list", help="list trash batches read-only")
    p_tlist.add_argument("--json", action="store_true", help="output machine-readable JSON")
    p_trest = tsub.add_parser("restore", help="move one batch's items back where they were")
    p_trest.add_argument("batch", help="batch name from trash list")
    p_trest.add_argument("--json", action="store_true", help="output machine-readable JSON")
    p_auto = sub.add_parser("autonomous", help="turn autonomous mode on or off from your own terminal (for coding "
                            "agents with no /autonomous-mode command, such as Google Antigravity)")
    p_auto.add_argument("action", nargs="?", choices=("on", "off", "status"), default="status")
    p_con = sub.add_parser("condense", help="locally and reversibly condense noisy logs while preserving errors and exit codes")
    p_con.add_argument("--file", help="project-relative text file to condense (defaults to stdin)")
    p_con.add_argument("--max-lines", type=int, default=60, help="target maximum condensed line budget (default: 60)")
    p_con.add_argument("--redact", action="store_true", help="redact sensitive patterns locally before returning")
    p_con.add_argument("--json", action="store_true", help="output machine-readable JSON")
    return parser


def welcome_screen(app=None):
    """The welcome screen from the end of the first install, shown again (starcode.py welcome)."""
    from shared import welcome
    installed_in = BUNDLE.resolve().as_posix()
    app = app or ("chatgpt" if "/.codex/" in installed_in + "/" else "antigravity" if "/.gemini/" in installed_in
                  else "opencode" if "/opencode" in installed_in else "claude")
    commands = [path.stem for path in (BUNDLE / "commands").glob("*.md")] if (BUNDLE / "commands").is_dir() else None
    os_name = "Windows" if os.name == "nt" else "macOS" if sys.platform == "darwin" else "Linux"
    return welcome.screen(app, os_name, commands, welcome.terminal_width())


TERMINAL_ONLY = ("Only you can turn autonomous mode on or off. Run this in your own terminal window, not through "
                 "the coding assistant: python3 -B {script} --project {project} autonomous {action}")


def autonomous_cli(project, action, stdin=None, stdout=None, environ=None):
    """The person's own terminal command for autonomous mode. Return (exit code, the line to print).

    Coding agents without a message hook (Antigravity, OpenCode) have no /autonomous-mode, so this is the
    switch there. Only the person may flip it: it refuses inside a coding agent's tool call (any DACI marker)
    and without a real terminal, and the hooks also block a tool call that runs it.
    """
    if str(BUNDLE) not in sys.path:
        sys.path.insert(0, str(BUNDLE))
    from shared import detect, hooks
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    if action != "status":
        terminal = all(getattr(stream, "isatty", lambda: False)() for stream in (stdin, stdout))
        if detect.running_in(environ) or not terminal:
            return 2, TERMINAL_ONLY.format(script=Path(__file__).resolve().as_posix(), project=project.as_posix(),
                                           action=action)
    line = hooks.set_autonomous(project, action)
    command = "python3 -B starcode.py autonomous"
    return 0, (line.replace(f"Type {hooks.AUTONOMOUS_COMMAND} off", f"Run {command} off")
               .replace(f"Type {hooks.AUTONOMOUS_COMMAND}", f"Run {command} on")
               .replace(f"Type {hooks.ALWAYS_ALLOW_COMMAND}", f"Type {hooks.ALWAYS_ALLOW_COMMAND} (where your app has it)"))


def main(argv=None):
    registry = command_registry()
    args = parser_for(registry).parse_args(argv)
    project = project_root(args.project)
    scope = safe_path(project, args.scope)
    if not scope.is_dir():
        raise ValueError("The requested scope must be an existing project directory.")
    command = args.command or "ask"
    if command == "welcome":
        print(welcome_screen(getattr(args, "app", None)))
    elif command == "autonomous":
        code, line = autonomous_cli(project, args.action)
        print(line)
        return code
    elif command == "start":
        onboarding(scope, supplied_answers(args), save=args.save, form=args.form)
    elif command == "profile":
        print(json.dumps(profile_snapshot(scope), ensure_ascii=False, sort_keys=True))
    elif command == "workflow":
        return run_workflow_cli(scope, args)
    elif command == "audit":
        result = audit_instructions(scope) if args.target == "instructions" else audit_shortcuts(scope)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif command == "learn":
        result = learn_challenge(scope, args.file, args.first, args.last, guess=args.guess, skip=args.skip, project=project)
        if args.form:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        elif not result["available"]:
            print(result["message"])
        else:
            print(f"Optional code reading game (read-only, ungraded) · {result['file']}:{result['first']}-{result['last']}")
            print(result["snippet"].rstrip("\n"))
            if result["status"] == "ready":
                print("\n" + result["question"])
                for idx, option in enumerate(result["options"], 1):
                    print(f"  {idx}. {option}")
            else:
                print("\n" + result["feedback"])
                if result["status"] == "answered":
                    print(result["explanation"])
    elif (command == "ask" and not declines_onboarding(args.request)
          and (getattr(args, "intent", None) == "new-project"
               or (getattr(args, "intent", None) != "ongoing" and introduces_project(args.request)))):
        profile = onboarding(scope, {"goal": args.request} if args.request else {}, reuse_goal=True)
        if profile is not None:
            route(scope, command, registry, args, profile)
    elif command == "explain":
        explain(scope, args, project=project)
    elif command == "privacy":
        if getattr(args, "privacy_action", None):
            return run_privacy_cli(project, scope, args)
        route(scope, command, registry, args)
    elif command in {"update", "upgrade", "versions"}:
        if scope != project:
            raise ValueError(
                "Version commands require the Star Code installation root as their scope. "
                "Use --project to name that root only if it is authorized."
            )
        return run_release_cli(project, command, args)
    elif command == "starcode-pass":
        eff = _efficiency_mod()
        result = eff.starcode_pass_inventory(
            project,
            scope,
            mode=args.pass_mode,
            bundle=BUNDLE,
            previous_pass_id=args.previous_pass,
        )
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            inv = result["inventory"]
            print(
                f"Star Code /starcode-pass ({result['mode']}, read-only, writes=0) · "
                f"revision={result['baseline_revision']} · files={inv['inspected_files']}/{inv['total_files']}"
            )
            print("Recommended specialists: " + ", ".join(result["recommended_specialists"]))
            if result["observations"]:
                print("Observations: " + ", ".join(result["observations"]))
            comp = result.get("comparison")
            if isinstance(comp, dict):
                print(
                    f"Comparison vs {comp.get('previous_pass_id')}: "
                    f"resolved={comp['resolved']}, unchanged={comp['unchanged']}, "
                    f"new={comp['new']}, regressed={comp['regressed']}"
                )
                if comp.get("unverified_custom_findings"):
                    print("Unverified custom findings (kept open): " + ", ".join(comp["unverified_custom_findings"]))
            for limit in result["coverage_limits"]:
                print("Limit: " + limit)
            print("Next step: " + result["next_step"])
            print(result["roadmap_offer"])
    elif command == "context-digest":
        eff = _efficiency_mod()
        result = eff.context_digest(project, scope, BUNDLE)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif command == "map-index":
        eff = _efficiency_mod()
        result = eff.map_index(project, scope, query=args.query, verify_paths=not args.no_verify)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif command == "trash":
        return run_trash_cli(project, args)
    elif command == "condense":
        eff = _efficiency_mod()
        priv = _privacy_mod()
        cfg = priv.load_private_config(project) if (args.file or args.redact) else None
        if args.file:
            target = safe_path(scope, args.file)
            rel_for_check = (
                target.relative_to(project).as_posix()
                if target.is_relative_to(project)
                else Path(args.file).as_posix()
            )
            lowered = target.name.lower()
            if (
                ".star-code" in Path(rel_for_check).parts
                or ".star-code" in target.relative_to(scope).parts
                or lowered == ".env"
                or (lowered.startswith(".env.") and target.suffix.lower() not in {".example", ".sample", ".template", ".dist"})
                or lowered in PRIVATE_FILENAMES
                or target.suffix.lower() in PRIVATE_SUFFIXES
                or priv.check_sensitive_filename(rel_for_check, cfg, surface="condense")
            ):
                raise ValueError(
                    "This file may contain private configuration, identifiers or credentials. "
                    "Select log or text output that is safe to condense."
                )
            if not target.is_file():
                raise ValueError("Choose an existing regular text file inside the approved scope.")
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            with os.fdopen(os.open(target, flags), "rb") as source:
                file_info = os.fstat(source.fileno())
                if not stat.S_ISREG(file_info.st_mode):
                    raise ValueError("Choose an existing regular text file inside the approved scope.")
                raw_bytes = source.read()
            if b"\x00" in raw_bytes:
                raise ValueError("Select UTF-8 text output rather than binary data.")
            raw_text = raw_bytes.decode("utf-8", errors="replace")
        else:
            raw_text = sys.stdin.read()
        result = eff.condense_output(
            raw_text,
            max_lines=args.max_lines,
            redact=args.redact,
            config=cfg if args.redact else None,
        )
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            sys.stdout.write(result["condensed"])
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
