"""User-controlled official release checks, upgrades, version selection and verified rollback."""

from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import re
import socket
import stat
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

OFFICIAL_SITE_PREFIX = "https://starlight-gaming.github.io/star-code/"
OFFICIAL_CATALOG_URL = OFFICIAL_SITE_PREFIX + "releases.json"
OFFICIAL_GITHUB_PREFIX = "https://github.com/Starlight-Gaming/star-code/releases/download/"
OFFICIAL_GITHUB_CDN = (
    "https://objects.githubusercontent.com/",
    "https://release-assets.githubusercontent.com/",
)
MAX_CATALOG_BYTES = 512 * 1024
MAX_ARCHIVE_BYTES = 16 * 1024 * 1024
try:
    from shared import merge as starmerge
except ImportError:  # Loaded by path from inside shared/.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from shared import merge as starmerge

MERGEABLE = starmerge.MERGEABLE
MERGE_START = starmerge.MERGE_START
MERGE_END = starmerge.MERGE_END
RESERVED_WINDOWS = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)", re.I)

RESTART_NOTES = {
    "antigravity": "Start a fresh project conversation in Antigravity (and confirm Star Code is enabled under Installed plugins).",
    "chatgpt": "Start a fresh chat in Codex or ChatGPT Desktop so the updated project instructions load.",
    "claude": "Start a fresh local code session in Claude Desktop or Claude Code so the updated commands and rules load.",
    "opencode": "Start a fresh session in OpenCode Desktop or the OpenCode terminal client so the updated commands load.",
    "manual": "Re-paste or update the Star Code instruction block in your host settings if you copied it manually, then start a fresh chat.",
}

ADAPTER_CAPABILITIES = {
    "antigravity": {"native_picker": "ask_question", "slash_commands": True, "fallback": "plain-text choices"},
    "chatgpt": {"native_picker": "request_user_input", "slash_commands": False, "fallback": "plain-text choices (Star Code update / upgrade / versions)"},
    "claude": {"native_picker": "AskUserQuestion", "slash_commands": True, "fallback": "plain-text choices (/star-update, /star-upgrade, /star-versions)"},
    "opencode": {"native_picker": "question", "slash_commands": True, "fallback": "plain-text choices (/star-update, /star-upgrade, /star-versions)"},
    "manual": {"native_picker": None, "slash_commands": False, "fallback": "plain-text CLI (starcode.py --project . update | upgrade | versions)"},
}


class ReleaseError(ValueError):
    """A release check, verification or lifecycle change could not proceed safely."""


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _name_key(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def _checked_relative(name: str) -> PurePosixPath:
    if not isinstance(name, str) or not name:
        raise ReleaseError("Expected a project-relative filename.")
    parts = name.split("/")
    if any(
        part in ("", ".", "..")
        or part.rstrip(" .") != part
        or any(ord(ch) < 32 or ch in '<>:"|?*\\' for ch in part)
        or RESERVED_WINDOWS.match(part)
        or _name_key(part) == ".git"
        or _name_key(part).startswith(".star-code-install-")
        for part in parts
    ):
        raise ReleaseError(f"Unsafe project-relative path: {name!r}")
    return PurePosixPath(name)


def _is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    if os.name == "nt" and path.exists():
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return False


def _system_link(path: Path) -> bool:
    """A link the system keeps at the top of the disk, like macOS's /var and /tmp. Only the system makes those."""
    if os.name == "nt" or path.parent != Path(path.anchor):
        return False
    try:
        return path.lstat().st_uid == 0
    except OSError:
        return False


def _guard(path: Path) -> None:
    for component in (*reversed(path.parents), path):
        if _is_link(component) and not _system_link(component):
            raise ReleaseError(f"Refusing a linked path component: {component.name}")


def _encode_record(record: dict) -> bytes:
    return (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _atomic_write(path: Path, data: bytes) -> None:
    _guard(path.parent)
    starmerge.atomic_write(path, data)


@contextmanager
def _project_lock(project: Path):
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.ReleaseMutex.argtypes = kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        identity = _digest(_name_key(str(project)).encode())
        mutex = kernel.CreateMutexW(None, False, "Local\\StarCode-" + identity)
        if not mutex:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if kernel.WaitForSingleObject(mutex, 30000) not in (0, 0x80):
                raise ReleaseError("Could not acquire the project installation lock.")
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


def parse_version(text: str) -> tuple:
    """Parse 2-part (v0.2) or 3-part SemVer (0.2.0, 0.1.0-beta.3) into a sortable tuple."""
    match = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?(?:-([0-9A-Za-z.-]+))?", str(text).strip())
    if not match:
        raise ReleaseError(f"Unrecognized version format: {text!r}")
    major, minor = int(match.group(1)), int(match.group(2))
    patch = int(match.group(3)) if match.group(3) is not None else 0
    pre = match.group(4)
    if pre is None:
        return (major, minor, patch, 1, ())
    parts = tuple((0, int(p)) if p.isdigit() else (1, p) for p in pre.split("."))
    return (major, minor, patch, 0, parts)


def _display_version(entry: dict) -> str:
    return str(entry.get("display_version") or entry["version"])


def parse_python_version(text: str) -> tuple[int, ...]:
    parts = [int(p) for p in str(text).strip().split(".")]
    if len(parts) < 2:
        raise ReleaseError(f"Invalid min_python specification: {text!r}")
    return tuple(parts)


def load_receipt(path: Path, adapter: str) -> dict:
    _guard(path)
    if not path.is_file():
        raise ReleaseError(f"Installation receipt is missing: {path.name}")
    record = json.loads(path.read_bytes())
    if not isinstance(record, dict):
        raise ReleaseError("Invalid installation receipt.")
    integrity = record.pop("integrity", None)
    if integrity != _digest(_encode_record(record)):
        raise ReleaseError("The installation receipt was modified. Existing files were preserved.")
    if (
        record.get("format") != 1
        or record.get("adapter") != adapter
        or not isinstance(record.get("files"), dict)
        or not isinstance(record.get("directories"), list)
    ):
        raise ReleaseError("Unexpected installation receipt format.")
    merged = record.get("merged_files", {})
    if not isinstance(merged, dict):
        raise ReleaseError("Unexpected merged_files receipt format.")
    for name in (*record["files"], *record["directories"], *merged):
        _checked_relative(name)
    return record


def detect_installations(project: Path) -> list[dict]:
    """Read-only inspection of installed Star Code adapters in a project."""
    project = Path(project).absolute()
    _guard(project)
    found = []
    for path in sorted(project.glob(".star-code-install-*.json")):
        match = re.fullmatch(r"\.star-code-install-([a-z][a-z0-9-]*)\.json", path.name)
        if not match:
            continue
        adapter = match.group(1)
        record = load_receipt(path, adapter)
        version = record.get("version")
        if not version:
            for rel in sorted(record["files"]):
                if rel.endswith("/shared/commands.json") or rel == "shared/commands.json":
                    cmd_path = project / rel
                    if cmd_path.is_file() and not _is_link(cmd_path):
                        try:
                            version = json.loads(cmd_path.read_bytes()).get("version")
                        except (OSError, ValueError):
                            version = None
                    break
        found.append({
            "adapter": adapter,
            "version": version or "unknown",
            "receipt": path.name,
            "managed_files": len(record["files"]),
            "merged_files": sorted(record.get("merged_files", {})),
            "capabilities": ADAPTER_CAPABILITIES.get(adapter, ADAPTER_CAPABILITIES["manual"]),
        })
    return found


def _home() -> Path:
    value = os.environ.get("STAR_CODE_HOME")
    return (Path(value) if value else Path.home()).absolute()


def install_root(project: Path, adapter: str | None = None) -> tuple[Path, str | None]:
    """Where the Star Code to update is installed, and which adapter, for a project with no install of its own.

    A project with its own install is updated there. Otherwise the global install (one install in the home
    folder for every project) is. With more than one app installed globally, the one whose copy of Star
    Code is running is chosen, so /star-update in Claude Code updates the Claude Code install.
    """
    project = Path(project).absolute()
    if any(project.glob(".star-code-install-*.json")):
        return project, adapter
    home = _home()
    if project == home or not any(home.glob(".star-code-install-*.json")):
        return project, adapter
    if adapter is None:
        running = Path(__file__).resolve().parent.parent / "starcode.py"
        for path in sorted(home.glob(".star-code-install-*.json")):
            match = re.fullmatch(r"\.star-code-install-([a-z][a-z0-9-]*)\.json", path.name)
            try:
                files = json.loads(path.read_bytes()).get("files", {})
                name = running.relative_to(home.resolve()).as_posix()
            except (OSError, ValueError, AttributeError):
                continue
            if match and name in files:
                adapter = match.group(1)
    return home, adapter


def _select_installation(project: Path, adapter: str | None) -> tuple[dict | None, str | None, list[dict]]:
    installations = detect_installations(project)
    if not installations:
        return None, "not-installed", installations
    if adapter:
        for item in installations:
            if item["adapter"] == adapter:
                return item, None, installations
        return None, "not-installed", installations
    if len(installations) > 1:
        return None, "multiple-adapters", installations
    return installations[0], None, installations


class _OfficialRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_github_cdn: bool):
        self.allow_github_cdn = allow_github_cdn

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self.allow_github_cdn and newurl.startswith(OFFICIAL_GITHUB_CDN):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        raise ReleaseError(f"Refused redirect to unapproved address: {newurl}")


def _fetch_official_bytes(url: str, max_bytes: int, catalog_dir: Path | None = None) -> bytes:
    if catalog_dir is not None and not url.startswith(("http://", "https://")):
        rel = Path(url)
        if rel.is_absolute() or ".." in rel.parts:
            raise ReleaseError(f"Unsafe local catalog package path: {url!r}")
        target = (catalog_dir / rel).resolve()
        root = catalog_dir.resolve()
        if not target.is_relative_to(root) or _is_link(catalog_dir / rel) or not target.is_file():
            raise ReleaseError(f"Local catalog package is missing or unsafe: {url!r}")
        data = target.read_bytes()
        if len(data) > max_bytes:
            raise ReleaseError("Package exceeds maximum allowed archive size.")
        return data

    if not url.startswith((OFFICIAL_SITE_PREFIX, OFFICIAL_GITHUB_PREFIX)):
        raise ReleaseError(f"Refusing non-official release source: {url}")
    allow_cdn = url.startswith(OFFICIAL_GITHUB_PREFIX)
    opener = urllib.request.build_opener(_OfficialRedirect(allow_github_cdn=allow_cdn))
    request = urllib.request.Request(url, headers={"User-Agent": "StarCode-ReleaseCheck/0.3"})
    with opener.open(request, timeout=20) as response:
        final_url = response.geturl()
        if not (
            final_url.startswith((OFFICIAL_SITE_PREFIX, OFFICIAL_GITHUB_PREFIX))
            or (allow_cdn and final_url.startswith(OFFICIAL_GITHUB_CDN))
        ):
            raise ReleaseError(f"Refused unexpected final release URL: {final_url}")
        if getattr(response, "status", 200) != 200:
            raise ReleaseError(f"Official release source returned HTTP {response.status}.")
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ReleaseError("Official release response exceeded size limit.")
    return data


def load_catalog(catalog: str | Path | None = None) -> tuple[dict, Path | None]:
    """Load and validate the official release catalog (remote HTTPS or explicit local file)."""
    catalog_dir = None
    if catalog is not None:
        if str(catalog).strip().lower().startswith(("http://", "https://")):
            raise ReleaseError("Pass a local file path to --catalog, or omit --catalog to use the official HTTPS catalog.")
        cat_path = Path(catalog).absolute()
        _guard(cat_path)
        if not cat_path.is_file():
            raise FileNotFoundError(f"Release catalog not found: {cat_path}")
        raw = cat_path.read_bytes()
        if len(raw) > MAX_CATALOG_BYTES:
            raise ReleaseError("Release catalog exceeds size limit.")
        catalog_dir = cat_path.parent
    else:
        raw = _fetch_official_bytes(OFFICIAL_CATALOG_URL, MAX_CATALOG_BYTES)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ReleaseError(f"Release catalog could not be parsed: {exc}") from exc
    if not isinstance(data, dict) or data.get("format") != 1 or not isinstance(data.get("releases"), list):
        raise ReleaseError("Release catalog has an unexpected format.")
    for entry in data["releases"]:
        if not isinstance(entry, dict):
            raise ReleaseError("Invalid release entry in catalog.")
        for key in ("version", "url", "sha256", "bytes", "min_python", "adapters"):
            if key not in entry:
                raise ReleaseError(f"Catalog entry missing required field {key!r}.")
        parse_version(entry["version"])
        parse_python_version(entry["min_python"])
        if not re.fullmatch(r"[a-f0-9]{64}", str(entry["sha256"])):
            raise ReleaseError(f"Invalid SHA-256 in catalog for {entry['version']}.")
        if not isinstance(entry["bytes"], int) or entry["bytes"] <= 0:
            raise ReleaseError(f"Invalid byte size in catalog for {entry['version']}.")
        if catalog_dir is None and not str(entry["url"]).startswith((OFFICIAL_SITE_PREFIX, OFFICIAL_GITHUB_PREFIX)):
            raise ReleaseError(f"Catalog points to non-official URL for {entry['version']}.")
    return data, catalog_dir


PRE_V03_PRIVACY_NOTE = (
    "Older release prior to v0.3: does not include the mandatory Code Privacy foundation, "
    "local privacy scanner, or project-wide privacy incident pause."
)
EXPERIMENTAL_CHANNEL_NOTE = (
    "Experimental development build: actively developed and has not entered formal testing or independent audit."
)


def _known_limitations(entry: dict) -> list[str]:
    notes = list(entry.get("known_limitations", []))
    if entry.get("channel") == "experimental" and EXPERIMENTAL_CHANNEL_NOTE not in notes:
        notes.append(EXPERIMENTAL_CHANNEL_NOTE)
    try:
        if parse_version(entry["version"]) < parse_version("0.3.0") and PRE_V03_PRIVACY_NOTE not in notes:
            notes.append(PRE_V03_PRIVACY_NOTE)
    except ReleaseError:
        pass
    return notes


def _project_data_state(project: Path) -> dict:
    """Inspect existing project profile, workflow and local privacy config without modifying them."""
    profile_db = project / ".star-code/profile.sqlite3"
    workflow_db = project / ".star-code/workflow.sqlite3"
    privacy_cfg = project / ".star-code/privacy.json"
    privacy_cache = project / ".star-code/privacy-cache.json"
    state = {
        "has_profile": False,
        "has_workflow": False,
        "has_privacy_config": False,
        "has_privacy_cache": False,
        "has_active_privacy_incident": False,
        "workflow_schema": 0,
        "digests": {},
    }
    for key, path in (
        ("profile", profile_db),
        ("workflow", workflow_db),
        ("privacy_config", privacy_cfg),
        ("privacy_cache", privacy_cache),
    ):
        if path.exists():
            _guard(path)
            if path.is_file():
                state[f"has_{key}"] = True
                state["digests"][key] = _digest(path.read_bytes())
    if state["has_workflow"]:
        state["workflow_schema"] = 1
        try:
            from contextlib import closing
            import sqlite3
            with closing(sqlite3.connect(workflow_db.as_uri() + "?mode=ro", uri=True)) as conn:
                row = conn.execute("SELECT body FROM workflow WHERE id = 1").fetchone()
                if row:
                    wf = json.loads(row[0])
                    priv = wf.get("privacy", {}) if isinstance(wf, dict) else {}
                    incidents = priv.get("incidents", [])
                    if isinstance(incidents, list) and any(
                        isinstance(i, dict) and i.get("status") == "active" for i in incidents
                    ):
                        state["has_active_privacy_incident"] = True
                    elif isinstance(priv.get("incident"), dict) and priv["incident"].get("status") == "active":
                        state["has_active_privacy_incident"] = True
        except Exception:
            pass
    return state


def _check_compatibility(entry: dict, adapter: str, data_state: dict) -> tuple[bool, list[str]]:
    reasons = []
    min_py = parse_python_version(entry["min_python"])
    if sys.version_info[: len(min_py)] < min_py:
        reasons.append(f"Requires Python {entry['min_python']} or later (current: {sys.version_info.major}.{sys.version_info.minor}).")
    if adapter not in entry.get("adapters", []):
        reasons.append(f"Does not support the installed {adapter} adapter.")
    if data_state["has_workflow"]:
        max_wf = entry.get("max_workflow_schema", entry.get("schema_version", 1))
        if entry.get("workflow_schema_compatible") is False or max_wf < data_state["workflow_schema"]:
            reasons.append("Existing .star-code/workflow.sqlite3 records are incompatible with this older release.")
        if data_state.get("has_active_privacy_incident") and parse_version(entry["version"]) < parse_version("0.3.0"):
            reasons.append("Cannot downgrade to a pre-v0.3 release while a Code Privacy incident pause is active.")
    if data_state["has_profile"] and entry.get("profile_schema_compatible") is False:
        reasons.append("Existing .star-code/profile.sqlite3 preferences are incompatible with this release.")
    return (len(reasons) == 0), reasons


def _verify_and_extract_archive(archive_bytes: bytes, entry: dict, dest: Path) -> None:
    if len(archive_bytes) != entry["bytes"] or _digest(archive_bytes) != entry["sha256"]:
        raise ReleaseError("Downloaded archive failed exact size or SHA-256 integrity verification. No files were changed.")
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as zf:
        members = {}
        for info in zf.infolist():
            rel = PurePosixPath(info.filename)
            if (
                rel.is_absolute()
                or str(rel) != info.filename
                or ".." in rel.parts
                or "\\" in info.filename
                or ":" in info.filename
                or not stat.S_ISREG(info.external_attr >> 16)
            ):
                raise ReleaseError(f"Unsafe archive member: {info.filename!r}")
            members[info.filename] = zf.read(info)
        if "package-files.json" not in members or "MANIFEST.sha256" not in members or "plugin.json" not in members:
            raise ReleaseError("Archive is missing required release manifest files.")
        listed = json.loads(members["package-files.json"].decode("utf-8"))
        if set(members) != set(listed) | {"MANIFEST.sha256"}:
            raise ReleaseError("Archive file list does not match package-files.json.")
        expected_manifest = "".join(f"{_digest(members[name])}  {name}\n" for name in listed).encode("utf-8")
        if members["MANIFEST.sha256"] != expected_manifest:
            raise ReleaseError("Archive MANIFEST.sha256 checksums do not match archive contents.")
        manifest = json.loads(members["plugin.json"].decode("utf-8"))
        if manifest.get("name") != "star-code" or parse_version(manifest.get("version", "")) != parse_version(entry["version"]):
            raise ReleaseError(
                f"Archive plugin.json version ({manifest.get('version')!r}) does not match requested release ({entry['version']!r})."
            )
        if parse_version(entry["version"]) >= parse_version("0.1.0-beta.3"):
            if "LICENSE" not in members or b"MIT License" not in members["LICENSE"]:
                raise ReleaseError("Archive is missing the required MIT LICENSE notice.")
        for name, data in sorted(members.items()):
            target = dest.joinpath(*PurePosixPath(name).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)


def _render_target_files(bundle_dir: Path, adapter: str, scope: str = "project") -> dict[str, bytes]:
    """Render target adapter payload in an isolated Python subprocess so module state never leaks.

    A global install (scope "global") needs a release that can install globally.
    """
    script = (
        "import base64, importlib, json, sys; from pathlib import Path; "
        "root = Path(sys.argv[1]); adapter_name = sys.argv[2]; scope = sys.argv[3]; "
        "sys.path.insert(0, str(root)); "
        "reg = json.loads((root / 'adapters/registry.json').read_bytes())['adapters']; "
        "assert adapter_name in reg, f'Adapter {adapter_name} unavailable in release'; "
        "mod = importlib.import_module('adapters.' + adapter_name); "
        "rendered = mod.render(root, scope='global') if scope == 'global' else mod.render(root); "
        "out = {k: base64.b64encode(v).decode('ascii') for k, v in rendered.items()}; "
        "sys.stdout.write(json.dumps(out))"
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", script, str(bundle_dir), adapter, scope],
        cwd=bundle_dir,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        if scope == "global" and "unexpected keyword argument 'scope'" in proc.stderr:
            raise ReleaseError("This release cannot install for every project (a global install). "
                               "Choose 0.4 or later, or install that release into one project.")
        raise ReleaseError(proc.stderr.strip() or f"Failed to render adapter {adapter} from verified release.")
    import base64

    raw = json.loads(proc.stdout)
    return {k: base64.b64decode(v) for k, v in raw.items()}


def _check_other_owners(project: Path, adapter: str, hashes: dict[str, str], directories: set[str]) -> None:
    wanted = {_name_key(name) for name in hashes}
    wanted_dirs = {_name_key(name) for name in directories}
    for path in project.glob(".star-code-install-*"):
        match = re.fullmatch(r"\.star-code-install-([a-z][a-z0-9-]*)\.(json|pending)", path.name)
        if not match or match.group(1) == adapter:
            continue
        receipt = project / f".star-code-install-{match.group(1)}.json"
        source = receipt if receipt.exists() else path / "record.json"
        foreign = load_receipt(source, match.group(1))
        for name in (*foreign["files"], *foreign.get("merged_files", {})):
            rel = _checked_relative(name)
            if (
                _name_key(name) in wanted
                or _name_key(name) in wanted_dirs
                or any(_name_key(str(parent)) in wanted for parent in rel.parents)
            ):
                raise ReleaseError(f"Another installation owns an overlapping path: {name}")


def _inspect_plan(project: Path, files: dict[str, bytes]) -> tuple[dict[str, str], set[str]]:
    if not files:
        raise ReleaseError("The target release produced no installation files.")
    names = {}
    directories = set()
    hashes = {}
    for name, data in sorted(files.items()):
        rel = _checked_relative(name)
        _guard(project / rel)
        hashes[name] = _digest(data)
        for part in [rel, *rel.parents]:
            if part == PurePosixPath("."):
                continue
            spelling = part.as_posix()
            prev = names.setdefault(_name_key(spelling), spelling)
            if prev != spelling:
                raise ReleaseError(f"Ambiguous filename spelling: {spelling}, {prev}")
            if part != rel:
                directories.add(spelling)
    if directories.intersection(files):
        raise ReleaseError("Target release has a path that is both a file and a directory.")
    return hashes, directories


def _compute_transition(project: Path, old_record: dict, files: dict[str, bytes], hashes: dict[str, str], merge_instructions: bool):
    old_owned = old_record["files"]
    old_merged = old_record.get("merged_files", {})
    # Verify existing managed files & merged blocks are untouched before any transition.
    for name, expected in sorted(old_owned.items()):
        target = project / name
        _guard(target)
        if not target.is_file() or _digest(target.read_bytes()) != expected:
            raise ReleaseError(f"Managed file was modified or removed locally: {name}. Preserving your edits.")
    for name, info in sorted(old_merged.items()):
        target = project / name
        _guard(target)
        if not target.is_file():
            raise ReleaseError(f"Merged instruction file is missing: {name}.")
        if starmerge.current_digest(name, target.read_bytes(), ReleaseError) != info["block_digest"]:
            raise ReleaseError(f"Merged Star Code section changed in {name}. Preserving your edits.")

    new_owned = {}
    new_merged = {}
    for name, expected in sorted(hashes.items()):
        if name in old_merged:
            new_merged[name] = {"block_digest": starmerge.block_digest(name, files[name], ReleaseError),
                                "separator": old_merged[name].get("separator", "")}
            continue
        target = project / name
        if name not in old_owned and target.exists():
            if merge_instructions and name in MERGEABLE and target.is_file() and not _is_link(target):
                new_merged[name] = starmerge.new_record(name, target.read_bytes(), files[name], ReleaseError)
                continue
            raise ReleaseError(f"Existing user file or directory blocks version change: {name}")
        new_owned[name] = expected

    added = sorted(name for name in new_owned if name not in old_owned)
    updated = sorted(name for name in new_owned if name in old_owned and old_owned[name] != new_owned[name])
    removed = sorted(name for name in old_owned if name not in new_owned)
    merged = sorted(new_merged)
    return new_owned, new_merged, added, updated, removed, merged


def _safe_load_catalog(catalog: str | Path | None) -> tuple[dict | None, Path | None, dict | None]:
    try:
        data, catalog_dir = load_catalog(catalog)
        return data, catalog_dir, None
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        return None, None, {
            "status": "offline",
            "changed": False,
            "message": f"Could not reach the official Star Code release catalog (offline or network unavailable): {exc}",
        }
    except (FileNotFoundError, ReleaseError, OSError) as exc:
        return None, None, {
            "status": "unavailable",
            "changed": False,
            "message": f"Official release catalog is unavailable: {exc}",
        }


def check_update(project: Path, *, adapter: str | None = None, catalog: str | Path | None = None) -> dict:
    """Read-only check comparing installed version against the latest compatible official release."""
    project = Path(project).absolute()
    project, adapter = install_root(project, adapter)
    inst, err, all_inst = _select_installation(project, adapter)
    if err == "not-installed":
        return {
            "mode": "read-only",
            "status": "not-installed",
            "changed": False,
            "message": "Star Code is not installed in this project yet. Use the official setup guide to install it first.",
            "installations": all_inst,
        }
    if err == "multiple-adapters":
        return {
            "mode": "read-only",
            "status": "multiple-adapters",
            "changed": False,
            "message": "More than one Star Code adapter is installed here. Pass --adapter to choose which one to check.",
            "installations": all_inst,
        }

    data, _, cat_err = _safe_load_catalog(catalog)
    if cat_err:
        cat_err.update(mode="read-only", installed_version=inst["version"], adapter=inst["adapter"], capabilities=inst["capabilities"])
        return cat_err

    data_state = _project_data_state(project)
    compatible = []
    for entry in data["releases"]:
        if entry.get("channel") == "experimental":
            continue
        ok, _ = _check_compatibility(entry, inst["adapter"], data_state)
        if ok:
            compatible.append(entry)
    if not compatible:
        return {
            "mode": "read-only",
            "status": "unavailable",
            "changed": False,
            "adapter": inst["adapter"],
            "installed_version": inst["version"],
            "message": "No compatible official release is available for this Python version and adapter.",
            "capabilities": inst["capabilities"],
        }

    compatible.sort(key=lambda e: parse_version(e["version"]), reverse=True)
    latest = compatible[0]
    installed_v = inst["version"]
    installed_disp = next(
        (_display_version(e) for e in data["releases"] if installed_v != "unknown" and parse_version(e["version"]) == parse_version(installed_v)),
        installed_v,
    )
    up_to_date = installed_v != "unknown" and parse_version(installed_v) >= parse_version(latest["version"])
    return {
        "mode": "read-only",
        "status": "up-to-date" if up_to_date else "update-available",
        "changed": False,
        "adapter": inst["adapter"],
        "installed_version": installed_v,
        "installed_display": installed_disp,
        "latest_version": latest["version"],
        "latest_display": _display_version(latest),
        "latest_date": latest.get("date", ""),
        "changelog": latest.get("changelog", []),
        "known_limitations": _known_limitations(latest),
        "capabilities": inst["capabilities"],
        "next_step": (
            "No newer compatible official release is listed."
            if up_to_date
            else f"Run /upgrade (or starcode.py --project . upgrade --adapter {inst['adapter']}) to preview changes before installing."
        ),
    }


def list_versions(project: Path, *, adapter: str | None = None, catalog: str | Path | None = None) -> dict:
    """Read-only listing of compatible official versions with native picker form data."""
    project = Path(project).absolute()
    project, adapter = install_root(project, adapter)
    inst, err, all_inst = _select_installation(project, adapter)
    if err in {"not-installed", "multiple-adapters"}:
        return {
            "mode": "read-only",
            "status": err,
            "changed": False,
            "installations": all_inst,
            "message": (
                "Star Code is not installed in this project yet."
                if err == "not-installed"
                else "More than one adapter is installed here. Pass --adapter to pick one."
            ),
        }

    data, _, cat_err = _safe_load_catalog(catalog)
    if cat_err:
        cat_err.update(mode="read-only", installed_version=inst["version"], adapter=inst["adapter"], capabilities=inst["capabilities"])
        return cat_err

    data_state = _project_data_state(project)
    compatible = []
    incompatible = []
    sorted_entries = sorted(data["releases"], key=lambda e: parse_version(e["version"]), reverse=True)
    installed_v = inst["version"]
    installed_disp = next(
        (_display_version(e) for e in sorted_entries if installed_v != "unknown" and parse_version(e["version"]) == parse_version(installed_v)),
        installed_v,
    )
    latest_v = None
    latest_disp = None
    for entry in sorted_entries:
        ok, reasons = _check_compatibility(entry, inst["adapter"], data_state)
        if ok:
            is_experimental = entry.get("channel") == "experimental"
            if latest_v is None and not is_experimental:
                latest_v = entry["version"]
                latest_disp = _display_version(entry)
            if installed_v == "unknown":
                direction = "switch"
            elif parse_version(entry["version"]) > parse_version(installed_v):
                direction = "upgrade"
            elif parse_version(entry["version"]) < parse_version(installed_v):
                direction = "downgrade"
            else:
                direction = "current"
            compatible.append({
                "version": entry["version"],
                "display_version": _display_version(entry),
                "date": entry.get("date", ""),
                "channel": entry.get("channel", "release"),
                "direction": direction,
                "is_installed": direction == "current",
                "is_latest": (not is_experimental) and entry["version"] == latest_v,
                "changelog": entry.get("changelog", []),
                "known_limitations": _known_limitations(entry),
            })
        else:
            incompatible.append({
                "version": entry["version"],
                "display_version": _display_version(entry),
                "date": entry.get("date", ""),
                "reasons": reasons,
            })

    options = []
    for item in compatible:
        tags = []
        if item["channel"] == "experimental":
            tags.append("experimental")
        elif item["is_latest"]:
            tags.append("latest")
        if item["is_installed"]:
            tags.append("installed")
        elif item["direction"] == "downgrade":
            tags.append("older")
        suffix = f" ({', '.join(tags)})" if tags else ""
        options.append(f"{item['display_version']}{suffix}")
    options.append("Cancel / keep current version")

    return {
        "mode": "read-only",
        "status": "ok" if compatible else "unavailable",
        "changed": False,
        "adapter": inst["adapter"],
        "installed_version": installed_v,
        "installed_display": installed_disp,
        "latest_version": latest_v,
        "latest_display": latest_disp,
        "compatible": compatible,
        "incompatible": incompatible,
        "capabilities": inst["capabilities"],
        "questions": [
            {
                "field": "version",
                "prompt": f"Which official Star Code version would you like to preview for this project? (Currently {installed_disp})",
                "options": options,
                "is_multi_select": False,
            }
        ],
    }


def _find_target_entry(data: dict, target_version: str | None, adapter: str, data_state: dict):
    entries = sorted(data["releases"], key=lambda e: parse_version(e["version"]), reverse=True)
    if target_version is None:
        for entry in entries:
            if entry.get("channel") == "experimental":
                continue
            ok, _ = _check_compatibility(entry, adapter, data_state)
            if ok:
                return entry, True, []
        return None, False, ["No compatible official release is available for this environment."]
    cleaned = target_version.strip()
    try:
        wanted = parse_version(cleaned)
    except ReleaseError:
        wanted = None
    for entry in entries:
        if (
            entry["version"].lstrip("v") == cleaned.lstrip("v")
            or entry.get("tag") == cleaned
            or entry.get("display_version") == cleaned
            or (wanted is not None and parse_version(entry["version"]) == wanted)
        ):
            ok, reasons = _check_compatibility(entry, adapter, data_state)
            return entry, ok, reasons
    return None, False, [f"Version {target_version!r} is not listed in the official Star Code release catalog."]


def _verify_installed_activation(project: Path, adapter: str, target_version: str, new_owned: dict[str, str], new_merged: dict) -> None:
    """Verify every installed file hash, version metadata, and live starcode.py profile read."""
    for name, expected in sorted(new_owned.items()):
        path = project / name
        _guard(path)
        if not path.is_file() or _digest(path.read_bytes()) != expected:
            raise ReleaseError(f"Post-install hash mismatch for {name}.")
    for name, info in sorted(new_merged.items()):
        path = project / name
        _guard(path)
        if starmerge.current_digest(name, path.read_bytes(), ReleaseError) != info["block_digest"]:
            raise ReleaseError(f"Post-install merged block mismatch in {name}.")
    cmd_json = None
    cli_path = None
    for name in sorted(new_owned):
        if name.endswith("/shared/commands.json") or name == "shared/commands.json":
            cmd_json = project / name
        if name.endswith("/starcode.py") or name == "starcode.py":
            cli_path = project / name
    if cmd_json is None or not cmd_json.is_file():
        raise ReleaseError("Installed release is missing shared/commands.json.")
    actual_version = json.loads(cmd_json.read_bytes()).get("version")
    if not actual_version or parse_version(actual_version) != parse_version(target_version):
        raise ReleaseError(f"Installed version {actual_version!r} does not match expected {target_version!r}.")
    if cli_path is None or not cli_path.is_file():
        raise ReleaseError("Installed release is missing starcode.py.")
    proc = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(cli_path), "--project", str(project), "profile"],
        cwd=project,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        raise ReleaseError(f"Post-install CLI check failed: {proc.stderr.strip()}")
    json.loads(proc.stdout)


def _preview_token(
    adapter_name: str,
    receipt_digest: str,
    installed_version: str,
    target_version: str,
    archive_sha256: str,
    added: list[str],
    updated: list[str],
    removed: list[str],
    merged: list[str],
) -> str:
    payload = {
        "adapter": adapter_name,
        "receipt_sha256": receipt_digest,
        "installed_version": installed_version,
        "target_version": target_version,
        "archive_sha256": archive_sha256,
        "added": added,
        "updated": updated,
        "removed": removed,
        "merged": merged,
    }
    return _digest(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def change_version(
    project: Path,
    target_version: str | None = None,
    *,
    adapter: str | None = None,
    catalog: str | Path | None = None,
    approve: bool = False,
    preview_token: str | None = None,
    cancel: bool = False,
    merge_instructions: bool = False,
    _inject_failure: str | None = None,
) -> dict:
    """Preview or apply an authorized, integrity-verified, reversible version upgrade or downgrade."""
    project = Path(project).absolute()
    project, adapter = install_root(project, adapter)
    inst, err, all_inst = _select_installation(project, adapter)
    if cancel:
        return {
            "status": "canceled",
            "changed": False,
            "adapter": inst["adapter"] if inst else adapter,
            "installed_version": inst["version"] if inst else None,
            "message": "Version change canceled. No files were modified.",
        }
    if err in {"not-installed", "multiple-adapters"}:
        return {
            "status": err,
            "changed": False,
            "installations": all_inst,
            "message": (
                "Star Code is not installed in this project yet."
                if err == "not-installed"
                else "More than one adapter is installed here. Pass --adapter to select which installation to update."
            ),
        }

    adapter_name = inst["adapter"]
    installed_v = inst["version"]
    data, catalog_dir, cat_err = _safe_load_catalog(catalog)
    if cat_err:
        cat_err.update(adapter=adapter_name, installed_version=installed_v, capabilities=inst["capabilities"])
        return cat_err

    data_state = _project_data_state(project)
    entry, compatible, reasons = _find_target_entry(data, target_version, adapter_name, data_state)
    if entry is None:
        return {
            "status": "unavailable",
            "changed": False,
            "adapter": adapter_name,
            "installed_version": installed_v,
            "message": reasons[0],
            "reasons": reasons,
        }
    if not compatible:
        return {
            "status": "incompatible",
            "changed": False,
            "adapter": adapter_name,
            "installed_version": installed_v,
            "target_version": entry["version"],
            "message": f"Held version change to {entry['version']} because this project or environment is incompatible.",
            "reasons": reasons,
            "known_limitations": _known_limitations(entry),
        }

    chosen_v = entry["version"]
    installed_key = None if installed_v == "unknown" else parse_version(installed_v)
    chosen_key = parse_version(chosen_v)
    is_older = installed_key is not None and chosen_key < installed_key
    if target_version is None and is_older:
        return {
            "status": "no-newer-release",
            "changed": False,
            "adapter": adapter_name,
            "installed_version": installed_v,
            "latest_version": chosen_v,
            "message": (
                f"No compatible release is newer than installed Star Code {installed_v}. "
                "No changes were made. Use versions --select VERSION to choose an older release."
            ),
        }
    if chosen_key == installed_key:
        return {
            "status": "already-current",
            "changed": False,
            "adapter": adapter_name,
            "installed_version": installed_v,
            "target_version": chosen_v,
            "message": f"This project already uses Star Code {installed_v}. No changes were made.",
        }

    direction = "downgrade" if is_older else "upgrade"

    try:
        archive_bytes = _fetch_official_bytes(entry["url"], MAX_ARCHIVE_BYTES, catalog_dir=catalog_dir)
    except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
        return {
            "status": "offline",
            "changed": False,
            "adapter": adapter_name,
            "installed_version": installed_v,
            "target_version": chosen_v,
            "message": f"Could not download official package for {chosen_v}: {exc}",
        }
    except (ReleaseError, OSError) as exc:
        return {
            "status": "invalid-archive",
            "changed": False,
            "adapter": adapter_name,
            "installed_version": installed_v,
            "target_version": chosen_v,
            "message": str(exc),
        }

    staging_parent = Path(tempfile.gettempdir()).resolve()
    if staging_parent.is_relative_to(project) and project != _home():
        raise ReleaseError("Choose a temporary directory outside the selected project.")

    with tempfile.TemporaryDirectory(prefix="star-code-release-", dir=staging_parent) as tmp:
        bundle_dir = Path(tmp)
        try:
            _verify_and_extract_archive(archive_bytes, entry, bundle_dir)
            target_files = _render_target_files(bundle_dir, adapter_name,
                                                "global" if project == _home() else "project")
        except (ReleaseError, zipfile.BadZipFile, ValueError, KeyError, OSError) as exc:
            return {
                "status": "invalid-archive",
                "changed": False,
                "adapter": adapter_name,
                "installed_version": installed_v,
                "target_version": chosen_v,
                "message": str(exc),
            }

        receipt_path = project / f".star-code-install-{adapter_name}.json"
        with _project_lock(project):
            try:
                current, _, _ = _select_installation(project, adapter)
                if current != inst:
                    raise ReleaseError("The Star Code installation changed while preparing this version change. Preview it again.")
                old_record = load_receipt(receipt_path, adapter_name)
                hashes, directories = _inspect_plan(project, target_files)
                _check_other_owners(project, adapter_name, hashes, directories)
                new_owned, new_merged, added, updated, removed, merged = _compute_transition(
                    project, old_record, target_files, hashes, merge_instructions
                )
            except ReleaseError as exc:
                return {
                    "status": "conflict",
                    "changed": False,
                    "adapter": adapter_name,
                    "installed_version": installed_v,
                    "target_version": chosen_v,
                    "message": str(exc),
                }

            receipt_bytes_now = receipt_path.read_bytes()
            token = _preview_token(
                adapter_name,
                _digest(receipt_bytes_now),
                installed_v,
                chosen_v,
                entry["sha256"],
                added,
                updated,
                removed,
                merged,
            )
            preview = {
                "adapter": adapter_name,
                "installed_version": installed_v,
                "target_version": chosen_v,
                "direction": direction,
                "archive_sha256": entry["sha256"],
                "preview_token": token,
                "added": added,
                "updated": updated,
                "removed": removed,
                "merged": merged,
                "changelog": entry.get("changelog", []),
                "known_limitations": _known_limitations(entry),
                "preserves": [
                    "user project files",
                    ".star-code/profile.sqlite3",
                    ".star-code/workflow.sqlite3",
                    ".star-code/privacy.json",
                    ".star-code/privacy-cache.json",
                    "unrelated plugins and global settings",
                ],
                "restart_note": RESTART_NOTES.get(adapter_name, RESTART_NOTES["manual"]),
                "recoverable": True,
                "capabilities": inst["capabilities"],
            }

            if not approve:
                return {
                    "status": "approval-required",
                    "changed": False,
                    "message": (
                        f"Preview ready to {direction} Star Code from {installed_v} to {chosen_v}. "
                        f"No files were modified. Pass --apply --preview-token {token} after explicit approval to proceed."
                    ),
                    **preview,
                }

            if not preview_token or preview_token.strip() != token:
                return {
                    "status": "preview-stale",
                    "changed": False,
                    "supplied_preview_token": preview_token,
                    "message": (
                        "Approval token is missing or no longer matches the current preview "
                        f"(adapter, installed state, target {chosen_v}, or file plan changed). "
                        "No files were modified. Run a fresh preview and confirm its new preview_token."
                    ),
                    **preview,
                }

            # Snapshot every managed file, merged file, private data digest, and receipt INSIDE the lock BEFORE writing.
            backup_receipt = receipt_bytes_now
            backup_owned = {name: (project / name).read_bytes() for name in old_record["files"]}
            backup_merged = {name: (project / name).read_bytes() for name in set(old_record.get("merged_files", {})) | set(new_merged)}
            pre_data_digests = dict(_project_data_state(project)["digests"])
            created_dirs_now = []
            written_new_files = []

            try:
                created_dirs = set(old_record["directories"])
                for name in sorted(directories, key=lambda item: len(PurePosixPath(item).parts)):
                    target_dir = project / name
                    _guard(target_dir)
                    if not target_dir.exists():
                        target_dir.mkdir()
                        created_dirs.add(name)
                        created_dirs_now.append(name)

                for name in added:
                    target = project / name
                    _guard(target)
                    _atomic_write(target, target_files[name])
                    written_new_files.append(name)

                for idx, name in enumerate(updated):
                    target = project / name
                    _guard(target)
                    _atomic_write(target, target_files[name])
                    if _inject_failure == "mid-write" and idx == 0:
                        raise OSError("Simulated failure during update write.")

                for name, info in sorted(new_merged.items()):
                    target = project / name
                    _guard(target)
                    existing = target.read_bytes()
                    _atomic_write(target, starmerge.merge_into(
                        name, existing, target_files[name], info["separator"].encode("ascii"), ReleaseError))

                obsolete_merges = {k: v for k, v in old_record.get("merged_files", {}).items() if k not in new_merged}
                for name, info in sorted(obsolete_merges.items()):
                    target = project / name
                    _guard(target)
                    _atomic_write(target, starmerge.unmerge(
                        name, target.read_bytes(), info.get("separator", "").encode("ascii"), ReleaseError))

                for name in removed:
                    target = project / name
                    _guard(target)
                    if target.exists():
                        target.unlink()

                for name in sorted(created_dirs - directories, key=lambda item: -len(PurePosixPath(item).parts)):
                    target_dir = project / name
                    _guard(target_dir)
                    try:
                        target_dir.rmdir()
                        created_dirs.discard(name)
                    except OSError:
                        pass

                new_record = {
                    "format": 1,
                    "adapter": adapter_name,
                    "version": chosen_v,
                    "files": new_owned,
                    "directories": sorted(created_dirs),
                }
                if new_merged:
                    new_record["merged_files"] = new_merged
                signed = dict(new_record, integrity=_digest(_encode_record(new_record)))
                _atomic_write(receipt_path, _encode_record(signed))

                if _inject_failure == "post-verify":
                    raise ReleaseError("Simulated post-install verification failure.")

                _verify_installed_activation(project, adapter_name, chosen_v, new_owned, new_merged)
                post_data = _project_data_state(project)
                if post_data["digests"] != pre_data_digests:
                    raise ReleaseError("Project profile, workflow database or local privacy config changed unexpectedly during update.")
            except BaseException as exc:
                # Full verified rollback to pre-change snapshot.
                for name in written_new_files:
                    target = project / name
                    if target.exists() and name not in backup_owned:
                        target.unlink(missing_ok=True)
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
                _atomic_write(receipt_path, backup_receipt)

                rollback_ok = (
                    receipt_path.read_bytes() == backup_receipt
                    and all((project / n).is_file() and (project / n).read_bytes() == b for n, b in backup_owned.items())
                    and all((project / n).is_file() and (project / n).read_bytes() == b for n, b in backup_merged.items())
                )
                return {
                    "status": "rolled-back",
                    "changed": False,
                    "adapter": adapter_name,
                    "installed_version": installed_v,
                    "restored_version": installed_v,
                    "target_version": chosen_v,
                    "rollback_verified": rollback_ok,
                    "error": str(exc),
                    "message": (
                        f"Update to {chosen_v} failed ({exc}). "
                        + (
                            f"Verified rollback restored Star Code {installed_v} intact."
                            if rollback_ok
                            else "Rollback could not verify every file; inspect the project receipt."
                        )
                    ),
                }

            return {
                "status": "downgraded" if direction == "downgrade" else "upgraded",
                "changed": True,
                "verified_files": len(new_owned),
                "verified_activation_cli": True,
                "activation_requires_new_session": True,
                "message": (
                    f"Star Code {direction}d from {installed_v} to {chosen_v} and verified on disk. "
                    + preview["restart_note"]
                ),
                **preview,
            }
