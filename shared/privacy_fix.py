"""Clean private details out of a commit or push instead of stopping the work.

The privacy review (shared/privacy_review.py) calls this before it decides, when the hooks ask it to fix
(``privacy review --fix``). Only what can be fixed exactly and safely is changed; everything else is left for
the review to report, and a secret still stops the commit or push.

Before a commit:
- a personal or missing Git name or email: this repository's own Git identity is set to the anonymous one;
- an exact private value in a staged text file (an email address, a term from the private-terms list, a home
  folder path): it is replaced in the file and the file is staged again, only when the file has no other
  unstaged changes;
- a staged key or credentials file: it is taken out of the commit, kept on disk, and added to .git/info/exclude.

Before a push: commits the remote does not have yet that carry a personal Git name or email are written again
with the anonymous identity (the same files, messages and dates), after a backup reference is saved under
refs/star-code/backup/. Only when it is safe: the current branch, with an upstream, no merge commits, every
flagged commit on it, and not a mirror push.

The anonymous identity is ``anonymous <noreply@local>``. git config starcode.anonName and starcode.anonEmail
change it; an email that is not a no-reply address is ignored. Reports name kinds and counts, never a value.
"""

from __future__ import annotations

import os
import re
import secrets
import stat
import subprocess
import tempfile
import time
from pathlib import Path

try:
    from shared import privacy
except ImportError:  # run from inside the shared folder
    import privacy

ANON_NAME = "anonymous"
ANON_EMAIL = "noreply@local"
FIXABLE = frozenset({"personal_email", "private_term", "local_path"})
IDENTITY = frozenset({"git_identity_email", "git_identity", "private_term"})
HOME_PREFIX = re.compile(r"(?i)^(?:/(?:home|users)/[^/\\]+|[A-Za-z]:[\\/]users[\\/][^\\/]+)")
BACKUP_REFS = "refs/star-code/backup"
GIT_TIMEOUT = 60


def _git(project, *args, env=None, data=None):
    """Run git in project with no prompts. Return (code, stdout, stderr)."""
    full = dict(os.environ, GIT_TERMINAL_PROMPT="0", **(env or {}))
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
        full.pop(name, None)
    try:
        result = subprocess.run(["git", "-C", str(project), *args], capture_output=True, input=data,
                                text=data is None or isinstance(data, str), timeout=GIT_TIMEOUT, env=full)
    except (OSError, subprocess.TimeoutExpired) as error:
        return 1, "", type(error).__name__
    return result.returncode, result.stdout, result.stderr


def anonymous_identity(project) -> tuple[str, str]:
    """The name and email Star Code signs with in place of a personal one."""
    name = _git(project, "config", "--get", "starcode.anonName")[1].strip() or ANON_NAME
    email = _git(project, "config", "--get", "starcode.anonEmail")[1].strip() or ANON_EMAIL
    if not privacy.is_safe_noreply_email(email):
        email = ANON_EMAIL
    if "<" in name or ">" in name or "\n" in name:
        name = ANON_NAME
    return name, email


def _label_counts(categories) -> dict:
    counts: dict[str, int] = {}
    for category in categories:
        counts[category] = counts.get(category, 0) + 1
    return counts


# ---------- before a commit ----------

def fix_identity(project, config) -> bool:
    """Set this repository's own Git name and email to the anonymous ones when the next commit's are personal or
    missing. Returns True when it changed them. A GIT_AUTHOR_* or GIT_COMMITTER_* setting wins over the
    repository's, so then nothing is changed and the review reports it as before."""
    if any(os.environ.get(name) for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL",
                                            "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")):
        return False
    report = privacy.check_git_identity(project, config=config)
    if report.get("unavailable"):
        return False
    name_set = bool(_git(project, "config", "--get", "user.name")[1].strip())
    email_set = bool(_git(project, "config", "--get", "user.email")[1].strip())
    if not report.get("confirmed") and name_set and email_set:
        return False
    name, email = anonymous_identity(project)
    ok = _git(project, "config", "--local", "user.name", name)[0] == 0
    return ok and _git(project, "config", "--local", "user.email", email)[0] == 0


def _replace_values(text, values, terms):
    """Replace exact private values: emails with the anonymous email, home folders with ~, terms with [private]."""
    count = 0
    for value in sorted(values, key=len, reverse=True):
        if "@" in value and not HOME_PREFIX.match(value):
            replacement = ANON_EMAIL
        else:
            home = HOME_PREFIX.match(value)
            if not home:
                continue
            replacement = "~" + value[home.end():]
        found = text.count(value)
        if found:
            text = text.replace(value, replacement)
            count += found
    if terms:
        guarded, kept = privacy._protect_public(text)
        pattern = re.compile("|".join(re.escape(term) for term in sorted(terms, key=len, reverse=True)), re.IGNORECASE)
        guarded, found = pattern.subn(privacy.PRIVATE_TERM_PLACEHOLDER, guarded)
        text = privacy._restore_public(guarded, kept)
        count += found
    return text, count


def _write_same_mode(path: Path, data: bytes) -> None:
    info = path.lstat()
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, stat.S_IMODE(info.st_mode) or 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _file_in_project(root: Path, rel: str) -> Path | None:
    """The project file at rel, or None when it is a link, outside the project or not a plain file."""
    path = root / rel
    try:
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            return None
        info = path.lstat()
    except (OSError, ValueError):
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > privacy.MAX_SCAN_BYTES:
        return None
    return path


def _exclude(root: Path, rel: str) -> None:
    """Add one file to .git/info/exclude, so a later git add -A leaves it out too."""
    code, folder, _ = _git(root, "rev-parse", "--git-path", "info/exclude")
    if code != 0 or not folder.strip():
        return
    exclude = Path(folder.strip())
    if not exclude.is_absolute():
        exclude = root / exclude
    line = "/" + rel.replace("\\", "/").replace("[", "\\[").replace("*", "\\*").replace("?", "\\?")
    try:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
        if line not in existing.splitlines():
            with exclude.open("a", encoding="utf-8") as stream:
                stream.write(("" if not existing or existing.endswith("\n") else "\n")
                             + "# kept out by Star Code: a key or credentials file\n" + line + "\n")
    except OSError:
        pass


def fix_staged(project, config, skip=lambda finding: False) -> dict:
    """Clean what a commit would take: see the module docstring. skip(finding) leaves a finding alone (your
    exceptions, your earlier choices, files that aren't your own work)."""
    root = Path(project).absolute()
    report = privacy.scan_staged(root, config=config, reveal=True)
    findings = [f for f in list(report.get("confirmed", [])) + list(report.get("suspected", [])) if not skip(f)]
    removed, fixed, kinds = [], [], []
    for finding in findings:
        rel = str(finding.get("location", ""))
        if finding.get("category") != "sensitive_file" or rel in removed:
            continue
        if _git(root, "rm", "--cached", "-q", "--", rel)[0] == 0:
            removed.append(rel)
            kinds.append("sensitive_file")
            _exclude(root, rel)
    by_file: dict[str, list[dict]] = {}
    for finding in findings:
        if finding.get("category") in FIXABLE and finding.get("location") not in removed:
            by_file.setdefault(str(finding.get("location", "")), []).append(finding)
    terms = [t for t in config.get("private_terms", []) if t.strip()]
    for rel, items in sorted(by_file.items()):
        path = _file_in_project(root, rel)
        # A file with other unstaged changes would get them staged too, so it is left for the review.
        if path is None or _git(root, "diff", "--quiet", "--", rel)[0] != 0:
            continue
        try:
            text = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        values = {str(item["value"]) for item in items if item.get("category") != "private_term" and "value" in item}
        wants_terms = terms if any(item.get("category") == "private_term" for item in items) else []
        new, count = _replace_values(text, values, wants_terms)
        if not count or new == text:
            continue
        try:
            _write_same_mode(path, new.encode("utf-8"))
        except OSError:
            continue
        if _git(root, "add", "--", rel)[0] == 0:
            fixed.append(rel)
            kinds += [item.get("category", "") for item in items]
    return {"files_changed": fixed, "files_unstaged": removed, "kinds": _label_counts(kinds)}


# ---------- before a push ----------

def _commit_parts(root: Path, sha: str):
    """(tree, parents, author line, committer line, message bytes) of one commit, read raw."""
    code, raw, _ = _git(root, "cat-file", "commit", sha, data=b"")
    if code != 0:
        return None
    raw = raw if isinstance(raw, bytes) else raw.encode("utf-8")
    head, _, message = raw.partition(b"\n\n")
    fields = {"parent": []}
    for line in head.split(b"\n"):
        key, _, value = line.partition(b" ")
        if key == b"parent":
            fields["parent"].append(value.decode())
        elif key in (b"tree", b"author", b"committer", b"encoding"):
            fields[key.decode()] = value
    return fields, message


PERSON = re.compile(rb"^(?P<name>.*) <(?P<email>[^>]*)> (?P<date>\d+ [+-]\d{4})$")


def _person_env(role: str, line: bytes, anonymous):
    match = PERSON.match(line or b"")
    if not match:
        return None
    name, email = anonymous if anonymous else (match["name"].decode("utf-8", "replace"),
                                               match["email"].decode("utf-8", "replace"))
    return {f"GIT_{role}_NAME": name, f"GIT_{role}_EMAIL": email, f"GIT_{role}_DATE": match["date"].decode()}


def flagged_commits(report) -> set[str]:
    """Commits whose author or committer the check found personal."""
    found = set()
    for finding in list(report.get("confirmed", [])):
        location = str(finding.get("location", ""))
        if (finding.get("category") in IDENTITY and finding.get("commit")
                and (location.endswith(":author") or location.endswith(":committer"))):
            found.add(str(finding["commit"]))
    return found


def fix_unpushed_identity(project, report, all_refs=False) -> dict:
    """Write the flagged unpushed commits again with the anonymous identity. See the module docstring.

    Returns rewritten (how many commits were written again), backup (the backup reference) or why (one plain
    line on why nothing was changed)."""
    root = Path(project).absolute()
    flagged = flagged_commits(report)
    if not flagged:
        return {"rewritten": 0}
    if all_refs:
        return {"rewritten": 0, "why": "a mirror push sends every reference, so Star Code doesn't rewrite them"}
    code, branch, _ = _git(root, "symbolic-ref", "-q", "HEAD")
    branch = branch.strip()
    if code != 0 or not branch.startswith("refs/heads/"):
        return {"rewritten": 0, "why": "no branch is checked out"}
    code, upstream, _ = _git(root, "rev-parse", "--verify", "-q", "@{upstream}")
    if code != 0:
        return {"rewritten": 0, "why": "the branch has no upstream to compare with"}
    upstream = upstream.strip()
    code, base, _ = _git(root, "merge-base", "HEAD", upstream)
    code_list, listed, _ = _git(root, "rev-list", "--reverse", f"{upstream}..HEAD")
    if code != 0 or code_list != 0:
        return {"rewritten": 0, "why": "Git could not list the unpushed commits"}
    commits = [line for line in listed.split() if line]
    if not flagged <= set(commits):
        return {"rewritten": 0, "why": "some of those commits are not on the current branch"}
    if _git(root, "rev-list", "--merges", f"{upstream}..HEAD")[1].strip():
        return {"rewritten": 0, "why": "the unpushed commits include a merge"}
    first = next(sha for sha in commits if sha in flagged)
    for kind in ("--remotes", "--tags"):
        code, elsewhere, _ = _git(root, "for-each-ref", "--format=%(refname)", f"--contains={first}",
                                  "refs/remotes" if kind == "--remotes" else "refs/tags")
        if code != 0 or elsewhere.strip():
            return {"rewritten": 0, "why": "those commits are already in another remote branch or a tag"}
    head = _git(root, "rev-parse", "HEAD")[1].strip()
    anonymous = anonymous_identity(root)
    parent, started = base.strip(), False
    for sha in commits:
        if not started and sha not in flagged:
            parent = sha  # commits before the first flagged one stay exactly as they are
            continue
        started = True
        parts = _commit_parts(root, sha)
        if parts is None:
            return {"rewritten": 0, "why": "Git could not read a commit"}
        fields, message = parts
        if "encoding" in fields:
            return {"rewritten": 0, "why": "a commit message uses its own encoding"}
        mark = anonymous if sha in flagged else None
        author = _person_env("AUTHOR", fields.get("author"), mark)
        committer = _person_env("COMMITTER", fields.get("committer"), mark)
        if author is None or committer is None:
            return {"rewritten": 0, "why": "Git could not read a commit's name or date"}
        with tempfile.NamedTemporaryFile(delete=False) as stream:
            stream.write(message)
        try:
            code, new, _ = _git(root, "commit-tree", fields["tree"].decode(), "-p", parent, "-F", stream.name,
                                env=dict(author, **committer))
        finally:
            os.unlink(stream.name)
        if code != 0 or not new.strip():
            return {"rewritten": 0, "why": "Git could not write a commit again"}
        parent = new.strip()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = f"{BACKUP_REFS}/{branch[len('refs/heads/'):]}/{stamp}"
    if _git(root, "update-ref", backup, head)[0] != 0:
        return {"rewritten": 0, "why": "Git could not save a backup reference"}
    if _git(root, "update-ref", "-m", "Star Code: anonymous identity on unpushed commits", branch, parent, head)[0]:
        return {"rewritten": 0, "why": "the branch changed while Star Code was working"}
    return {"rewritten": sum(1 for sha in commits if sha in flagged), "backup": backup}
