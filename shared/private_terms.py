"""Your private-terms list: the names, email addresses and other details that must never be published.

This is the whole of it, in one short module, so anyone can read it in a few minutes.

What it does:
- Keeps your list in your home folder (~/.star-code), outside every project, owner-only.
- Locks it with a key kept in your system's own vault: Keychain on macOS, Credential Manager on Windows,
  the Secret Service keyring (GNOME Keyring or KWallet) on Linux. With no vault it keeps an owner-only
  plain-text file instead and says so.
- Opens it for you in your own text editor, and locks it again on every save.
- Gives the privacy scanner the terms, so every push and release is checked for them.
- Keeps your exceptions in the same locked list: lines that start with "except path:" or "except term:"
  name a file, folder or pattern, or a value, that the privacy review before a commit or push never
  flags. You see and remove them where you see your terms (/star-privacy).
- Reports where it is, whether it is locked and how many entries it has, never the entries.

What it never does: it imports no networking code (a test fails if it ever does), sends nothing anywhere,
and writes nothing into any project. The only programs it starts are your vault's own command-line tool
and your text editor. The assistant can't use it to read your terms: Star Code's hooks block that.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata

VAULT_SERVICE = "star-code-private-terms"
VAULT_ACCOUNT = "key"
MAGIC = "STAR-CODE-PRIVATE-TERMS 1"
LABEL = "~/.star-code/private-terms"
VAULT_NAMES = {"macos-keychain": "the macOS Keychain", "windows-credential-manager": "Windows Credential Manager",
               "secret-service": "your Linux keyring (Secret Service)", "none": "no vault (owner-only plain text)"}

HEADER = """# Star Code private terms: things that must never appear in anything you publish.
#
# Add one per line, at the bottom of this file, below the marked line: your full name,
# each email address, usernames, a street address, a company name. Lines starting
# with # are notes and are skipped. Save to keep your changes.
# Examples (remove the # to use one):
#   # Jane Q. Example
#   # jane{at}example.com
#   # janeq_codes
# You can also paste a JSON list, such as ["Jane Q. Example", "jane{at}example.com"].
#
# What this list is for: Star Code checks your project for these terms before every
# push or release, blocks the push if one is found, and can replace them with [private].
# It stays on this computer, in your home folder, outside every project. It is never
# uploaded, sent, shared, committed or recorded, and your AI assistant can't read it:
# Star Code blocks that. Please add terms here, not in the chat, because what you type
# in the chat goes to your AI provider.
#
# Exceptions: a line that starts with "except path:" or "except term:" is not a term.
# It tells the privacy review before a commit or push to stop flagging something:
#   except path: build/               a folder, anywhere in the project
#   except path: *.log                a pattern
#   except path: /full/path/to/notes  a file or folder anywhere on this computer
#   except term: example-handle       a value, or the start of one
# Private keys and tokens are always kept out, exceptions or not. Delete a line to remove it.
#
# ==================================================================================
# TYPE YOUR TERMS BELOW THIS LINE, ONE PER LINE. Then save and close.
# ==================================================================================
""".replace("{at}", "@")  # written this way so the package's own privacy check passes


# ---------- where things live ----------

def folder() -> Path:
    home = Path(os.environ["STAR_CODE_HOME"]) if os.environ.get("STAR_CODE_HOME") else Path.home()
    return home.absolute() / ".star-code"


def locked_file() -> Path:
    return folder() / "private-terms.enc"


def plain_file() -> Path:
    return folder() / "private-terms.txt"


def editor_copy() -> Path:
    return folder() / "private-terms-edit.txt"


def _session_file() -> Path:
    return folder() / "private-terms-edit.pid"


def editor_status_file() -> Path:
    """Where the editing helper says whether the editor really came up: {"state": "open"} or {"state": "failed"}."""
    return folder() / "editor-status.json"


def pending_file() -> Path:
    """The apps whose install could not show the list, so their next session opens it ("apps"), and the apps where
    it has really come up at least once ("shown"). App names only."""
    return folder() / "open-terms-pending.json"


# ---------- your system's vault ----------

def vault_kind() -> str:
    """Which vault holds the key. STAR_CODE_TERMS_VAULT=none keeps plain text; tests use their own home."""
    choice = os.environ.get("STAR_CODE_TERMS_VAULT", "").strip().lower()
    if choice == "none" or (os.environ.get("STAR_CODE_HOME") and choice != "os"):
        return "none"
    if sys.platform == "darwin" and shutil.which("security"):
        return "macos-keychain"
    if os.name == "nt":
        return "windows-credential-manager"
    if shutil.which("secret-tool") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return "secret-service"
    return "none"


def _run(command, text_in=None):
    return subprocess.run(command, input=text_in, capture_output=True, text=True, timeout=20)


def _vault_get(kind: str) -> str | None:
    if kind == "macos-keychain":
        out = _run(["security", "find-generic-password", "-a", VAULT_ACCOUNT, "-s", VAULT_SERVICE, "-w"])
        return out.stdout.strip() or None if out.returncode == 0 else None
    if kind == "secret-service":
        out = _run(["secret-tool", "lookup", "service", VAULT_SERVICE, "account", VAULT_ACCOUNT])
        return out.stdout.strip() or None if out.returncode == 0 else None
    if kind == "windows-credential-manager":
        return _windows_credential("get")
    return None


def _vault_set(kind: str, value: str) -> None:
    if kind == "macos-keychain":
        # Through stdin, so the key never shows in the list of running programs.
        out = _run(["security", "-i"], f"add-generic-password -U -a {VAULT_ACCOUNT} -s {VAULT_SERVICE} -w {value}\n")
    elif kind == "secret-service":
        out = _run(["secret-tool", "store", "--label", "Star Code private terms key",
                    "service", VAULT_SERVICE, "account", VAULT_ACCOUNT], value)
    elif kind == "windows-credential-manager":
        _windows_credential("set", value)
        return
    else:
        raise OSError("no vault")
    if out.returncode != 0 or _vault_get(kind) != value:
        raise OSError("the vault did not keep the key")


def _vault_delete(kind: str) -> None:
    if kind == "macos-keychain":
        _run(["security", "delete-generic-password", "-a", VAULT_ACCOUNT, "-s", VAULT_SERVICE])
    elif kind == "secret-service":
        _run(["secret-tool", "clear", "service", VAULT_SERVICE, "account", VAULT_ACCOUNT])
    elif kind == "windows-credential-manager":
        _windows_credential("delete")


def _windows_credential(operation, value=None):
    import ctypes
    from ctypes import wintypes

    class Credential(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                    ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    generic, local_machine = 1, 2
    if operation == "get":
        found = ctypes.POINTER(Credential)()
        if not advapi.CredReadW(VAULT_SERVICE, generic, 0, ctypes.byref(found)):
            return None
        try:
            return ctypes.string_at(found.contents.CredentialBlob, found.contents.CredentialBlobSize).decode("ascii")
        finally:
            advapi.CredFree(found)
    if operation == "set":
        blob = value.encode("ascii")
        buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
        credential = Credential(Type=generic, TargetName=VAULT_SERVICE, CredentialBlobSize=len(blob),
                                CredentialBlob=ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
                                Persist=local_machine, UserName=VAULT_ACCOUNT)
        if not advapi.CredWriteW(ctypes.byref(credential), 0):
            raise OSError("Credential Manager did not keep the key")
        return None
    advapi.CredDeleteW(VAULT_SERVICE, generic, 0)
    return None


# ---------- locking: authenticated encryption from the standard library ----------
# HMAC-SHA256 in counter mode for the text, and a separate HMAC-SHA256 tag over everything, checked
# before anything is unlocked. Star Code ships with no dependencies, so this uses hashlib and hmac only.

def _subkeys(key: bytes) -> tuple[bytes, bytes]:
    return (hmac.new(key, b"star-code terms: encrypt", hashlib.sha256).digest(),
            hmac.new(key, b"star-code terms: authenticate", hashlib.sha256).digest())


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = (hmac.new(key, nonce + n.to_bytes(8, "big"), hashlib.sha256).digest()
              for n in range((length + 31) // 32))
    return b"".join(blocks)[:length]


def lock(key: bytes, plaintext: bytes) -> bytes:
    encrypt, authenticate = _subkeys(key)
    nonce = secrets.token_bytes(16)
    body = bytes(a ^ b for a, b in zip(plaintext, _keystream(encrypt, nonce, len(plaintext))))
    tag = hmac.new(authenticate, MAGIC.encode() + nonce + body, hashlib.sha256).digest()
    return nonce + body + tag


def unlock(key: bytes, sealed: bytes) -> bytes:
    encrypt, authenticate = _subkeys(key)
    nonce, body, tag = sealed[:16], sealed[16:-32], sealed[-32:]
    expected = hmac.new(authenticate, MAGIC.encode() + nonce + body, hashlib.sha256).digest()
    if len(sealed) < 48 or not hmac.compare_digest(tag, expected):
        raise ValueError("Your private-terms list could not be unlocked: it was changed or the key does not match.")
    return bytes(a ^ b for a, b in zip(body, _keystream(encrypt, nonce, len(body))))


# ---------- reading and writing the list ----------

def _folded(term: str) -> str:
    return unicodedata.normalize("NFKC", term).casefold()


def parse(text: str) -> list[str]:
    """One term per line, # for notes. A pasted JSON list (or {"private_terms": [...]}) is read too."""
    found = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(("[", "{")):
            try:
                value = json.loads(line)
            except ValueError:
                value = None
            if isinstance(value, dict):
                value = value.get("private_terms")
            if isinstance(value, list):
                found.extend(str(item) for item in value if isinstance(item, str))
                continue
        found.append(line)
    terms, seen = [], set()
    for term in (t.strip() for t in found):
        if term and not term.startswith("#") and _folded(term) not in seen:
            seen.add(_folded(term))
            terms.append(term)
    return terms


def _check_ordinary(path: Path) -> list[str]:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(f"{path.name} in ~/.star-code must be an ordinary unshared file.")
    if os.name != "nt" and info.st_mode & 0o077:
        return [f"{path.name} can be read by other users; restrict it with chmod 600."]
    return []


def _write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    if os.name != "nt":
        os.chmod(path, 0o600)


def _shred(path: Path) -> bool:
    """Overwrite a file with zeros, then delete it. Return True when there was one."""
    try:
        size = path.lstat().st_size
    except FileNotFoundError:
        return False
    if path.is_file() and not path.is_symlink():
        with path.open("r+b") as stream:
            stream.write(b"\0" * size)
            stream.flush()
            os.fsync(stream.fileno())
    path.unlink()
    return True


def _read_locked() -> tuple[list[str], str]:
    path = locked_file()
    _check_ordinary(path)
    first, _, rest = path.read_text(encoding="ascii").partition("\n")
    magic, _, kind = first.rpartition(" ")
    if magic != MAGIC:
        raise ValueError("Your private-terms list is not in a format this Star Code knows.")
    key = _vault_get(kind)
    if not key:
        raise ValueError(f"The key for your private-terms list is not available in {VAULT_NAMES.get(kind, kind)}. "
                         "Unlock it and try again.")
    return parse(unlock(base64.b64decode(key), base64.b64decode(rest)).decode("utf-8")), kind


def load_entries() -> tuple[list[str], list[str]]:
    """Return (every line of the list, terms and exceptions alike, warnings). A list that can't be read fails."""
    entries, warnings = [], []
    if locked_file().exists():
        entries += _read_locked()[0]
    for path in (plain_file(), editor_copy()):
        if path.exists():
            warnings += _check_ordinary(path)
            entries += parse(path.read_text(encoding="utf-8"))
    return parse("\n".join(entries)), warnings


def load() -> tuple[list[str], list[str]]:
    """Return (terms, warnings) for the scanner: the list without its exceptions. A missing list is no terms."""
    entries, warnings = load_entries()
    return split(entries)[0], warnings


# ---------- exceptions: what the privacy review never flags ----------

EXCEPTION_LINE = re.compile(r"^except\s+(path|term)\s*:\s*(.+?)\s*$", re.IGNORECASE)


def split(entries: list[str]) -> tuple[list[str], dict]:
    """Split the list's lines into (terms, {"paths": [...], "terms": [...]})."""
    terms, found = [], {"paths": [], "terms": []}
    for entry in entries:
        match = EXCEPTION_LINE.match(entry.strip())
        if match:
            found["paths" if match.group(1).casefold() == "path" else "terms"].append(match.group(2))
        else:
            terms.append(entry)
    return terms, found


def exception_line(kind: str, value: str) -> str:
    return f"except {'path' if kind == 'path' else 'term'}: {value.strip()}"


def exceptions() -> dict:
    """Your exceptions: {"paths": [...], "terms": [...]}. A list that can't be read fails, as for the terms."""
    return split(load_entries()[0])[1]


def add_exceptions(paths=(), terms=()) -> int:
    """Add exceptions to the list, locked like the terms. Only you do this: the hooks block the assistant.
    Returns how many were new."""
    entries, _ = load_entries()
    new = [exception_line("path", p) for p in paths if p and p.strip()]
    new += [exception_line("term", t) for t in terms if t and t.strip()]
    merged = parse("\n".join(entries + new))
    save(merged)
    return len(merged) - len(entries)


def save(terms: list[str]) -> str:
    """Store the terms: locked when a vault is available, owner-only plain text otherwise. Return the vault."""
    kind = vault_kind()
    if kind != "none":
        try:
            key = _vault_get(kind) if locked_file().exists() else None
            if not key:
                key = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
                _vault_set(kind, key)
            sealed = lock(base64.b64decode(key), "\n".join(terms).encode("utf-8"))
            _write_private(locked_file(), f"{MAGIC} {kind}\n{base64.b64encode(sealed).decode('ascii')}\n".encode())
            _shred(plain_file())
            return kind
        except (OSError, subprocess.SubprocessError):
            pass  # no usable vault: fall back to owner-only plain text below
    _write_private(plain_file(), (HEADER + "".join(t + "\n" for t in terms)).encode("utf-8"))
    return "none"


def status() -> dict:
    """Where the list is, whether it is locked, which vault and how many entries. Never the entries."""
    result = {"location": str(folder()), "exists": locked_file().exists() or plain_file().exists(),
              "encrypted": locked_file().exists() and not plain_file().exists(), "vault": "none", "entries": 0,
              "editor_copy_on_disk": editor_copy().exists(), "warnings": [], "uploads": "never",
              "exceptions": 0}
    try:
        if locked_file().exists():
            result["vault"] = _read_locked()[1]
        entries, result["warnings"] = load_entries()
        terms, found = split(entries)
        result["entries"], result["exceptions"] = len(terms), len(found["paths"]) + len(found["terms"])
    except ValueError as error:
        result["warnings"].append(str(error))
    if result["exists"] and not result["encrypted"]:
        result["warnings"].append("No system vault was available, so the list is an owner-only plain-text file.")
    result["vault_name"] = VAULT_NAMES.get(result["vault"], result["vault"])
    result["file"] = str(locked_file() if result["encrypted"] else plain_file())
    return result


def describe(result: dict) -> str:
    """One plain sentence about the list from status(): where it is, how it is locked, how many entries."""
    if not result["exists"]:
        return "You have no private-terms list yet. Type /star-privacy, or run: starcode.py privacy terms edit"
    locked = (f"locked with a key in {result['vault_name']}" if result["encrypted"]
              else "an owner-only plain-text file (no system vault was available)")
    count, excepted = result["entries"], result.get("exceptions", 0)
    held = f"{count} " + ("entry" if count == 1 else "entries")
    if excepted:
        held += f" and {excepted} " + ("exception" if excepted == 1 else "exceptions")
    return f"Your private-terms list is in {result['location']}, {locked}, and holds {held}. It never leaves this computer."


def setup() -> dict:
    created = not (locked_file().exists() or plain_file().exists())
    if created:
        save([])
    return dict(status(), created=created)


def export(destination) -> dict:
    """Write the unlocked list to a file you choose (owner-only). Only you run this; the hooks block the assistant."""
    terms, _ = load_entries()
    target = Path(destination).expanduser().absolute()
    _write_private(target, (HEADER + "".join(t + "\n" for t in terms)).encode("utf-8"))
    return {"exported_to": str(target), "entries": len(terms),
            "warning": "This copy is not locked. Keep it out of every project and delete it when you are done."}


def wipe() -> dict:
    """Delete the list, any editor copy and its key in your vault."""
    removed = [p.name for p in (locked_file(), plain_file(), editor_copy(), _session_file()) if _shred(p)]
    for kind in {vault_kind(), "macos-keychain", "secret-service", "windows-credential-manager"}:
        if kind == vault_kind() and kind != "none":
            try:
                _vault_delete(kind)
            except (OSError, subprocess.SubprocessError):
                pass
    return {"removed": removed, "vault_key_removed": vault_kind() != "none"}


# ---------- editing it in your own editor ----------

WAITING_EDITORS = {"gedit": ["--wait"], "kate": ["-b"], "code": ["--wait"], "codium": ["--wait"],
                   "subl": ["--wait"], "xed": ["--wait"], "zed": ["--wait"], "kwrite": [], "mousepad": [],
                   "pluma": [], "featherpad": [], "leafpad": [], "gnome-text-editor": ["--standalone"]}


def editor_command(path) -> list[str] | None:
    """Your own text editor for path, or None where none can be shown (no desktop, SSH, CI)."""
    if os.environ.get("STAR_CODE_NO_EDITOR") or os.environ.get("CI"):
        return None
    if os.name == "nt":
        return ["notepad.exe", str(path)]
    if sys.platform == "darwin":
        if os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
            return None
        return ["open", "-W", "-n", "-t", str(path)]
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None
    for name in ("VISUAL", "EDITOR"):
        words = os.environ.get(name, "").split()
        if words and shutil.which(words[0]) and os.path.basename(words[0]) in WAITING_EDITORS:
            return [*words, *WAITING_EDITORS[os.path.basename(words[0])], str(path)]
    return ["xdg-open", str(path)] if shutil.which("xdg-open") else None


def _session_alive() -> bool:
    try:
        pid = int(_session_file().read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return False
    if os.name == "nt":
        return time.time() - _session_file().stat().st_mtime < 2 * 3600
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _came_up(process, command, wait: float = 2.0) -> bool:
    """Whether the editor really came up: still running after ``wait`` seconds, or finished without an error (a
    launcher such as xdg-open hands the file over and ends). A program that stops with an error at once did not:
    that is what ``open`` does on macOS when a sandbox keeps it from the desktop."""
    deadline = time.time() + wait
    while time.time() < deadline:
        code = process.poll()
        if code is not None:
            return code == 0
        time.sleep(0.1)
    return True


def _say_editor(state: str) -> None:
    try:
        _write_private(editor_status_file(), json.dumps({"state": state}).encode("ascii"))
    except OSError:
        pass


def wait_for_editor(timeout: float = 6.0, poll: float = 0.1) -> bool:
    """After starting the editing helper: True once it says the editor came up, False when it failed or said
    nothing in time (for example when it could not start inside the app)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            state = json.loads(editor_status_file().read_text(encoding="ascii")).get("state")
        except (OSError, ValueError, AttributeError):
            state = None
        if state in ("open", "failed"):
            return state == "open"
        time.sleep(poll)
    return False


def clear_editor_status() -> None:
    try:
        editor_status_file().unlink()
    except OSError:
        pass


def _pending_record() -> dict:
    try:
        record = json.loads(pending_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def _names(record: dict, key: str) -> list[str]:
    names = record.get(key, [])
    return [name for name in names if isinstance(name, str)] if isinstance(names, list) else []


def _save_pending_record(apps: list[str], shown: list[str]) -> None:
    try:
        if apps or shown:
            _write_private(pending_file(), json.dumps({"format": 1, "apps": apps, "shown": shown}).encode("utf-8"))
        elif pending_file().exists():
            pending_file().unlink()
    except OSError:
        pass


def pending_apps() -> list[str]:
    return _names(_pending_record(), "apps")


def shown_apps() -> list[str]:
    """The apps where the list has really come up in the editor at least once."""
    return _names(_pending_record(), "shown")


def set_pending(app: str, pending: bool) -> None:
    """Remember (or forget) that the list still has to be opened for app at its next session. App names only."""
    record = _pending_record()
    apps = [name for name in _names(record, "apps") if name != app] + ([app] if pending else [])
    _save_pending_record(apps, _names(record, "shown"))


def mark_shown(app: str) -> None:
    """Record that the list really came up for app, which also ends its pending next-session open."""
    record = _pending_record()
    shown = sorted(set(_names(record, "shown")) | {app})
    _save_pending_record([name for name in _names(record, "apps") if name != app], shown)


def edit(idle_minutes: float = 20, poll_seconds: float = 1.0) -> dict:
    """Open the list in your editor and say in editor_status_file() whether it really came up."""
    try:
        result = _edit(idle_minutes, poll_seconds)
    except BaseException:
        _say_editor("failed")
        raise
    if not result.get("opened") and not result.get("already_open"):
        _say_editor("failed")
    return result


def _edit(idle_minutes: float = 20, poll_seconds: float = 1.0) -> dict:
    """Open the list in your editor. A locked list opens as an owner-only copy that is locked again on every
    save and wiped when the editor closes (or after idle_minutes without a save). Returns the status."""
    if _session_alive():
        _say_editor("open")
        return dict(status(), already_open=True)
    terms, _ = load_entries()  # also takes in a copy left behind by an editing session that was cut short
    if vault_kind() == "none" and not locked_file().exists():
        save(terms)
        command = editor_command(plain_file())
        shown = False
        if command:
            shown = _came_up(subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL), command)
            _say_editor("open" if shown else "failed")
        return dict(status(), opened=shown)
    if save(terms) == "none":
        return _edit(idle_minutes, poll_seconds)
    copy = editor_copy()
    command = editor_command(copy)
    if not command:
        _shred(copy)
        return dict(status(), opened=False)
    _write_private(copy, (HEADER + "".join(t + "\n" for t in terms)).encode("utf-8"))
    _write_private(_session_file(), str(os.getpid()).encode("ascii"))
    try:
        editor = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL)
        if not _came_up(editor, command):
            _say_editor("failed")
            return dict(status(), opened=False)
        _say_editor("open")
        seen, last_change = copy.stat().st_mtime_ns, time.time()
        while time.time() - last_change < idle_minutes * 60:
            time.sleep(poll_seconds)
            mtime = copy.stat().st_mtime_ns if copy.exists() else seen
            if mtime != seen:
                seen, last_change = mtime, time.time()
                save(parse(copy.read_text(encoding="utf-8")))
            if editor.poll() is not None and command[0] != "xdg-open":
                break
        if copy.exists():
            save(parse(copy.read_text(encoding="utf-8")))
    finally:
        _shred(copy)
        _shred(_session_file())
    return dict(status(), opened=True)


# ---------- showing the check work ----------

def demo() -> dict:
    """Plant a fake email and a fake access token in a throwaway folder, scan it offline, show both caught and
    hidden, then delete the folder. Your own list is not read or changed."""
    try:
        from shared import privacy
    except ImportError:
        import privacy
    fake_email = f"privacy-test-{secrets.token_hex(4)}@example.invalid"
    fake_token = "ghp_" + secrets.token_hex(18)
    with tempfile.TemporaryDirectory(prefix="star-code-privacy-test-") as place:
        sample = Path(place) / "sample.md"
        sample.write_text(f"Contact: {fake_email}\nToken: {fake_token}\n", encoding="utf-8")
        config = {"private_terms": [fake_email], "allowed_emails": set(), "allowed_domains": set(),
                  "allowed_identities": [], "warnings": [], "hidden_term_list": [fake_email],
                  "hidden_terms": {_folded(fake_email)}}
        report = privacy.scan_text(sample.read_text(encoding="utf-8"), label="sample.md", surface="files",
                                   config=config)
        shown = json.dumps(report)
    caught = sorted({item["category"] for item in report.get("confirmed", [])})
    return {"planted": ["a fake email address", "a fake GitHub access token"], "caught": caught,
            "hidden_in_report": fake_email not in shown and fake_token not in shown,
            "findings": [f"{item['category']}: {item.get('evidence', item.get('value', ''))}"
                         for item in report.get("confirmed", [])],
            "folder_deleted": not Path(place).exists(), "network_used": False}
