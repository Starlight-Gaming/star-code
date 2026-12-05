"""Preview, install, upgrade and remove project-local integration files."""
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
MERGEABLE = frozenset({"AGENTS.md"})
MERGE_START = b"<!-- star-code:start -->\n"
MERGE_END = b"\n<!-- star-code:end -->\n"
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


def guard(path):
    for component in (*reversed(path.parents), path):
        if is_link(component):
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
    return MERGE_START + content.rstrip(b"\n") + MERGE_END


def _split_merged(data: bytes):
    start = data.find(MERGE_START)
    if start == -1:
        return None
    if data.find(MERGE_START, start + len(MERGE_START)) != -1:
        raise InstallError("Multiple Star Code start markers found; preserving file.")
    end = data.find(MERGE_END, start + len(MERGE_START))
    if end == -1 or data.find(MERGE_END, end + len(MERGE_END)) != -1:
        raise InstallError("Malformed Star Code markers found; preserving file.")
    end_stop = end + len(MERGE_END)
    return data[:start], data[start:end_stop], data[end_stop:]


def _atomic_write(path: Path, data: bytes):
    temporary = path.with_name(f".{path.name}.star-code-tmp")
    guard(temporary)
    if temporary.exists():
        temporary.unlink()
    try:
        with temporary.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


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


def check_merged_files(project, merged_records):
    for name, info in merged_records.items():
        path = project / name
        guard(path)
        if not path.is_file():
            raise InstallError(f"Merged instruction file is missing: {name}.")
        split = _split_merged(path.read_bytes())
        if split is None or digest(split[1]) != info["block_digest"]:
            raise InstallError(f"Merged Star Code section changed in {name}. Its contents have been preserved.")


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
                existing = target.read_bytes()
                if MERGE_START in existing or MERGE_END in existing:
                    raise InstallError(f"Existing Star Code markers already present in {name}.")
                sep = b"\n\n" if existing and not existing.endswith(b"\n") else (b"\n" if existing else b"")
                block = _wrap_block(files[name])
                merged_records[name] = {"block_digest": digest(block), "separator": sep.decode("ascii")}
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
        split = _split_merged(existing)
        block = _wrap_block(files[name])
        if split is not None:
            if digest(split[1]) == info["block_digest"]:
                continue
            updated = split[0] + block + split[2]
        else:
            sep = info["separator"].encode("ascii")
            updated = existing + sep + block
        _atomic_write(target, updated)


def _remove_merges(project, merged_records):
    unmerged = []
    for name, info in sorted(merged_records.items()):
        target = project / name
        guard(target)
        existing = target.read_bytes()
        split = _split_merged(existing)
        if split is None or digest(split[1]) != info["block_digest"]:
            raise InstallError(f"Merged Star Code section changed during removal: {name}")
        prefix, _, suffix = split
        sep = info.get("separator", "").encode("ascii")
        if sep and not suffix and prefix.endswith(sep):
            prefix = prefix[:-len(sep)]
        _atomic_write(target, prefix + suffix)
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


def remove_files(project, receipt, record, missing):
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
    unmerged = _remove_merges(project, record.get("merged_files", {}))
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
            block = _wrap_block(files[name])
            new_merged[name] = {"block_digest": digest(block), "separator": old_merged[name].get("separator", "")}
            continue
        target = project / name
        if name not in old_owned and target.exists():
            if merge_instructions and name in MERGEABLE and target.is_file() and not is_link(target):
                existing = target.read_bytes()
                if MERGE_START in existing or MERGE_END in existing:
                    raise InstallError(f"Existing Star Code markers already present in {name}.")
                sep = b"\n\n" if existing and not existing.endswith(b"\n") else (b"\n" if existing else b"")
                block = _wrap_block(files[name])
                new_merged[name] = {"block_digest": digest(block), "separator": sep.decode("ascii")}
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
          *, merge_instructions: bool = False) -> dict:
    if operation not in ("install", "preview", "upgrade", "uninstall"):
        raise InstallError("Unknown installation operation.")
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,62}", adapter):
        raise InstallError("Invalid adapter identifier.")
    project = Path(project).absolute()
    guard(project)
    if ".." in project.parts or not project.is_dir() or project.parent == project or project == Path.home():
        raise InstallError("Choose an existing project directory below a filesystem root and separate from your home directory.")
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
                check_merged_files(project, record.get("merged_files", {}))
                complete_install(stage, receipt, cleanup, record)
                return remove_files(project, receipt, record, missing)
            if operation == "upgrade":
                old_record = load_record(receipt, adapter)
                complete_install(stage, receipt, cleanup, old_record)
                return upgrade_files(project, adapter, receipt, old_record, files, hashes, directories, merge_instructions)
            merged_expected = {}
            old_peek = load_record(receipt, adapter)
            for name in old_peek.get("merged_files", {}):
                if name in files:
                    merged_expected[name] = digest(_wrap_block(files[name]))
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


def main(argv=None):
    registry = json.loads((BUNDLE / "adapters/registry.json").read_bytes())["adapters"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["preview", "install", "upgrade", "uninstall"])
    parser.add_argument("adapter", choices=registry)
    parser.add_argument("project", type=Path, help="existing project directory")
    parser.add_argument("--merge-instructions", action="store_true",
                        help="When an existing AGENTS.md blocks install/upgrade, append a delimited Star Code section while preserving existing text.")
    parser.add_argument("--foundations-only", action="store_true",
                        help="Load only Code Privacy, Code Bounds and Plain English in the always-on startup rule (leaving onboarding in cross-code and /start).")
    args = parser.parse_args(argv)
    try:
        adapter = importlib.import_module(f"adapters.{args.adapter}")
        rendered = adapter.render(BUNDLE, include_onboarding=not args.foundations_only)
        result = apply(args.project, args.adapter, rendered, args.operation,
                       merge_instructions=args.merge_instructions)
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"Installation stopped: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
