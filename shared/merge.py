"""Add and remove Star Code's part of a file the user already owns.

Two kinds of file are shared with the user:

- Text instruction files (``AGENTS.md``, ``CLAUDE.md``) get one section between
  ``<!-- star-code:start -->`` and ``<!-- star-code:end -->``.
- ``.claude/settings.json`` gets Star Code's hook entries, recognized by a command
  that runs ``shared/hooks.py --host``. Every other key and hook is left alone.
- A Codex marketplace (``.agents/plugins/marketplace.json``) gets Star Code's entry in its
  plugin list, recognized by the name ``star-code``. Every other plugin is left alone.

A global install shares the same kinds of file in the home folder: ``~/.claude/CLAUDE.md``,
``~/.codex/AGENTS.md``, ``~/.config/opencode/AGENTS.md`` and the personal Codex marketplace.

``install.py`` and ``shared/releases.py`` both use these helpers. Each helper that can
refuse takes the caller's error class, so the caller's recovery code still applies.
They also share ``atomic_write``, which replaces a file without changing its permissions.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

CATALOG = ".agents/plugins/marketplace.json"
MERGEABLE = frozenset({"AGENTS.md", "CLAUDE.md", ".claude/settings.json", CATALOG,
                       ".claude/CLAUDE.md", ".codex/AGENTS.md", ".config/opencode/AGENTS.md"})
JSON_MERGEABLE = frozenset({".claude/settings.json"})
PLUGIN_NAME = "star-code"
MERGE_START = b"<!-- star-code:start -->\n"
MERGE_END = b"\n<!-- star-code:end -->\n"
HOOK_MARKS = ("shared/hooks.py", "--host ")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _default_mode() -> int:
    """Permission bits a new file would get from the current umask."""
    mask = os.umask(0o022)
    os.umask(mask)
    return 0o666 & ~mask


def atomic_write(path: Path, data: bytes) -> None:
    """Replace ``path`` with ``data`` in one step.

    The temporary file gets a unique name in the same folder and is created
    exclusively with owner-only access, so it never replaces or deletes a file
    someone else put there. Before the swap it takes the permission bits of the
    file it replaces (or the umask default for a new file). On failure only the
    temporary file this call created is removed.
    """
    path = Path(path)
    try:
        current = os.lstat(path)
        mode = stat.S_IMODE(current.st_mode) if stat.S_ISREG(current.st_mode) else _default_mode()
    except FileNotFoundError:
        mode = _default_mode()
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".star-code-tmp", dir=path.parent)
    temporary = Path(name)
    replaced = False
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
        replaced = True
    finally:
        if not replaced:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass


def wrap_block(content: bytes) -> bytes:
    """Wrap text in the markers. Text that is already one marked section is returned as is."""
    if (content.startswith(MERGE_START) and content.endswith(MERGE_END)
            and content.count(MERGE_START) == 1 and content.count(MERGE_END) == 1):
        return content
    return MERGE_START + content.rstrip(b"\n") + MERGE_END


def split_marked(data: bytes, error=ValueError):
    """Return (before, section, after), or None when the file has no Star Code section."""
    start = data.find(MERGE_START)
    if start == -1:
        return None
    if data.find(MERGE_START, start + len(MERGE_START)) != -1:
        raise error("Multiple Star Code start markers found; preserving file.")
    end = data.find(MERGE_END, start + len(MERGE_START))
    if end == -1 or data.find(MERGE_END, end + len(MERGE_END)) != -1:
        raise error("Malformed Star Code markers found; preserving file.")
    end_stop = end + len(MERGE_END)
    return data[:start], data[start:end_stop], data[end_stop:]


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _is_ours(group) -> bool:
    hooks = group.get("hooks") if isinstance(group, dict) else None
    return isinstance(hooks, list) and any(
        isinstance(hook, dict) and all(mark in str(hook.get("command", "")) for mark in HOOK_MARKS)
        for hook in hooks
    )


def _load_settings(data: bytes, name: str, error) -> dict:
    try:
        value = json.loads(data.decode("utf-8")) if data.strip() else {}
    except (UnicodeDecodeError, ValueError) as exc:
        raise error(f"{name} is not valid JSON; preserving file.") from exc
    if not isinstance(value, dict) or not isinstance(value.get("hooks", {}), dict):
        raise error(f"{name} has an unexpected layout; preserving file.")
    return value


def _ours(value: dict) -> dict:
    found = {}
    for event, groups in value.get("hooks", {}).items():
        if isinstance(groups, list):
            mine = [group for group in groups if _is_ours(group)]
            if mine:
                found[event] = mine
    return found


def _without_ours(value: dict) -> dict:
    hooks = {}
    for event, groups in value.get("hooks", {}).items():
        kept = [group for group in groups if not _is_ours(group)] if isinstance(groups, list) else groups
        if kept != []:
            hooks[event] = kept
    result = {key: item for key, item in value.items() if key != "hooks"}
    if hooks:
        result["hooks"] = hooks
    return result


def _dump(value: dict) -> bytes:
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _load_catalog(data: bytes, name: str, error) -> dict:
    try:
        value = json.loads(data.decode("utf-8")) if data.strip() else {}
    except (UnicodeDecodeError, ValueError) as exc:
        raise error(f"{name} is not valid JSON; preserving file.") from exc
    if not isinstance(value, dict) or not isinstance(value.get("plugins", []), list):
        raise error(f"{name} has an unexpected layout; preserving file.")
    return value


def _our_plugins(value: dict) -> list:
    return [entry for entry in value.get("plugins", []) if isinstance(entry, dict) and entry.get("name") == PLUGIN_NAME]


def block_digest(name: str, content: bytes, error=ValueError) -> str:
    """Digest of the part a merge adds, computed from the rendered file."""
    if name == CATALOG:
        return digest(_canonical(_our_plugins(_load_catalog(content, name, error))))
    if name in JSON_MERGEABLE:
        return digest(_canonical(_ours(_load_settings(content, name, error))))
    return digest(wrap_block(content))


def current_digest(name: str, existing: bytes, error=ValueError):
    """Digest of Star Code's part in a file on disk, or None when that part is absent."""
    if name == CATALOG:
        found = _our_plugins(_load_catalog(existing, name, error))
        return digest(_canonical(found)) if found else None
    if name in JSON_MERGEABLE:
        found = _ours(_load_settings(existing, name, error))
        return digest(_canonical(found)) if found else None
    split = split_marked(existing, error)
    return None if split is None else digest(split[1])


def new_record(name: str, existing: bytes, content: bytes, error=ValueError) -> dict:
    """Receipt entry for a first merge into a file the user already has."""
    if name == CATALOG:
        if _our_plugins(_load_catalog(existing, name, error)):
            raise error(f"A Star Code plugin entry is already listed in {name}.")
        separator = b""
    elif name in JSON_MERGEABLE:
        if _ours(_load_settings(existing, name, error)):
            raise error(f"Existing Star Code hook entries already present in {name}.")
        separator = b""
    else:
        if MERGE_START in existing or MERGE_END in existing:
            raise error(f"Existing Star Code markers already present in {name}.")
        separator = b"\n\n" if existing and not existing.endswith(b"\n") else (b"\n" if existing else b"")
    return {"block_digest": block_digest(name, content, error), "separator": separator.decode("ascii")}


def merge_into(name: str, existing: bytes, content: bytes, separator: bytes, error=ValueError) -> bytes:
    """Return the file with Star Code's part added or replaced."""
    if name == CATALOG:
        value = _load_catalog(existing, name, error)
        new = _load_catalog(content, name, error)
        for key in ("name", "interface"):
            if key not in value and key in new:
                value[key] = new[key]
        value["plugins"] = [entry for entry in value.get("plugins", []) if entry not in _our_plugins(value)]
        value["plugins"] += _our_plugins(new)
        return _dump(value)
    if name in JSON_MERGEABLE:
        value = _without_ours(_load_settings(existing, name, error))
        hooks = value.setdefault("hooks", {})
        for event, groups in _ours(_load_settings(content, name, error)).items():
            current = hooks.get(event, [])
            hooks[event] = (current if isinstance(current, list) else []) + groups
        return _dump(value)
    split = split_marked(existing, error)
    block = wrap_block(content)
    if split is not None:
        return split[0] + block + split[2]
    return existing + separator + block


def unmerge(name: str, existing: bytes, separator: bytes, error=ValueError) -> bytes:
    """Return the file with Star Code's part taken out."""
    if name == CATALOG:
        value = _load_catalog(existing, name, error)
        ours = _our_plugins(value)
        if not ours:
            raise error(f"The Star Code plugin entry is missing in {name}.")
        value["plugins"] = [entry for entry in value.get("plugins", []) if entry not in ours]
        return _dump(value)
    if name in JSON_MERGEABLE:
        value = _without_ours(_load_settings(existing, name, error))
        return _dump(value) if value else b"{}\n"
    split = split_marked(existing, error)
    if split is None:
        raise error(f"Merged Star Code section missing in {name}.")
    prefix, _, suffix = split
    if separator and not suffix and prefix.endswith(separator):
        prefix = prefix[:-len(separator)]
    return prefix + suffix
