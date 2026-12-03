"""Preview, install and remove project-local integration files."""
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
from pathlib import Path, PurePosixPath, PureWindowsPath

sys.dont_write_bytecode = True
BUNDLE = Path(__file__).resolve().parent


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
           or PureWindowsPath(part).is_reserved() or name_key(part) == ".git"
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
    return record


def read_record(path, adapter, hashes, directories):
    record = load_record(path, adapter)
    if (record["files"] != hashes or any(not isinstance(name, str) or name not in directories
                                          for name in record["directories"])):
        raise InstallError("The installation record differs from this bundle. Use the matching bundle or inspect the record.")
    return record


def encode_record(record):
    return (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")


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
        for name in foreign["files"]:
            relative = checked_relative(name)
            if (name_key(name) in wanted or name_key(name) in wanted_directories
                    or any(name_key(str(parent)) in wanted for parent in relative.parents)):
                raise InstallError(f"Another integration owns an overlapping path: {name}")


def prepare_record(project, adapter, hashes, directories):
    for name in hashes:
        if (project / name).exists():
            raise InstallError(f"Existing file or directory blocks installation: {name}")
    return {"format": 1, "adapter": adapter, "files": hashes,
            "directories": sorted(name for name in directories if not (project / name).exists())}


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


def install_files(project, stage, receipt, cleanup, files, record):
    hashes = record["files"]
    check_stage(stage, hashes)
    for i, name in enumerate(sorted(files)):
        target = project / name
        guard(target)
        staged = stage / str(i)
        if target.exists() and not (staged.is_file() and staged.samefile(target)):
            raise InstallError(f"An existing item blocks the pending installation: {name}")
    for name in sorted(record["directories"], key=lambda item: len(PurePosixPath(item).parts)):
        guard(project / name)
        (project / name).mkdir(exist_ok=True)
    for i, name in enumerate(sorted(files)):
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
    check_files(project, hashes, allow_missing=False)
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
    return {"summary": "removed", "files": removed, "already_missing": missing}


def apply(project: Path, adapter: str, files: dict[str, bytes], operation: str) -> dict:
    if operation not in ("install", "preview", "uninstall"):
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
            record = read_record(receipt, adapter, hashes, directories)
            missing = check_files(project, hashes, allow_missing=operation == "uninstall")
            if operation != "preview":
                complete_install(stage, receipt, cleanup, record)
            if operation == "uninstall":
                return remove_files(project, receipt, record, missing)
            return {"summary": "already installed", "files": sorted(hashes)}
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
            record = prepare_record(project, adapter, hashes, directories)
            if operation == "preview":
                return {"summary": "ready to install", "files": sorted(hashes)}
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
        return {"summary": "installed", "files": sorted(hashes)}


def main(argv=None):
    registry = json.loads((BUNDLE / "adapters/registry.json").read_bytes())["adapters"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["preview", "install", "uninstall"])
    parser.add_argument("adapter", choices=registry)
    parser.add_argument("project", type=Path, help="existing project directory")
    args = parser.parse_args(argv)
    try:
        adapter = importlib.import_module(f"adapters.{args.adapter}")
        result = apply(args.project, args.adapter, adapter.render(BUNDLE), args.operation)
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"Installation stopped: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
