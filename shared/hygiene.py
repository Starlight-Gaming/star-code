"""Reviewable, recoverable removals for Code Hygiene.

Nothing here deletes a file. ``move_to_trash`` moves items into a dated batch under
``.star-code/trash/`` with a manifest that names each item, why it was removed and
how many bytes it held, so the owner can review the batch and ``restore`` brings
it back. Items that hold work Git cannot recover, such as uncommitted edits or
untracked files that are not ignored, are held and reported instead of moved,
unless the caller passes ``include_uncommitted`` after the owner said so.

The module uses only the Python standard library.
"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import subprocess

TRASH_DIR = ".star-code/trash"
MANIFEST = "manifest.json"
PROTECTED_TOP = frozenset({".git", ".star-code"})


def _git(project, *args):
    """Return git's output lines, or None when git cannot answer here."""
    try:
        result = subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return [line for line in result.stdout.splitlines() if line]


def _relative(project, raw):
    """Return the project-relative POSIX path for raw, or raise ValueError with a plain reason."""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("Name each item to remove.")
    given = Path(raw) if Path(raw).is_absolute() else project / raw
    if not given.is_symlink() and not given.exists():
        raise ValueError(f"{raw} does not exist.")
    parent = Path(os.path.realpath(given.parent))
    try:
        relative = (parent / given.name).relative_to(project)
    except ValueError:
        raise ValueError(f"{raw} is outside this project.") from None
    if not relative.parts or relative.parts[0] in PROTECTED_TOP or given.name in ("", ".", ".."):
        raise ValueError(f"{raw} is the project itself, Git's data or Star Code's own folder, so it stays.")
    return PurePosixPath(*relative.parts)


def _size(path):
    """Return (files, bytes) under path without following symbolic links."""
    if path.is_symlink() or path.is_file():
        return 1, path.lstat().st_size
    files = total = 0
    for root, dirs, names in os.walk(path, followlinks=False):
        for name in names:
            files += 1
            total += (Path(root) / name).lstat().st_size
    return files, total


def classify(project, relative):
    """Return (state, detail) for one item.

    state is "committed" (Git can bring every file back), "ignored" (only Git-ignored
    files, which only the trash keeps), or "uncommitted" (edits or new files Git
    could not bring back, or a project without Git).
    """
    if _git(project, "rev-parse", "--show-toplevel") is None:
        return "uncommitted", "this project has no Git history to recover it from"
    path = str(relative)
    changed = _git(project, "status", "--porcelain", "--untracked-files=all", "--", path)
    if changed is None:
        return "uncommitted", "Git could not report its state"
    if changed:
        return "uncommitted", f"{len(changed)} file(s) with uncommitted edits or new files"
    tracked = _git(project, "ls-files", "--", path)
    if tracked is None:
        return "uncommitted", "Git could not report its state"
    if not tracked:
        return "ignored", "only Git-ignored files"
    extra = _git(project, "ls-files", "--others", "--ignored", "--exclude-standard", "--", path)
    if extra:
        return "committed", f"committed files plus {len(extra)} Git-ignored file(s) that only the trash keeps"
    return "committed", "every file is committed"


def _batch_name(trash):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for number in range(1, 1000):
        name = f"{stamp}-{number}"
        if not (trash / name).exists():
            return name
    raise ValueError("Too many trash batches in one second.")


def move_to_trash(project, paths, reason, *, include_uncommitted=False, dry_run=False):
    """Move items into a new trash batch. Return a report of moved and held items.

    Every item is checked before any is moved. An item that cannot be checked, or that
    holds uncommitted work without include_uncommitted, is held and left in place.
    """
    project = Path(project).resolve()
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Say why these items are no longer needed, so the batch can be reviewed.")
    planned, held, seen = [], [], set()
    for raw in paths:
        try:
            relative = _relative(project, raw)
        except ValueError as error:
            held.append({"path": raw, "why": str(error)})
            continue
        if any(relative == other or other in relative.parents or relative in other.parents for other in seen):
            held.append({"path": str(relative), "why": "it overlaps another item in this request"})
            continue
        state, detail = classify(project, relative)
        if state == "uncommitted" and not include_uncommitted:
            held.append({"path": str(relative), "why": f"it may hold work that cannot be recovered: {detail}"})
            continue
        files, size = _size(project / relative)
        planned.append({"path": str(relative), "state": state, "detail": detail, "files": files, "bytes": size})
        seen.add(relative)
    report = {"batch": None, "moved": [], "held": held, "planned": planned, "dry_run": bool(dry_run),
              "reason": reason.strip()}
    if dry_run or not planned:
        return report
    trash = project / TRASH_DIR
    if any(part.is_symlink() for part in (project / ".star-code", trash) if part.exists()):
        raise ValueError("The Star Code trash folder is a symbolic link, so nothing was moved.")
    trash.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = _batch_name(trash)
    batch = trash / name
    (batch / "files").mkdir(parents=True, mode=0o700)
    manifest = {"batch": name, "created": datetime.now(timezone.utc).isoformat(), "reason": reason.strip(),
                "items": []}
    try:
        for item in planned:
            source = project / item["path"]
            destination = batch / "files" / item["path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, destination)
            manifest["items"].append(item)
            report["moved"].append(item)
    finally:
        (batch / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report["batch"] = name
    return report


def list_trash(project):
    """Return every batch with its reason, item count and bytes, newest first."""
    trash = Path(project).resolve() / TRASH_DIR
    batches = []
    if not trash.is_dir() or trash.is_symlink():
        return batches
    for folder in sorted(trash.iterdir(), reverse=True):
        try:
            manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        items = manifest.get("items", [])
        batches.append({"batch": folder.name, "created": manifest.get("created"), "reason": manifest.get("reason"),
                        "items": [item.get("path") for item in items],
                        "bytes": sum(item.get("bytes", 0) for item in items)})
    return batches


def restore(project, batch):
    """Move a batch's items back. An item whose place is taken again is held, never overwritten."""
    project = Path(project).resolve()
    if not isinstance(batch, str) or "/" in batch or "\\" in batch or batch in ("", ".", ".."):
        raise ValueError("Name one trash batch, as the trash list shows it.")
    folder = project / TRASH_DIR / batch
    try:
        manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"There is no trash batch named {batch}.") from None
    restored, held, remaining = [], [], []
    for item in manifest.get("items", []):
        relative = PurePosixPath(item.get("path", ""))
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            held.append({"path": str(relative), "why": "the manifest names an unsafe path"})
            remaining.append(item)
            continue
        source, destination = folder / "files" / relative, project / relative
        if not (source.exists() or source.is_symlink()):
            held.append({"path": str(relative), "why": "it is no longer in the batch"})
            continue
        if destination.exists() or destination.is_symlink():
            held.append({"path": str(relative), "why": "something new is at that path, so it was left in the batch"})
            remaining.append(item)
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, destination)
        restored.append(str(relative))
    manifest["items"] = remaining
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"batch": batch, "restored": restored, "held": held}
