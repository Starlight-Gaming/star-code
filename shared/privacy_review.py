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
- Tells your coding agent only how many items there are and what you decided, never the items.

What it never does: it imports no networking code (a test fails if it ever does) and sends nothing
anywhere. The list is an owner-only file that is wiped when you close it; what it keeps afterwards is
only a fingerprint of each item and your choice.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

try:
    from shared import privacy, private_terms
except ImportError:  # run from inside the shared folder
    import privacy
    import private_terms

KEEP, ALLOW, NEVER = "keep", "allow", "never"
# Secrets are never allowed out, so they are not put to you: the check blocks them as before.
ALWAYS_KEPT_OUT = frozenset({"private_key", "credential", "sensitive_file", "git_identity_missing"})
# Things that are already on your list, or are not a word or phrase, can't be added to it.
NOT_FOR_THE_LIST = ALWAYS_KEPT_OUT | {"private_term", "private_filename", "suspected_secret"}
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
#
# Every item starts as keep. An item you delete or leave unclear also counts as keep.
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


def collect(project: Path, report: dict, config: dict) -> tuple[list[dict], list[dict], int]:
    """Split a check's findings into (items to review, secrets always kept out, how many were skipped)."""
    findings = list(report.get("confirmed", [])) + list(report.get("suspected", []))
    skip = not_your_own_work(project, findings)
    items, secrets, seen, skipped = [], [], set(), 0
    for finding, outside in zip(findings, skip):
        if outside:
            skipped += 1
            continue
        key = item_key(finding)
        if key in seen:
            continue
        seen.add(key)
        entry = {"key": key, "category": finding.get("category", ""), "file": finding_path(finding) or "Git settings",
                 "line": finding.get("line"), "never_ok": finding.get("category") not in NOT_FOR_THE_LIST}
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


CHOICE_LINE = re.compile(r"^\s*(keep|allow|never)\s+\[(\d+)\]", re.IGNORECASE)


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
        if choice == NEVER and not item["never_ok"]:
            choice = KEEP
        choices[item["key"]] = choice
    return choices


def apply(session: str, items: list[dict], choices: dict[str, str]) -> dict:
    """Record the choices and add the never items to your private-terms list. Returns counts only."""
    state = load_state(session)
    added = []
    for item in items:
        choice = choices.get(item["key"], KEEP)
        if item["key"] not in state["decisions"]:
            state["counts"][choice] += 1
        state["decisions"][item["key"]] = choice
        if choice == NEVER and item.get("value") and item["value"] != "(hidden)":
            added.append(item["value"])
    if added:
        terms, _ = private_terms.load()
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
    if not (kept or allowed or added):
        return "Privacy check: nothing found."
    text = f"Privacy check: {kept} kept out, {allowed} allowed, {added} added to your private list"
    return text + (", so they'll be caught automatically from now on." if added else ".")


# ---------- the editor session ----------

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
                    counts = apply(session, items, read_choices(path.read_text(encoding="utf-8"), items))
                if editor.poll() is not None and command[0] != "xdg-open":
                    break
            if path.exists() and (saved or editor.poll() is not None):
                counts = apply(session, items, read_choices(path.read_text(encoding="utf-8"), items))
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
    say(HEADER.format(surface=surface).replace("# ", "").replace("#", ""))
    choices = {}
    for number, item in enumerate(items, 1):
        options = "keep, allow or never" if item["never_ok"] else "keep or allow"
        where = f"{item['file']}" + (f", line {item['line']}" if item.get("line") else "")
        label = LABELS.get(item["category"], item["category"].replace("_", " "))
        answer = (ask(f"[{number}] {where}: {label}: {item['value']}\n    {options} [keep]: ") or KEEP).strip().casefold()
        choices[item["key"]] = answer if answer in (KEEP, ALLOW, NEVER) else KEEP
        if choices[item["key"]] == NEVER and not item["never_ok"]:
            choices[item["key"]] = KEEP
    return choices


# ---------- the check itself ----------

def run(project, session: str, surface: str = "push", *, terminal: bool = False, open_editor: bool = True) -> dict:
    """Check what a commit or push would publish. Returns counts and files only, never an item's value.

    status is clear (go ahead), review (a list is waiting for you), blocked (items are kept out) or held
    (a check could not run). message is one plain line for you and your coding agent.
    """
    root = Path(project).absolute()
    commit = surface == "commit"
    if commit and not (root / ".git").exists():
        return {"status": "clear", "message": "", "counts": {}, "skipped": 0}
    config = privacy.load_private_config(root)
    # A push can only keep out commits the remote does not have yet, so older history is not checked again.
    report = privacy.gate_publication(root, reveal=True, check_files=not commit, check_staged=commit,
                                      check_git=not commit, require_git=commit, unpushed_only=True)
    unavailable = (report.get("coverage") or {}).get("unavailable", []) or []
    items, secrets, skipped = collect(root, report, config)
    state = load_state(session)
    decided = state["decisions"]
    new = [item for item in items if item["key"] not in decided]
    result = {"surface": surface, "skipped": skipped, "secrets": len(secrets), "found": len(items),
              "new": len(new), "unavailable": len(unavailable)}
    if unavailable:
        return dict(result, status="held", counts=state["counts"],
                    message=f"Privacy check: {len(unavailable)} check(s) could not run, so the {surface} is held.")
    if new and terminal:
        apply(session, new, ask_in_terminal(new, surface))
        return run(root, session, surface, terminal=False, open_editor=False)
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
                    message=f"Privacy check: found {len(new)} item(s) to look at in {len(files)} file(s) before this "
                            f"{surface}. {where}. Then try the {surface} again.")
    kept = [item for item in items if decided.get(item["key"]) in (KEEP, NEVER)]
    if kept or secrets:
        files = sorted({item["file"] for item in kept + secrets})
        parts = []
        if kept:
            parts.append(f"{len(kept)} item(s) you chose to keep out")
        if secrets:
            parts.append(f"{len(secrets)} secret(s) such as a key or token")
        return dict(result, status="blocked", files=files, counts=state["counts"],
                    message=f"Privacy check: the {surface} is blocked by {' and '.join(parts)}, in "
                            f"{', '.join(files)}. Remove them, then try again.")
    message = summary(state["counts"]) if items else "Privacy check: nothing found."
    return dict(result, status="clear", counts=state["counts"], message=message)
