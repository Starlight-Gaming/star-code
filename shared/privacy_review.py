"""The privacy review: what the check before a commit or push found, listed for you in your own editor.

What it does:
- Runs Star Code's privacy check at the two moments something leaves your hands: a commit (the changes
  you staged) and a push (everything the push would publish). Never on what you type in the chat.
- Leaves out content that isn't your own work: dependency and vendor folders, lock files, Git
  submodules and Git-ignored files.
- When nothing is found, says so in one line: "Privacy check: nothing found."
- When something is found, opens one list in your own text editor, outside the chat. For each item you
  choose keep (keep it out), allow (let it go out, this session only) or never (keep it out and add it
  to your private-terms list, so every later check catches it too). Secrets such as private keys and
  tokens are always kept out.
- Remembers your choices for the session, so the same item is never put to you twice.
- Never flags what your exceptions name: a file, folder or pattern, or a value, kept in your locked
  private-terms list as "except path:" and "except term:" lines (see shared/private_terms.py). Choosing
  except for an item adds it there.
- Lets you push anyway, once: change "push anyway: no" to yes in the list, or run
  `starcode.py privacy override` in your own terminal. It covers only the items you saw, for the next push
  only. Private keys and tokens stay kept out either way. The assistant can do neither: the hooks block it.
- Tells your coding agent only how many items there are and what you decided, never the items.

What it never does: it imports no networking code (a test fails if it ever does) and sends nothing
anywhere. The list is an owner-only file that is wiped when you close it; what it keeps afterwards is
only a fingerprint of each item and your choice.
"""

from __future__ import annotations

import hashlib
import fnmatch
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import time

try:
    from shared import privacy, privacy_fix, private_terms
except ImportError:  # run from inside the shared folder
    import privacy
    import privacy_fix
    import private_terms

KEEP, ALLOW, NEVER, EXCEPT = "keep", "allow", "never", "except"
# Secrets are never allowed out, so they are not put to you: the check blocks them as before.
ALWAYS_KEPT_OUT = frozenset({"private_key", "credential", "sensitive_file"})
# Not a finding about what goes out but about this computer's Git setup: told apart from secrets.
NO_IDENTITY = "git_identity_missing"
SECRET_LABELS = {"private_key": "private key", "credential": "password or token",
                 "sensitive_file": "key or credentials file"}
SET_IDENTITY = ('git config user.name "your-handle" && git config user.email "noreply@local" '
                "(any name and email that don't identify you)")
# Things that are already on your list, or are not a word or phrase, can't be added to it.
NOT_FOR_THE_LIST = ALWAYS_KEPT_OUT | {NO_IDENTITY, "private_term", "private_filename", "suspected_secret"}
DEPENDENCY_FOLDERS = frozenset({
    "node_modules", "vendor", "vendors", "third_party", "third-party", ".venv", "venv", "env", "site-packages",
    "dist-packages", "bower_components", "jspm_packages", "Pods", "Carthage", ".bundle", ".yarn", ".pnpm-store",
    ".cargo", ".gradle", ".m2", ".tox", ".nox", "__pypackages__", "elm-stuff", "deps", "_deps",
})
LOCK_FILES = frozenset({
    "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb",
    "poetry.lock", "pipfile.lock", "pdm.lock", "uv.lock", "cargo.lock", "gemfile.lock", "composer.lock",
    "go.sum", "packages.lock.json", "paket.lock", "podfile.lock", "pubspec.lock", "mix.lock", "flake.lock",
    "gradle.lockfile", "deno.lock", "conda-lock.yml",
})
LABELS = {
    "personal_email": "email address", "git_identity_email": "Git email", "git_identity": "Git name",
    "phone_number": "phone number", "suspected_phone": "possible phone number", "street_address": "street address",
    "suspected_address": "possible street address", "private_url": "private link", "local_path": "home folder path",
    "private_term": "term from your private-terms list", "private_filename": "file name with a private term",
    "suspected_secret": "possible password or token",
}
HEADER = """# Star Code privacy review
#
# Star Code checked what you're about to {surface} and found the items below. Your coding agent can't
# open this file and never sees these items, only how many there are and what you decide.
#
# Each item starts with a choice. Change it if you want, then save and close this file:
#   keep    keep it out. The {surface} stays blocked until it is removed.
#   allow   let it go out. Allowed for this session only.
#   never   keep it out and add it to your private-terms list, so it is caught and removed
#           automatically in every check from now on.
#   except  let it go out now and never flag it again: it is added to your exceptions.
#
# Every item starts as keep. An item you delete or leave unclear also counts as keep.
#
# To stop a whole file, folder or pattern being checked, add a line anywhere in this file, such as
#   except path: build/
# Your exceptions are kept in your locked private-terms list. See or remove them with /star-privacy.
#
# To {surface} anyway this once, with every item below, change no to yes on the next line.
# Private keys and tokens stay kept out either way.
{surface} anyway: no
#
# This file is owner-only and is wiped when you close it. Nothing here leaves this computer.
"""


def folder() -> Path:
    return private_terms.folder()


def review_file() -> Path:
    return folder() / "privacy-review.txt"


def _items_file() -> Path:
    return folder() / "privacy-review-items.json"


def _state_file() -> Path:
    return folder() / "privacy-review.json"


def _pid_file() -> Path:
    return folder() / "privacy-review.pid"


# ---------- what counts as your own work ----------

def finding_path(finding: dict) -> str | None:
    """The project file a finding is in, or None for Git settings and other non-file places."""
    location = str(finding.get("location", ""))
    if location.startswith("git:commit:"):
        parts = location.split(":", 3)
        return parts[3] if len(parts) == 4 else None
    if location.startswith("git:"):
        return None
    return location.split("!", 1)[0] or None


def _submodules(project: Path) -> list[str]:
    try:
        result = subprocess.run(["git", "-C", str(project), "config", "-f", ".gitmodules", "--get-regexp", r"\.path$"],
                                capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    return [line.split(None, 1)[1].strip().strip("/") for line in result.stdout.splitlines() if " " in line]


def _ignored(project: Path, paths: list[str]) -> set[str]:
    if not paths:
        return set()
    try:
        # -z with raw bytes: in text mode Windows would send each name with a carriage return on the end,
        # and Git would then look for a file whose name ends in that character.
        result = subprocess.run(["git", "-C", str(project), "check-ignore", "-z", "--stdin"],
                                input="\0".join(paths).encode("utf-8"), capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return set()
    return {name for name in result.stdout.decode("utf-8", "replace").split("\0") if name}


def not_your_own_work(project: Path, findings: list[dict]) -> list[bool]:
    """For each finding, tell whether it is in a dependency, a lock file, a submodule or a Git-ignored file."""
    paths = [finding_path(item) for item in findings]
    submodules = _submodules(project)
    ignored = _ignored(project, sorted({p for p in paths if p}))
    answers = []
    for path in paths:
        if not path:
            answers.append(False)
            continue
        parts = Path(path).parts
        answers.append(any(part in DEPENDENCY_FOLDERS for part in parts[:-1])
                       or parts[-1].casefold() in LOCK_FILES
                       or any(path == sub or path.startswith(sub + "/") for sub in submodules)
                       or path in ignored)
    return answers


# ---------- the items ----------

def item_key(finding: dict) -> str:
    """A fingerprint of one item: its kind, its place and a hash of its value. It holds no value."""
    place = finding_path(finding) or str(finding.get("location", ""))
    raw = "|".join((str(finding.get("category", "")), place, str(finding.get("redacted", ""))))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _shown_value(finding: dict, config: dict) -> str:
    if "value" in finding:
        return str(finding["value"])
    for term in config.get("hidden_term_list", ()):  # your own terms are shown only to you, here
        if privacy.redact_value(term, finding.get("category", "private_term")) == finding.get("redacted"):
            return term
    return "(hidden)"


def kinds(entries: list[dict], labels: dict) -> str:
    """Name what was found by kind and count, never by value: "2 email address(es), 1 Git name"."""
    counts: dict[str, int] = {}
    for entry in entries:
        label = labels.get(entry.get("category", ""), entry.get("category", "") or "item").replace("_", " ")
        counts[label] = counts.get(label, 0) + 1
    return ", ".join(f"{count} {label}" for label, count in sorted(counts.items()))


def no_identity(report: dict) -> bool:
    """True when the check found that Git has no name or email to sign commits with here."""
    return any(item.get("category") == NO_IDENTITY for item in report.get("confirmed", []))


def _folded(text: str) -> str:
    return private_terms._folded(text)


def path_excepted(project: Path, path: str | None, patterns: list[str]) -> bool:
    """Tell whether a project file is named by one of your "except path:" lines.

    A relative line matches the file, a folder it is in, or a pattern (a pattern or name with no / matches at
    any depth, like build/ or *.log). An absolute line, or one starting with ~, matches the file's full place
    on this computer, so it can name a folder outside the project too.
    """
    if not path or not patterns:
        return False
    relative = PurePosixPath(path.replace("\\", "/"))
    full = Path(os.path.normpath(Path(project).absolute() / Path(*relative.parts))).as_posix()
    case = (lambda text: text.casefold()) if os.name == "nt" or sys.platform == "darwin" else (lambda text: text)
    for raw in patterns:
        pattern = os.path.expanduser(raw.strip()).replace("\\", "/")
        if not pattern:
            continue
        if Path(pattern).is_absolute() or re.match(r"^[A-Za-z]:/", pattern):
            target, place = case(full), case(pattern.rstrip("/") or "/")
            if target == place or target.startswith(place.rstrip("/") + "/") or fnmatch.fnmatchcase(target, place):
                return True
            continue
        place = case(pattern.strip("/").removeprefix("./"))
        target = case(relative.as_posix())
        if not place:
            continue
        if target == place or target.startswith(place + "/") or fnmatch.fnmatchcase(target, place):
            return True
        if "/" not in place and any(fnmatch.fnmatchcase(case(part), place) for part in relative.parts):
            return True  # a bare name or pattern matches a file or folder of that name at any depth
    return False


def term_excepted(value: str | None, terms: list[str]) -> bool:
    """Tell whether a found value is one of your "except term:" lines, or starts with one."""
    if not value or value == "(hidden)":
        return False
    folded = _folded(value)
    return any(term.strip() and (folded == _folded(term.strip()) or folded.startswith(_folded(term.strip())))
               for term in terms)


def load_exceptions() -> dict:
    """Your exceptions, or none when the list can't be read (the check then flags as before, never less)."""
    try:
        return private_terms.exceptions()
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"paths": [], "terms": []}


def collect(project: Path, report: dict, config: dict, excepted: dict | None = None) -> tuple[list[dict], list[dict], int]:
    """Split a check's findings into (items to review, secrets always kept out, how many were skipped).

    Findings your exceptions name are skipped too. A missing Git name or email is neither: run() reports it on
    its own line. Secrets are never skipped by an exception.
    """
    findings = list(report.get("confirmed", [])) + list(report.get("suspected", []))
    skip = not_your_own_work(project, findings)
    excepted = excepted if excepted is not None else {"paths": [], "terms": []}
    items, secrets, seen, skipped = [], [], set(), 0
    for finding, outside in zip(findings, skip):
        if finding.get("category") == NO_IDENTITY:
            continue
        if outside:
            skipped += 1
            continue
        category = finding.get("category", "")
        if category not in ALWAYS_KEPT_OUT and (
                path_excepted(project, finding_path(finding), excepted.get("paths", []))
                or term_excepted(_shown_value(finding, config), excepted.get("terms", []))):
            skipped += 1
            continue
        key = item_key(finding)
        if key in seen:
            continue
        seen.add(key)
        entry = {"key": key, "category": category, "file": finding_path(finding) or "Git settings",
                 "line": finding.get("line"), "never_ok": category not in NOT_FOR_THE_LIST}
        if entry["category"] in ALWAYS_KEPT_OUT:
            secrets.append(entry)
        else:
            entry["value"] = _shown_value(finding, config)
            items.append(entry)
    return items, secrets, skipped


# ---------- your choices, kept for the session as fingerprints only ----------

def load_state(session: str) -> dict:
    try:
        state = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict) or state.get("session") != session:
        state = {"session": session, "decisions": {}, "counts": {KEEP: 0, ALLOW: 0, NEVER: 0}}
    state.setdefault("counts", {}).setdefault(EXCEPT, 0)
    return state


def save_state(state: dict) -> None:
    folder().mkdir(mode=0o700, parents=True, exist_ok=True)
    private_terms._write_private(_state_file(), json.dumps(state, indent=2).encode("utf-8"))


def review_open() -> bool:
    try:
        pid = int(_pid_file().read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return False
    if os.name == "nt":
        return time.time() - _pid_file().stat().st_mtime < 3600
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def render(items: list[dict], surface: str) -> str:
    lines = [HEADER.format(surface=surface)]
    current = None
    for number, item in enumerate(items, 1):
        if item["file"] != current:
            current = item["file"]
            lines.append(f"\n## {current}\n")
        where = f"line {item['line']}, " if item.get("line") else ""
        note = "" if item["never_ok"] else "   (keep or allow)"
        lines.append(f"keep   [{number}]  {where}{LABELS.get(item['category'], item['category'].replace('_', ' '))}: "
                     f"{item['value']}{note}\n")
    return "".join(lines)


CHOICE_LINE = re.compile(r"^\s*(keep|allow|never|except)\s+\[(\d+)\]", re.IGNORECASE)
ANYWAY_LINE = re.compile(r"^\s*(?:push|commit)\s+anyway\s*:\s*(\S+)", re.IGNORECASE)
PATH_LINE = re.compile(r"^\s*except\s+path\s*:\s*(.+?)\s*$", re.IGNORECASE)


def read_choices(text: str, items: list[dict]) -> dict[str, str]:
    """Each item's choice from the saved list. Anything missing or unclear is keep."""
    picked = {}
    for line in text.splitlines():
        match = CHOICE_LINE.match(line)
        if match and 1 <= int(match.group(2)) <= len(items):
            picked[int(match.group(2))] = match.group(1).casefold()
    choices = {}
    for number, item in enumerate(items, 1):
        choice = picked.get(number, KEEP)
        if choice in (NEVER, EXCEPT) and not item["never_ok"]:
            choice = KEEP
        choices[item["key"]] = choice
    return choices


def wants_anyway(text: str) -> bool:
    """True when the saved list says "push anyway: yes" (or "commit anyway: yes")."""
    for line in text.splitlines():
        match = ANYWAY_LINE.match(line)
        if match:
            return match.group(1).casefold() in ("yes", "y", "true")
    return False


def path_lines(text: str) -> list[str]:
    """The "except path:" lines you added to the saved list."""
    return [match.group(1) for match in map(PATH_LINE.match, text.splitlines()) if match]


def set_override(session: str, surface: str, keys) -> None:
    """Let the next commit or push go out with exactly these items, once. Only you set this."""
    state = load_state(session)
    state["override"] = {"surface": surface, "keys": sorted(set(keys))}
    save_state(state)


def override_last(ask=input, say=print) -> bool:
    """`starcode.py privacy override`: push (or commit) anyway, once, with the items the last review found.

    Only on a real terminal, typed by you: the hooks block the assistant from running it.
    """
    try:
        state = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    last = state.get("last_review") if isinstance(state, dict) else None
    if not isinstance(last, dict) or not last.get("keys"):
        say("Privacy check: there is no blocked commit or push to override.")
        return False
    surface = "commit" if last.get("surface") == "commit" else "push"
    say(f"The last privacy check found {len(last['keys'])} item(s) before a {surface}"
        + (f" ({last['kinds']})" if last.get("kinds") else "") + ". Private keys and tokens stay kept out.")
    answer = (ask(f"Type yes to {surface} anyway, this once: ") or "").strip().casefold()
    if answer not in ("yes", "y"):
        say("Nothing changed.")
        return False
    set_override(str(state.get("session", "")), surface, last["keys"])
    say(f"Done. The next {surface} goes out with those items, once. Ask your coding agent to try it again.")
    return True


def apply(session: str, items: list[dict], choices: dict[str, str]) -> dict:
    """Record the choices, add the never items to your private-terms list and the except items to your
    exceptions. Returns counts only."""
    state = load_state(session)
    added, excepted = [], []
    for item in items:
        choice = choices.get(item["key"], KEEP)
        if item["key"] not in state["decisions"]:
            state["counts"][choice] = state["counts"].get(choice, 0) + 1
        state["decisions"][item["key"]] = ALLOW if choice == EXCEPT else choice
        if choice == NEVER and item.get("value") and item["value"] != "(hidden)":
            added.append(item["value"])
        if choice == EXCEPT and item.get("value") and item["value"] != "(hidden)":
            excepted.append(item["value"])
    if excepted:
        private_terms.add_exceptions(terms=excepted)
    if added:
        terms, _ = private_terms.load_entries()
        private_terms.save(terms + added)
        # The new list entries now show up as private terms: those are already decided, as kept out.
        for value in added:
            for place in {item["file"] for item in items if item.get("value") == value}:
                state["decisions"][item_key({"category": "private_term", "location": place,
                                             "redacted": privacy.redact_value(value, "private_term")})] = KEEP
    save_state(state)
    return dict(state["counts"])


def summary(counts: dict) -> str:
    kept, allowed, added = counts.get(KEEP, 0), counts.get(ALLOW, 0), counts.get(NEVER, 0)
    excepted = counts.get(EXCEPT, 0)
    if not (kept or allowed or added or excepted):
        return "Privacy check: nothing found."
    text = f"Privacy check: {kept} kept out, {allowed} allowed, {added} added to your private list"
    text += ", so they'll be caught automatically from now on" if added else ""
    return text + (f", {excepted} added to your exceptions." if excepted else ".")


# ---------- the editor session ----------

def _take(session: str, items: list[dict], text: str) -> dict:
    """Record everything the saved list says: each item's choice, your new path exceptions, push anyway."""
    counts = apply(session, items, read_choices(text, items))
    paths = path_lines(text)
    if paths:
        private_terms.add_exceptions(paths=paths)
    state = load_state(session)
    last = state.get("last_review") or {}
    surface = last.get("surface", "push")
    keys = sorted({item["key"] for item in items} | set(last.get("keys", [])))
    if wants_anyway(text):
        set_override(session, surface, keys)
    elif (state.get("override") or {}).get("keys") == keys:
        state.pop("override", None)  # changed back to no before the next push
        save_state(state)
    return counts


def watch(session: str, idle_minutes: float = 30, poll_seconds: float = 1.0) -> dict:
    """Open the written list in your editor, record your choices on every save and wipe it at the end."""
    path, items_path = review_file(), _items_file()
    items = json.loads(items_path.read_text(encoding="utf-8"))
    command = private_terms.editor_command(path)
    counts = {}
    private_terms._write_private(_pid_file(), str(os.getpid()).encode("ascii"))
    try:
        if command:
            editor = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL)
            seen, last_change, saved = path.stat().st_mtime_ns, time.time(), False
            while time.time() - last_change < idle_minutes * 60:
                time.sleep(poll_seconds)
                mtime = path.stat().st_mtime_ns if path.exists() else seen
                if mtime != seen:
                    seen, last_change, saved = mtime, time.time(), True
                    counts = _take(session, items, path.read_text(encoding="utf-8"))
                if editor.poll() is not None and command[0] != "xdg-open":
                    break
            if path.exists() and (saved or editor.poll() is not None):
                counts = _take(session, items, path.read_text(encoding="utf-8"))
    finally:
        private_terms._shred(path)
        private_terms._shred(items_path)
        private_terms._shred(_pid_file())
    return counts


WATCH_HELPER = ("import sys; sys.path.insert(0, sys.argv[1]); from shared import privacy_review; "
                "privacy_review.watch(sys.argv[2])")


def _start_watch(session: str) -> None:
    options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0)
    else:
        options["start_new_session"] = True
    subprocess.Popen([sys.executable, "-B", "-c", WATCH_HELPER, str(Path(__file__).resolve().parents[1]), session],
                     **options)


def ask_in_terminal(items: list[dict], surface: str, ask=input, say=print) -> dict[str, str]:
    """The same review as a few questions, for a terminal with no desktop. Only called on a real terminal."""
    say("\n".join(line for line in HEADER.format(surface=surface).replace("# ", "").replace("#", "").splitlines()
                  if not ANYWAY_LINE.match(line) and "this once, with every item" not in line))
    choices = {}
    for number, item in enumerate(items, 1):
        options = "keep, allow, never or except" if item["never_ok"] else "keep or allow"
        where = f"{item['file']}" + (f", line {item['line']}" if item.get("line") else "")
        label = LABELS.get(item["category"], item["category"].replace("_", " "))
        answer = (ask(f"[{number}] {where}: {label}: {item['value']}\n    {options} [keep]: ") or KEEP).strip().casefold()
        choices[item["key"]] = answer if answer in (KEEP, ALLOW, NEVER, EXCEPT) else KEEP
        if choices[item["key"]] in (NEVER, EXCEPT) and not item["never_ok"]:
            choices[item["key"]] = KEEP
    return choices


# ---------- the check itself ----------

def result_base(surface, skipped, secrets, items, new, unavailable, missing_identity) -> dict:
    return {"surface": surface, "skipped": skipped, "secrets": len(secrets), "found": len(items),
            "new": len(new), "unavailable": len(unavailable), "git_identity_missing": missing_identity}


ANYWAY_HINT = ("To {surface} anyway this once, you can change \"{surface} anyway: no\" to yes in that list, or run "
               "starcode.py privacy override in your own terminal. To stop a folder or value being flagged, add an "
               "exception with /star-privacy.")


def _skipper(root: Path, config: dict, decided: dict):
    """A test for findings the fixer leaves alone: your exceptions, items you allowed, and others' work."""
    excepted = load_exceptions()

    def skip(finding: dict) -> bool:
        if decided.get(item_key(finding)) == ALLOW:
            return True
        if (path_excepted(root, finding_path(finding), excepted.get("paths", []))
                or term_excepted(_shown_value(finding, config), excepted.get("terms", []))):
            return True
        return not_your_own_work(root, [finding])[0]
    return skip


def fix_before(root: Path, config: dict, session: str, commit: bool) -> list[str]:
    """Clean what can be cleaned before a commit (shared/privacy_fix.py). Returns plain lines, kinds and counts only."""
    notes = []
    if privacy_fix.fix_identity(root, config):
        notes.append("set this repository's Git name and email to an anonymous one")
    if commit:
        fixed = privacy_fix.fix_staged(root, config, _skipper(root, config, load_state(session)["decisions"]))
        changed = {k: v for k, v in fixed["kinds"].items() if k != "sensitive_file"}
        if fixed["files_changed"]:
            notes.append(f"replaced {kinds([{'category': k} for k, v in changed.items() for _ in range(v)], LABELS)} "
                         f"in {len(fixed['files_changed'])} file(s) and staged them again")
        if fixed["files_unstaged"]:
            notes.append(f"took {len(fixed['files_unstaged'])} key or credentials file(s) out of the commit "
                         "(kept on disk and in .git/info/exclude)")
    return notes


def fix_note(notes: list[str], surface: str) -> str:
    return f"Star Code cleaned this {surface}: " + "; ".join(notes) + ". " if notes else ""


def run(project, session: str, surface: str = "push", *, terminal: bool = False, open_editor: bool = True,
        git_push: bool = False, remote: str | None = None, all_refs: bool = False, fix: bool = False,
        ask: bool = False) -> dict:
    """Check what a commit or push would publish. Returns counts and files only, never an item's value.

    status is clear (go ahead), review (a list is waiting for you), blocked (items are kept out) or held
    (a check could not run). message is one plain line for you and your coding agent.

    git_push means the hooks worked out that this is a git push from the repository at project, to
    remote (None: any remote's branches count as sent; "": an unknown destination, so the whole history).
    Then only what the push sends is checked: the commits the remote lacks, with every file they add or
    change, and their names, messages and Git identity. Files that were never committed stay out of it.
    Any other push (a package, a release, or one whose repository is unclear) also checks the folder's files.

    fix (the hooks) cleans first what can be cleaned exactly (shared/privacy_fix.py): the Git identity, private
    values in staged files, a staged key file, personal names on unpushed commits. Then a commit goes on with
    what is left unless it is a secret or an item you kept out (they are asked about before the push), and a
    check that could not run is checked again before the push. ask (the hooks, on apps that can ask) puts what
    a push would publish into the push question itself (status ask, kinds and counts only), not a review list.
    """
    root = Path(project).absolute()
    commit = surface == "commit"
    if commit and not (root / ".git").exists():
        return {"status": "clear", "message": "", "counts": {}, "skipped": 0}
    config = privacy.load_private_config(root)
    notes = fix_before(root, config, session, commit) if fix else []
    # A push can only keep out commits the remote does not have yet, so older history is not checked again.
    sends_files = not commit and not git_push

    def gate():
        return privacy.gate_publication(root, reveal=True, check_files=sends_files, check_staged=commit,
                                        check_git=not commit, require_git=commit or git_push, unpushed_only=True,
                                        remote=remote if git_push else None, sent_refs_only=git_push,
                                        all_refs=all_refs)
    report = gate()
    if fix and git_push:
        rewritten = privacy_fix.fix_unpushed_identity(root, report, all_refs=all_refs)
        if rewritten.get("rewritten"):
            notes.append(f"wrote {rewritten['rewritten']} unpushed commit(s) again with the anonymous Git name "
                         f"and email (the old ones are kept as {rewritten['backup']})")
            report = gate()
    cleaned = fix_note(notes, surface)
    unavailable = (report.get("coverage") or {}).get("unavailable", []) or []
    if commit:
        # The name and email this commit will be signed with go out with it, so check them now.
        identity = privacy.check_git_identity(root, config=config, reveal=True)
        report = dict(report, confirmed=list(report.get("confirmed", [])) + identity["confirmed"])
        unavailable = list(unavailable) + identity["unavailable"]
    missing_identity = no_identity(report)
    items, secrets, skipped = collect(root, report, config, load_exceptions())
    state = load_state(session)
    decided = state["decisions"]
    new = [item for item in items if item["key"] not in decided]
    if items:
        state["last_review"] = {"surface": surface, "keys": sorted(item["key"] for item in items),
                                "kinds": kinds(items, LABELS)}
        save_state(state)
    result = result_base(surface, skipped, secrets, items, new, unavailable, missing_identity)
    if missing_identity and commit:
        # Git would sign the commit with a name and email it guesses from this computer.
        return dict(result, status="blocked", files=["Git settings"], counts=state["counts"],
                    message=cleaned + "Privacy check: Git name and email aren't set here, so Git could sign this commit with "
                            "your computer's own name. Nothing secret was found. Set a name and email that don't "
                            f"identify you, then commit again: {SET_IDENTITY}")
    identity_note = (" Note: Git name and email aren't set here (not a secret). Before your next commit, set a "
                     f"name and email that don't identify you: {SET_IDENTITY}") if missing_identity else ""
    if unavailable and fix and commit:
        # A commit stays on this computer; the push is checked in full before anything leaves it.
        return dict(result, status="clear", counts=state["counts"],
                    message=cleaned + f"Privacy check: {len(unavailable)} check(s) could not run for this commit. "
                            "It stays on this computer, and Star Code checks again before a push." + identity_note)
    if unavailable:
        return dict(result, status="held", counts=state["counts"],
                    message=cleaned + f"Privacy check: {len(unavailable)} check(s) could not run, so the {surface} "
                            "is held.")
    override = state.get("override") or {}
    if (items and not secrets and override.get("surface") == surface
            and {item["key"] for item in items} <= set(override.get("keys", []))):
        # You chose to let exactly these items go out: this covers one commit or push, then it is gone.
        state.pop("override", None)
        state.pop("last_review", None)
        save_state(state)
        return dict(result, status="clear", overridden=len(items), counts=state["counts"],
                    message=f"Privacy check: you chose to {surface} anyway, this once, with {len(items)} item(s) "
                            f"({kinds(items, LABELS)}). The next {surface} is checked as usual.")
    held_back = any(decided.get(item["key"]) in (KEEP, NEVER) for item in items)
    if new and not terminal and not secrets and not held_back and fix and commit:
        # Not a secret, and a commit stays on this computer: it goes on, and the push asks about it.
        files = sorted({item["file"] for item in new})
        return dict(result, status="clear", files=files, counts=state["counts"],
                    message=cleaned + f"Privacy check: {len(new)} item(s) ({kinds(new, LABELS)}) in {len(files)} "
                            "place(s) stay in this commit on this computer. Star Code asks about them before they "
                            "are pushed." + identity_note)
    if new and not terminal and not secrets and not held_back and ask and not commit:
        files = sorted({item["file"] for item in new})
        return dict(result, status="ask", files=files, counts=state["counts"],
                    message=cleaned + f"Privacy check: this push would publish {len(new)} item(s) "
                            f"({kinds(new, LABELS)}) in {len(files)} place(s). Approve it only if they are meant "
                            "to be public." + identity_note)
    if new and terminal:
        apply(session, new, ask_in_terminal(new, surface))
        return run(root, session, surface, terminal=False, open_editor=False, git_push=git_push, remote=remote,
                   all_refs=all_refs)
    if new:
        opened = False
        if not review_open():
            folder().mkdir(mode=0o700, parents=True, exist_ok=True)
            private_terms._write_private(review_file(), render(new, surface).encode("utf-8"))
            private_terms._write_private(_items_file(), json.dumps(new).encode("utf-8"))
            if open_editor and private_terms.editor_command(review_file()):
                _start_watch(session)
                opened = True
            else:
                private_terms._shred(review_file())
                private_terms._shred(_items_file())
        else:
            opened = True
        files = sorted({item["file"] for item in new})
        cli = Path(__file__).resolve().parents[1] / "starcode.py"
        where = ("A review list just opened in your own text editor, outside the chat. Choose keep, allow or never "
                 "for each item, save and close it" if opened else
                 "No text editor can be shown here, so go through them in a terminal with: "
                 f"python3 -B {cli} --project . privacy review" + (" --commit" if commit else ""))
        return dict(result, status="review", opened=opened, files=files, counts=state["counts"],
                    message=cleaned + f"Privacy check: found {len(new)} item(s) to look at ({kinds(new, LABELS)}) in "
                            f"{len(files)} place(s) before this {surface}. {where}. Then try the {surface} again."
                            + ("" if secrets else " " + ANYWAY_HINT.format(surface=surface)) + identity_note)
    kept = [item for item in items if decided.get(item["key"]) in (KEEP, NEVER)]
    if kept or secrets:
        files = sorted({item["file"] for item in kept + secrets})
        parts = []
        if kept:
            parts.append(f"{len(kept)} item(s) you chose to keep out ({kinds(kept, LABELS)})")
        if secrets:
            parts.append(kinds(secrets, SECRET_LABELS))
        return dict(result, status="blocked", files=files, counts=state["counts"],
                    message=cleaned + f"Privacy check: the {surface} is blocked by {' and '.join(parts)}, in "
                            f"{', '.join(files)}. Remove them, then try again."
                            + ("" if secrets else " " + ANYWAY_HINT.format(surface=surface).replace(
                                'change "{0} anyway: no" to yes in that list, or '.format(surface), ""))
                            + identity_note)
    message = summary(state["counts"]) if items else "Privacy check: nothing found."
    return dict(result, status="clear", counts=state["counts"], message=cleaned + message + identity_note)
