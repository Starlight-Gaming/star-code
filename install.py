"""Preview, install, upgrade, remove and restore one platform's Star Code files.

By default Star Code installs globally: once, into the coding app's own folders in your home folder, so
every project gets it (``~/.claude`` for Claude Code, ``~/.codex`` and the personal plugin marketplace
for Codex, ``~/.config/opencode`` for OpenCode, ``~/.gemini/config/plugins`` for Google Antigravity).
Name a project folder to install into that project only. A global install keeps its receipt and its
backups in the home folder (``~/.star-code-install-ADAPTER.json`` and ``~/.star-code/backups/``).

Every install is a clean install for its own platform. Before it writes anything, ``preview`` (and
``install`` without the yes) lists what the install would back up and remove: an earlier Star Code
for that platform, overlapping skills and plugins (Karpathy, Superpowers, Ponytail, Caveman and Star
Tools), and their sections in that platform's instruction files. It gives an approval code with the
list. ``install --approve CODE`` with that code backs all of it up under ``.star-code/backups/``,
removes it and installs fresh. ``backups`` lists the backups and ``restore --backup NAME`` puts one
back, which is also how to go back to the earlier version.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import importlib
import json
import os
import re
import stat
import sys
import unicodedata
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

sys.dont_write_bytecode = True
BUNDLE = Path(__file__).resolve().parent
if str(BUNDLE) not in sys.path:
    sys.path.insert(0, str(BUNDLE))
from shared import merge as starmerge  # noqa: E402
from shared import cleanup as starcleanup  # noqa: E402
from shared import detect  # noqa: E402
from shared import system as starsystem  # noqa: E402
from shared import welcome as starwelcome  # noqa: E402
MERGEABLE = starmerge.MERGEABLE
MERGE_START = starmerge.MERGE_START
MERGE_END = starmerge.MERGE_END
RESERVED_WINDOWS = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)


def _files_version(files):
    for name in sorted(files):
        if name == "shared/commands.json" or name.endswith("/shared/commands.json"):
            try:
                version = json.loads(files[name]).get("version")
                if version:
                    return version
            except (ValueError, TypeError):
                pass
    commands_path = BUNDLE / "shared/commands.json"
    if commands_path.is_file():
        try:
            return json.loads(commands_path.read_bytes()).get("version")
        except (OSError, ValueError):
            return None
    return None


class InstallError(ValueError):
    """An installation cannot proceed while preserving the selected project."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def name_key(name):
    return unicodedata.normalize("NFC", name).casefold()


def checked_relative(name):
    if not isinstance(name, str) or not name:
        raise InstallError("Expected a project-relative filename.")
    parts = name.split("/")
    if any(part in ("", ".", "..") or part.rstrip(" .") != part
           or any(ord(char) < 32 or char in '<>:"|?*\\' for char in part)
           or RESERVED_WINDOWS.match(part) or name_key(part) == ".git"
           or name_key(part).startswith(".star-code-install-") for part in parts):
        raise InstallError(f"Unsafe installation path: {name!r}")
    return PurePosixPath(name)


def is_link(path):
    if path.is_symlink():
        return True
    if os.name == "nt" and path.exists():
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return False


def system_link(path):
    """A link the system itself keeps at the top of the disk, like macOS's /var and /tmp (to /private/...).

    Only the system can make those, so they are no sign that someone redirected the install.
    """
    if os.name == "nt" or path.parent != Path(path.anchor):
        return False
    try:
        return path.lstat().st_uid == 0
    except OSError:
        return False


def guard(path):
    for component in (*reversed(path.parents), path):
        if is_link(component) and not system_link(component):
            raise InstallError(f"Refusing a linked path component: {component.name}")


@contextmanager
def project_lock(project):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.ReleaseMutex.argtypes = kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        identity = digest(name_key(str(project)).encode())
        mutex = kernel.CreateMutexW(None, False, "Local\\StarCode-" + identity)
        if not mutex:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if kernel.WaitForSingleObject(mutex, 30000) not in (0, 0x80):
                raise InstallError("Could not acquire the project installation lock.")
            try:
                yield
            finally:
                kernel.ReleaseMutex(mutex)
        finally:
            kernel.CloseHandle(mutex)
    else:
        import fcntl
        descriptor = os.open(project, os.O_RDONLY)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
            yield
        finally:
            os.close(descriptor)


def _wrap_block(content: bytes) -> bytes:
    return starmerge.wrap_block(content)


def _split_merged(data: bytes):
    return starmerge.split_marked(data, InstallError)


def _merge_block_digest(name: str, content: bytes) -> str:
    return starmerge.block_digest(name, content, InstallError)


def _merged_digest(name: str, existing: bytes):
    return starmerge.current_digest(name, existing, InstallError)


def _merge_into(name: str, existing: bytes, content: bytes, separator: bytes) -> bytes:
    return starmerge.merge_into(name, existing, content, separator, InstallError)


def _unmerge(name: str, existing: bytes, separator: bytes) -> bytes:
    return starmerge.unmerge(name, existing, separator, InstallError)


def _new_merge_record(name: str, target: Path, content: bytes) -> dict:
    return starmerge.new_record(name, target.read_bytes(), content, InstallError)


def _atomic_write(path: Path, data: bytes):
    guard(path.parent)
    starmerge.atomic_write(path, data)


def inspect_plan(project, files):
    if not files:
        raise InstallError("The adapter produced no installation files.")
    names = {}
    directories = set()
    fingerprints = {}
    for name, data in sorted(files.items()):
        relative = checked_relative(name)
        if not isinstance(data, bytes):
            raise InstallError(f"The adapter must produce bytes for {name}")
        guard(project / relative)
        fingerprints[name] = digest(data)
        for part in [relative, *relative.parents]:
            if part == PurePosixPath("."):
                continue
            spelling = part.as_posix()
            previous = names.setdefault(name_key(spelling), spelling)
            if previous != spelling:
                raise InstallError(f"Ambiguous filename spelling: {spelling}, {previous}")
            if part != relative:
                directories.add(spelling)
    overlaps = directories.intersection(files)
    if overlaps:
        raise InstallError(f"A file is also a directory in the plan: {min(overlaps)}")
    device = project.stat().st_dev
    for name in sorted(directories):
        path = project / name
        if path.exists():
            if not path.is_dir():
                raise InstallError(f"Expected a directory at {name}")
            if path.stat().st_dev != device:
                raise InstallError(f"Installation would cross filesystems at {name}")
    return fingerprints, directories


def encode_record(record):
    return (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")


def load_record(path, adapter):
    guard(path)
    if not path.is_file():
        raise InstallError(f"Installation record is missing or inaccessible: {path.name}")
    record = json.loads(path.read_bytes())
    if not isinstance(record, dict):
        raise InstallError("Invalid installation record.")
    integrity = record.pop("integrity", None)
    if integrity != digest(encode_record(record)):
        raise InstallError("The installation record was modified. Its files have been preserved.")
    if (record.get("format") != 1 or record.get("adapter") != adapter
            or not isinstance(record.get("files"), dict)
            or not isinstance(record.get("directories"), list)):
        raise InstallError("Unexpected installation record format.")
    merged = record.get("merged_files", {})
    if not isinstance(merged, dict):
        raise InstallError("Unexpected merged file record format.")
    for name in (*record["files"], *record["directories"], *merged):
        checked_relative(name)
    return record


def read_record(path, adapter, hashes, directories, merged_hashes=None):
    record = load_record(path, adapter)
    expected_merged = merged_hashes or {}
    actual_merged = {k: v["block_digest"] for k, v in record.get("merged_files", {}).items()}
    if (record["files"] != hashes or actual_merged != expected_merged
            or any(not isinstance(name, str) or name not in directories for name in record["directories"])):
        raise InstallError("The installation record differs from this bundle. Use upgrade or the matching bundle.")
    return record


def check_files(project, hashes, allow_missing):
    missing = []
    for name, expected in hashes.items():
        path = project / name
        guard(path)
        if not path.exists() and allow_missing:
            missing.append(name)
        elif not path.is_file() or digest(path.read_bytes()) != expected:
            raise InstallError(f"Managed file missing or changed: {name}. Its contents have been preserved.")
    return missing


def check_merged_files(project, merged_records, allow_restored=False):
    """Check each merged file still holds the recorded Star Code part.

    With ``allow_restored`` (uninstall only), a file whose Star Code part is already
    gone counts as restored, so an interrupted uninstall can be retried. Those names
    are returned. A part that is present but changed still stops the operation.
    """
    restored = []
    for name, info in merged_records.items():
        path = project / name
        guard(path)
        if not path.is_file():
            raise InstallError(f"Merged instruction file is missing: {name}.")
        current = _merged_digest(name, path.read_bytes())
        if current is None and allow_restored:
            restored.append(name)
        elif current != info["block_digest"]:
            raise InstallError(f"Merged Star Code section changed in {name}. Its contents have been preserved.")
    return restored


def check_other_owners(project, adapter, hashes, directories):
    wanted = {name_key(name) for name in hashes}
    wanted_directories = {name_key(name) for name in directories}
    for path in project.glob(".star-code-install-*"):
        match = re.fullmatch(r"\.star-code-install-([a-z][a-z0-9-]*)\.(json|pending)", path.name)
        if not match or match[1] == adapter:
            continue
        receipt = project / f".star-code-install-{match[1]}.json"
        source = receipt if receipt.exists() else path / "record.json"
        foreign = load_record(source, match[1])
        foreign_names = (*foreign["files"], *foreign.get("merged_files", {}))
        for name in foreign_names:
            relative = checked_relative(name)
            if (name_key(name) in wanted or name_key(name) in wanted_directories
                    or any(name_key(str(parent)) in wanted for parent in relative.parents)):
                raise InstallError(f"Another integration owns an overlapping path: {name}")


def prepare_record(project, adapter, files, hashes, directories, merge_instructions=False):
    owned_hashes = {}
    merged_records = {}
    for name, expected in hashes.items():
        target = project / name
        if target.exists():
            if merge_instructions and name in MERGEABLE and target.is_file() and not is_link(target):
                merged_records[name] = _new_merge_record(name, target, files[name])
                continue
            raise InstallError(f"Existing file or directory blocks installation: {name}")
        owned_hashes[name] = expected
    record = {
        "format": 1,
        "adapter": adapter,
        "files": owned_hashes,
        "directories": sorted(name for name in directories if not (project / name).exists()),
    }
    version = _files_version(files)
    if version:
        record["version"] = version
    if merged_records:
        record["merged_files"] = merged_records
    return record


def check_stage(stage, hashes):
    names = sorted(hashes)
    expected = {"record.json", "writing"}
    expected.update(str(i) for i in range(len(hashes)))
    for path in stage.iterdir():
        guard(path)
        if path.name not in expected or not path.is_file():
            raise InstallError(f"Unexpected item in the pending operation: {path.name}")
        if path.name.isdecimal():
            name = names[int(path.name)]
            if digest(path.read_bytes()) != hashes[name]:
                raise InstallError(f"Pending content has changed: {name}")


def finish_stage(stage, hashes):
    check_stage(stage, hashes)
    for path in stage.iterdir():
        if path.name != "record.json":
            path.unlink()
    (stage / "record.json").unlink(missing_ok=True)
    stage.rmdir()


def complete_install(stage, receipt, cleanup, record):
    if cleanup.exists() and (not cleanup.is_file() or not cleanup.samefile(receipt)):
        raise InstallError(f"Unrecognized cleanup marker preserved: {cleanup.name}")
    if stage.exists():
        marker = stage / "record.json"
        guard(marker)
        if not stage.is_dir():
            raise InstallError("A file occupies the pending operation directory.")
        identified = (cleanup.is_file() and stage.stat().st_ino == record.get("stage_inode")
                      and ((marker.is_file() and marker.samefile(receipt)) or not any(stage.iterdir())))
        if not identified:
            raise InstallError("An unrecognized pending directory is present. Its contents have been preserved.")
        finish_stage(stage, record["files"])
    cleanup.unlink(missing_ok=True)


def _apply_merges(project, files, merged_records):
    for name, info in sorted(merged_records.items()):
        target = project / name
        guard(target)
        existing = target.read_bytes()
        if _merged_digest(name, existing) == info["block_digest"]:
            continue
        _atomic_write(target, _merge_into(name, existing, files[name], info["separator"].encode("ascii")))


def _remove_merges(project, merged_records, already_restored=()):
    unmerged = []
    for name, info in sorted(merged_records.items()):
        target = project / name
        guard(target)
        existing = target.read_bytes()
        if name in already_restored and _merged_digest(name, existing) is None:
            continue
        if _merged_digest(name, existing) != info["block_digest"]:
            raise InstallError(f"Merged Star Code section changed during removal: {name}")
        _atomic_write(target, _unmerge(name, existing, info.get("separator", "").encode("ascii")))
        unmerged.append(name)
    return unmerged


def install_files(project, stage, receipt, cleanup, files, record):
    hashes = record["files"]
    check_stage(stage, hashes)
    for i, name in enumerate(sorted(hashes)):
        target = project / name
        guard(target)
        staged = stage / str(i)
        if target.exists() and not (staged.is_file() and staged.samefile(target)):
            raise InstallError(f"An existing item blocks the pending installation: {name}")
    for name in sorted(record["directories"], key=lambda item: len(PurePosixPath(item).parts)):
        guard(project / name)
        (project / name).mkdir(exist_ok=True)
    for i, name in enumerate(sorted(hashes)):
        staged = stage / str(i)
        if not staged.exists():
            temporary = stage / "writing"
            # This private staging name belongs to the recorded pending operation.
            temporary.unlink(missing_ok=True)
            with temporary.open("xb") as stream:
                stream.write(files[name])
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(staged)
        target = project / name
        guard(target)
        if not target.exists():
            os.link(staged, target)
    _apply_merges(project, files, record.get("merged_files", {}))
    check_files(project, hashes, allow_missing=False)
    check_merged_files(project, record.get("merged_files", {}))
    marker = stage / "record.json"
    if cleanup.exists():
        if not cleanup.is_file() or not cleanup.samefile(marker):
            raise InstallError(f"Unrecognized cleanup marker preserved: {cleanup.name}")
    else:
        os.link(marker, cleanup)
    os.link(marker, receipt)
    complete_install(stage, receipt, cleanup, record)


def remove_files(project, receipt, record, missing, already_restored=()):
    removed = []
    for name, expected in sorted(record["files"].items()):
        if name in missing:
            continue
        path = project / name
        guard(path)
        if not path.is_file() or digest(path.read_bytes()) != expected:
            raise InstallError(f"File changed during removal: {name}")
        path.unlink()
        removed.append(name)
    unmerged = _remove_merges(project, record.get("merged_files", {}), already_restored)
    for name in sorted(set(record["directories"]), key=lambda item: -len(PurePosixPath(item).parts)):
        path = project / name
        guard(path)
        try:
            path.rmdir()
        except FileNotFoundError:
            pass
        except OSError as error:
            if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                raise
    receipt.unlink()
    result = {"summary": "removed", "files": removed, "already_missing": missing}
    if unmerged:
        result["restored_merged"] = unmerged
    if already_restored:
        result["already_restored_merged"] = sorted(already_restored)
    return result


def upgrade_files(project, adapter, receipt, old_record, files, hashes, directories, merge_instructions):
    old_owned = old_record["files"]
    old_merged = old_record.get("merged_files", {})
    check_files(project, old_owned, allow_missing=False)
    check_merged_files(project, old_merged)

    new_owned = {}
    new_merged = {}
    for name, expected in hashes.items():
        if name in old_merged:
            new_merged[name] = {"block_digest": _merge_block_digest(name, files[name]),
                                "separator": old_merged[name].get("separator", "")}
            continue
        target = project / name
        if name not in old_owned and target.exists():
            if merge_instructions and name in MERGEABLE and target.is_file() and not is_link(target):
                new_merged[name] = _new_merge_record(name, target, files[name])
                continue
            raise InstallError(f"Existing file or directory blocks upgrade: {name}")
        new_owned[name] = expected

    if new_owned == old_owned and new_merged == old_merged:
        return {"summary": "already up to date", "files": sorted(hashes)}

    backup_receipt = receipt.read_bytes()
    backup_owned = {name: (project / name).read_bytes() for name in old_owned}
    backup_merged = {name: (project / name).read_bytes() for name in set(old_merged) | set(new_merged)}
    created_dirs = set(old_record["directories"])
    created_dirs_now = []
    written_new_files = []

    try:
        for name in sorted(directories, key=lambda item: len(PurePosixPath(item).parts)):
            target = project / name
            guard(target)
            if not target.exists():
                target.mkdir()
                created_dirs.add(name)
                created_dirs_now.append(name)

        updated = []
        added = []
        for name, expected in sorted(new_owned.items()):
            target = project / name
            guard(target)
            if name in old_owned:
                if old_owned[name] != expected:
                    _atomic_write(target, files[name])
                    updated.append(name)
            else:
                _atomic_write(target, files[name])
                added.append(name)
                written_new_files.append(name)

        _apply_merges(project, files, new_merged)

        obsolete_merges = {k: v for k, v in old_merged.items() if k not in new_merged}
        if obsolete_merges:
            _remove_merges(project, obsolete_merges)

        removed = []
        for name in sorted(set(old_owned) - set(new_owned)):
            target = project / name
            guard(target)
            if target.exists():
                target.unlink()
                removed.append(name)

        for name in sorted(created_dirs - directories, key=lambda item: -len(PurePosixPath(item).parts)):
            target = project / name
            guard(target)
            try:
                target.rmdir()
                created_dirs.discard(name)
            except OSError:
                pass

        new_record = {
            "format": 1,
            "adapter": adapter,
            "files": new_owned,
            "directories": sorted(created_dirs),
        }
        version = _files_version(files)
        if version:
            new_record["version"] = version
        if new_merged:
            new_record["merged_files"] = new_merged
        signed = dict(new_record, integrity=digest(encode_record(new_record)))
        _atomic_write(receipt, encode_record(signed))
        check_files(project, new_owned, allow_missing=False)
        check_merged_files(project, new_merged)
    except BaseException:
        for name in written_new_files:
            if name not in backup_owned:
                (project / name).unlink(missing_ok=True)
        for name in sorted(old_record["directories"], key=lambda item: len(PurePosixPath(item).parts)):
            (project / name).mkdir(exist_ok=True)
        for name, raw_bytes in sorted(backup_owned.items()):
            target = project / name
            target.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(target, raw_bytes)
        for name, raw_bytes in sorted(backup_merged.items()):
            _atomic_write(project / name, raw_bytes)
        for name in sorted(created_dirs_now, key=lambda item: -len(PurePosixPath(item).parts)):
            try:
                (project / name).rmdir()
            except OSError as rm_err:
                if rm_err.errno not in (errno.ENOTEMPTY, errno.ENOENT):
                    raise
        _atomic_write(receipt, backup_receipt)
        raise

    return {
        "summary": "upgraded",
        "files": sorted(hashes),
        "added": added,
        "updated": updated,
        "removed": removed,
        "merged": sorted(new_merged),
    }


def apply(project: Path, adapter: str, files: dict[str, bytes], operation: str,
          *, merge_instructions: bool = False, scope: str = "project") -> dict:
    if operation not in ("install", "preview", "upgrade", "uninstall"):
        raise InstallError("Unknown installation operation.")
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,62}", adapter):
        raise InstallError("Invalid adapter identifier.")
    project = Path(project).absolute()
    guard(project)
    if scope == "global":
        if project != global_root():
            raise InstallError("A global install goes into your home folder.")
        if ".." in project.parts or not project.is_dir() or project.parent == project:
            raise InstallError("Your home folder could not be found.")
    elif (".." in project.parts or not project.is_dir() or project.parent == project
          or project in (Path.home(), global_root())):
        raise InstallError("Choose an existing project directory below a filesystem root and separate from your home "
                           "directory. To install for every project, run the install without a project (global).")
    if project == BUNDLE or project in BUNDLE.parents:
        raise InstallError("Choose a project separate from the bundle.")
    receipt = project / f".star-code-install-{adapter}.json"
    stage = project / f".star-code-install-{adapter}.pending"
    cleanup = project / f".star-code-install-{adapter}.cleanup"
    with project_lock(project):
        hashes, directories = inspect_plan(project, files)
        check_other_owners(project, adapter, hashes, directories)
        guard(receipt)
        guard(stage)
        guard(cleanup)
        if receipt.exists():
            if operation == "uninstall":
                record = load_record(receipt, adapter)
                missing = check_files(project, record["files"], allow_missing=True)
                restored = check_merged_files(project, record.get("merged_files", {}), allow_restored=True)
                complete_install(stage, receipt, cleanup, record)
                return remove_files(project, receipt, record, missing, restored)
            if operation == "upgrade":
                old_record = load_record(receipt, adapter)
                complete_install(stage, receipt, cleanup, old_record)
                return upgrade_files(project, adapter, receipt, old_record, files, hashes, directories, merge_instructions)
            merged_expected = {}
            old_peek = load_record(receipt, adapter)
            for name in old_peek.get("merged_files", {}):
                if name in files:
                    merged_expected[name] = _merge_block_digest(name, files[name])
            owned_expected = {k: v for k, v in hashes.items() if k not in merged_expected}
            record = read_record(receipt, adapter, owned_expected, directories, merged_expected)
            check_files(project, record["files"], allow_missing=False)
            check_merged_files(project, record.get("merged_files", {}))
            if operation != "preview":
                complete_install(stage, receipt, cleanup, record)
            return {"summary": "already installed", "files": sorted(hashes)}
        if operation == "upgrade":
            raise InstallError("No existing installation to upgrade. Run install instead.")
        if stage.exists():
            if not stage.is_dir():
                raise InstallError("An existing item occupies the pending operation directory.")
            marker = stage / "record.json"
            guard(marker)
            if not marker.is_file():
                raise InstallError(f"Cannot establish ownership of {stage.name}: record.json is missing. "
                                   "Inspect the preserved directory and move it aside if appropriate before retrying.")
            record = read_record(marker, adapter, hashes, directories)
            if operation == "uninstall":
                raise InstallError("An install was interrupted. Retry install with the same bundle before removal.")
            if operation == "preview":
                return {"summary": "pending install", "files": sorted(hashes)}
        else:
            if cleanup.exists():
                raise InstallError(f"Unrecognized cleanup marker preserved: {cleanup.name}")
            if operation == "uninstall":
                return {"summary": "no installation", "files": []}
            record = prepare_record(project, adapter, files, hashes, directories, merge_instructions=merge_instructions)
            if operation == "preview":
                out = {"summary": "ready to install", "files": sorted(hashes)}
                if record.get("merged_files"):
                    out["merged"] = sorted(record["merged_files"])
                return out
            stage.mkdir(mode=0o700)
            record["stage_inode"] = stage.stat().st_ino
            marker = stage / "record.json"
            try:
                with marker.open("xb") as stream:
                    marker_data = dict(record, integrity=digest(encode_record(record)))
                    stream.write(encode_record(marker_data))
                    stream.flush()
                    os.fsync(stream.fileno())
                probe = stage / "writing"
                os.link(marker, probe)
                probe.unlink()
            except OSError as error:
                (stage / "writing").unlink(missing_ok=True)
                marker.unlink(missing_ok=True)
                stage.rmdir()
                raise InstallError(f"Could not prepare a recoverable install. The project filesystem must support hard links: {error}") from error
        install_files(project, stage, receipt, cleanup, files, record)
        out = {"summary": "installed", "files": sorted(hashes)}
        if record.get("merged_files"):
            out["merged"] = sorted(record["merged_files"])
        return out


ASK = "Star Code will back up and remove these before it installs. Would you allow that?"

# Shown once an install finishes: how to add your own private terms, and what Star Code does with them.
PRIVATE_TERMS_PROMISE = (
    "The list is used only to find and remove those terms from your project's files before anything is published. "
    "Everything runs on this computer. Star Code never uploads, sends, shares or records the list or what it finds. "
    "It stays in your home folder, outside every project, locked with a key in your system's own vault where there "
    "is one, and is never committed. Your AI assistant can't read it: Star Code blocks that.")


def private_terms_steps(files: dict, scope: str, root=None) -> dict:
    """Step-by-step instructions for adding your own private terms, using the starcode.py this install put in place."""
    from shared import system
    cli = next((name for name in sorted(files) if name.endswith("starcode.py")), "starcode.py")
    if root is not None:
        cli = str(Path(root).absolute() / cli)
    elif scope == "global":
        cli = str(global_root() / cli)
    # The list is one list for your whole computer, kept in ~/.star-code, so these commands name no project.
    run = f'{system.python()} -B "{cli}"'
    return {
        "title": "Keep your own details out of what you publish",
        "starcode": cli,
        "one_list": "This is one list for your whole computer, kept in ~/.star-code in your home folder. Every "
                    "project and every coding agent uses the same list, whichever folder you run the command in.",
        "why": "Star Code's privacy check finds common secrets by itself, but it can't know your name, your email "
               "addresses or other details that are yours. List them once and every push and release is checked for them.",
        "steps": [
            f"1. Open your private-terms list in your own text editor: type /star-privacy in your coding agent, or run "
            f"{run} privacy terms edit. You can open it to view or change it any time this way.",
            "2. At the bottom of the file, below the line that says TYPE YOUR TERMS BELOW THIS LINE, add one term per line: your full name, each email address, usernames, a street address, a company "
            "name. Save and close. The list is locked again each time you save.",
            f"3. Check it: {run} privacy status (where it is, whether it is locked and how many entries, never the entries).",
            f"4. See it work on fake data: {run} privacy test",
            "5. That's it. Before every commit and push, Star Code checks for your terms. If it finds one, it opens a "
            "short review in your editor where you choose keep out, allow for this session, or never (added to your list). "
            "When nothing is found it says so. Your agent only sees counts, never the details.",
        ],
        "promise": PRIVATE_TERMS_PROMISE,
        "details": "PRIVACY.md",
    }


def private_terms_editor_wanted(first: bool, has_terms: bool, shown: bool = True) -> bool:
    """Whether a finished install opens the private-terms list: on that app's first install, until the list has
    really come up for that app once (an earlier build could report it open when it was not), and while it is
    empty."""
    return first or not has_terms or not shown


def open_private_terms_after_install(cli, first: bool = False, app: str = "") -> str:
    """Open your private-terms list in your own text editor once an install finishes, on every agent.

    On each app's first finished install (``first``), even when the list already has terms from another app, so
    every app behaves the same; on a later install only while the list is still empty. Never in the tests or where
    no editor can be shown (no desktop, SSH, CI). It opens in a helper process from the copy just installed, and
    the install waits a few seconds for the helper to say the editor really came up.

    Returns "opened", "later" (it could not show from inside the app, so the app's next session opens it, see
    shared/hooks.py) or "" (not wanted, or no desktop at all).
    """
    if os.environ.get("STAR_CODE_TEST_QUIET"):
        return ""
    from shared import hooks, private_terms
    try:
        shown_before = not app or app in private_terms.shown_apps()
        if not private_terms_editor_wanted(first, bool(private_terms.load()[0]), shown_before):
            return ""
        if os.environ.get("STAR_CODE_NO_EDITOR") or os.environ.get("CI"):
            return ""
        installed = Path(cli).parent
        if not (installed / "shared" / "private_terms.py").is_file():
            return ""
        if private_terms.editor_command(private_terms.editor_copy()) is not None:
            private_terms.clear_editor_status()
            hooks.launch_editor([sys.executable, "-B", "-c", hooks.EDIT_HELPER, str(installed)])
            if private_terms.wait_for_editor(EDITOR_WAIT_SECONDS):
                if app:
                    private_terms.mark_shown(app)
                return "opened"
    except (OSError, ValueError):
        pass
    if app:
        private_terms.set_pending(app, True)
        return "later"
    return ""


def remove_private_terms_if_last() -> dict:
    """After a global uninstall, delete your private-terms list and its vault key once no agent has Star Code."""
    others = sorted(p.name for p in global_root().glob(".star-code-install-*.json"))
    if others:
        return {"kept": True, "reason": "Star Code is still installed for another agent", "receipts": others}
    from shared import private_terms
    return dict(private_terms.wipe(), kept=False)


def global_root() -> Path:
    """The home folder a global install goes into (STAR_CODE_HOME when set, as in the tests)."""
    return starcleanup.home().absolute()


def clean_apply(project, adapter: str, files: dict[str, bytes], operation: str,
                merge_instructions: bool = False, approve: str | None = None, scope: str = "project",
                workspace=None) -> dict:
    """Preview or install as a clean install: list, back up and remove what overlaps first, after one yes."""
    def run(operation):
        return apply(project, adapter, files, operation, merge_instructions=merge_instructions, scope=scope)

    where = "--global" if scope == "global" else "."
    if operation == "check":
        return run("preview")
    if operation not in ("preview", "install"):
        return run(operation)
    project = Path(project).absolute()
    receipt = project / f".star-code-install-{adapter}.json"
    previous = None
    identical = False
    if receipt.is_file() and not receipt.is_symlink():
        try:
            peek = run("preview")
        except InstallError:
            peek = None
        identical = peek is not None and peek.get("summary") == "already installed"
        # Every install is a clean one: the earlier copy is backed up and taken out, even when it matches, so
        # nothing stale or doubled is left behind. It is on the one list the install asks about, like everything
        # else it removes. "check" (used after an install to confirm it) still says "already installed".
        if True:
            try:
                previous = json.loads(receipt.read_bytes())
            except ValueError as error:
                raise InstallError("The earlier installation receipt cannot be read.") from error
            if not isinstance(previous, dict) or not isinstance(previous.get("files"), dict):
                raise InstallError("The earlier installation receipt has an unexpected layout.")
    # A global install also checks the folder it is run from for a clashing per-project install.
    workspace = (Path(workspace) if workspace is not None else Path.cwd()) if scope == "global" else None
    items = starcleanup.plan(adapter, project, files, previous, workspace)
    if not items:
        return run(operation)
    code = starcleanup.approval(items)
    asked = {"needs_your_yes": starcleanup.summary(items), "ask": ASK, "approval": code}
    if operation == "preview" or approve != code:
        if operation == "install" and approve is not None:
            raise InstallError("The approval code does not match this list. Preview again and ask again.")
        if previous and identical:
            out = {"summary": "ready to reinstall", "files": sorted(files), "replaces": previous.get("version", "unknown")}
        elif previous:
            out = {"summary": "ready to replace", "files": sorted(files), "replaces": previous.get("version", "unknown")}
        else:
            try:
                out = run("preview")
            except InstallError:
                out = {"summary": "ready to install", "files": sorted(files)}
        out.update(asked)
        if operation == "install":
            out["summary"] = "waiting for your yes"
        return out
    done = starcleanup.clear(adapter, project, items, previous, files)
    try:
        out = run("install")
    except InstallError as error:
        raise InstallError(f"{error} Everything Star Code removed is saved in {done['backup_folder']}. "
                           f"To put it back, run: install.py restore {adapter} {where} --backup {done['backup']}") from error
    out.update(backup=done["backup_folder"], removed=done["removed"],
               restore=f"install.py restore {adapter} {where} --backup {done['backup']}")
    if previous:
        out["replaced"] = previous.get("version", "unknown")
        if identical and out.get("summary") == "installed":
            out["summary"] = "reinstalled"
    return out


# An agent that runs install.py itself, not through the setup recipe, gets the same instruction the recipe gives.
SHOW_FIRST = ("SHOW EXACTLY: start your reply with all of welcome_screen, every line as given, in a plain text "
              "block, before anything else. Do not shorten it, summarise it or show only its title. Then report the "
              "result, and say in one sentence whether the private-terms list opened or opens at the next session.")
FINISHED = ("installed", "reinstalled", "replaced", "upgraded")
# How long an install waits for the editing helper to say the editor really came up.
EDITOR_WAIT_SECONDS = 6.0


def main(argv=None):
    registry = json.loads((BUNDLE / "adapters/registry.json").read_bytes())["adapters"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["preview", "check", "install", "upgrade", "uninstall", "backups", "restore"])
    parser.add_argument("adapter", choices=registry)
    parser.add_argument("project", type=Path, nargs="?",
                        help="a project folder, to install into that project only; leave it out to install globally")
    parser.add_argument("--global", dest="global_install", action="store_true",
                        help="install once for every project, in the coding app's folders in your home folder (the default "
                             "when no project is named)")
    merge = parser.add_mutually_exclusive_group()
    merge.add_argument("--merge-instructions", dest="merge_instructions", action="store_true", default=True,
                       help="Default. When CLAUDE.md, AGENTS.md or .claude/settings.json already exists, add a marked "
                            "Star Code section (or Star Code hook entries) and keep everything else.")
    merge.add_argument("--no-merge-instructions", dest="merge_instructions", action="store_false",
                       help="Stop instead when one of those files already exists.")
    parser.add_argument("--foundations-only", action="store_true",
                        help="Load only Code Privacy, Code Bounds and Plain English in the always-on startup rule (leaving onboarding in cross-code and /start).")
    parser.add_argument("--approve", metavar="CODE",
                        help="the approval code from preview, given only after the user says yes to its list")
    parser.add_argument("--backup", metavar="NAME", help="with restore: the backup to put back, from backups")
    parser.add_argument("--workspace", type=Path, metavar="FOLDER",
                        help="with a global install: the folder you work in, checked for a clashing per-project "
                             "install (default: the current folder)")
    parser.add_argument("--for-another-app", dest="another_app", action="store_true",
                        help="the person asked to install for an app other than the one this runs in (DACI's Detect "
                             "step otherwise stops on that mismatch)")
    args = parser.parse_args(argv)
    if args.global_install and args.project is not None:
        parser.error("name a project or --global, not both")
    scope = "project" if args.project is not None else "global"
    if scope == "global":
        args.project = global_root()
    try:
        if scope == "global" and args.adapter == "manual":
            raise InstallError("The manual adapter installs into a project only. Name the project folder.")
        if args.operation == "backups":
            result = {"backups": starcleanup.list_backups(args.project)}
        elif args.operation == "restore":
            if not args.backup:
                raise InstallError("Name the backup to restore with --backup. Run backups to list them.")
            with project_lock(Path(args.project).absolute()):
                result = starcleanup.restore(args.project, args.backup)
        else:
            # DACI: Detect the app and the system and Announce them before anything is cleaned or installed.
            detected = detect.check(args.adapter, another_app=args.another_app) if args.operation in (
                "preview", "install", "upgrade") else {}
            adapter = importlib.import_module(f"adapters.{args.adapter}")
            options = {"scope": "global"} if scope == "global" else {}
            rendered = adapter.render(BUNDLE, include_onboarding=not args.foundations_only, **options)
            result = clean_apply(args.project, args.adapter, rendered, args.operation,
                                 merge_instructions=args.merge_instructions, approve=args.approve, scope=scope,
                                 workspace=args.workspace)
            result["scope"] = scope
            if detected:
                result = {**detected, **result}
            first = (args.operation in ("install", "upgrade") and result.get("summary") in FINISHED
                     and args.adapter in starwelcome.APPS and starwelcome.first_time(args.adapter, global_root()))
            if first:
                # The end of DACI: the first finished install for an app opens with the welcome screen, after the
                # clean-up and the install. Later installs show only the short summary.
                commands = [PurePosixPath(name).stem for name in rendered if "/commands/" in f"/{name}"
                            and name.endswith(".md")]
                shown = starwelcome.screen(args.adapter, starsystem.NAMES[starsystem.current()], commands,
                                           starwelcome.terminal_width())
                result = {"show_first": SHOW_FIRST, "welcome_screen": shown, **result}
                starwelcome.mark_welcomed(args.adapter, global_root())
                if sys.stdout.isatty():  # a person running this in a terminal sees the screen itself
                    print(shown + "\n")
            if args.operation == "uninstall" and scope == "global" and result.get("summary") == "removed":
                if hasattr(adapter, "finish_global_uninstall"):
                    result["codex"] = adapter.finish_global_uninstall()
                result["private_terms"] = remove_private_terms_if_last()
                if args.adapter in starwelcome.APPS:
                    # The next install after Star Code's own uninstall is a first install again.
                    starwelcome.forget_welcomed(args.adapter, global_root())
            if (args.operation in ("install", "upgrade") and scope == "global"
                    and result.get("summary") in ("installed", "reinstalled", "replaced", "upgraded", "already installed", "already up to date")
                    and hasattr(adapter, "finish_global_install")):
                # Codex: the files only list Star Code; Codex's own install puts it in use (see adapters/chatgpt.py).
                version = json.loads((BUNDLE / "plugin.json").read_bytes())["version"]
                result["codex"] = adapter.finish_global_install(version)
            if args.operation == "install" and result.get("summary") in ("installed", "reinstalled", "replaced"):
                result["private_terms"] = private_terms_steps(
                    rendered, scope, global_root() if scope == "global" else args.project)
                shown = open_private_terms_after_install(result["private_terms"]["starcode"], first=first,
                                                         app=args.adapter if args.adapter in starwelcome.APPS else "")
                if shown == "opened":
                    result["private_terms"]["opened"] = (
                        "Your private-terms list is open in your text editor now. Type your terms at the bottom, "
                        "below the line that says TYPE YOUR TERMS BELOW THIS LINE, then save and close.")
                elif shown == "later":
                    name = detect.APPS.get(args.adapter, "the app")
                    result["private_terms"]["opens_next_session"] = (
                        f"Your text editor could not be opened from inside {name} just now, so your private-terms "
                        f"list was not shown. It opens by itself when you start your next {name} session after "
                        "restarting it. You can also open it any time with the first step below.")
                # EXPERIMENTAL-ONLY (remove before main, with the start gate block in selftest.py):
                import selftest
                if selftest.EXPERIMENTAL_SELFTEST_AFTER_INSTALL:
                    try:
                        result["self_test"] = selftest.after_install(args.adapter, sys.stdin.isatty() and sys.stdout.isatty())
                    except (KeyError, RuntimeError) as error:
                        # The install itself is done; a self-test that cannot start must not undo or hide that.
                        result["self_test"] = {"started": False, "error": str(error)}
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"Installation stopped: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
