"""Clean installs for one platform: find, back up and remove what would overlap with Star Code, and put it back.

A Star Code install for one platform (Claude Code, Codex, OpenCode or Google Antigravity) first
clears that platform, and only that platform:

- An earlier Star Code install for the same platform, with or without an installation receipt.
- Skills, commands, agents and plugins that overlap with Star Code: Karpathy, Superpowers, Ponytail,
  Caveman, the six Star Tools skills, and Star Code skills left behind by an earlier version.
- Sections about any of those in that platform's instruction files (``CLAUDE.md`` for Claude Code,
  ``AGENTS.md`` for Codex and OpenCode, ``GEMINI.md`` for Antigravity), in the project and in the home
  folder.

``plan`` lists all of it without changing anything, with an approval code. ``install.py`` shows that
list and removes nothing until it gets the same code back (the one yes the install asks for).
``clear`` then saves every file and folder it changes in one backup folder under
``.star-code/backups/`` in the project (a private folder Git never sees), with a ``manifest.json``,
before it changes them. ``restore`` puts a backup back exactly: it takes out what the newer install
added and writes every saved file and folder back where it was. Nothing is deleted outright.

Set ``STAR_CODE_HOME`` to use another home folder (the tests do). With it set, the ``claude``
command is used only when ``STAR_CODE_CLAUDE_CLI`` names it.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

try:
    from . import merge as starmerge
except ImportError:  # loaded as a top-level module
    import merge as starmerge  # type: ignore

HOME_ENV = "STAR_CODE_HOME"
CLI_ENV = "STAR_CODE_CLAUDE_CLI"
BACKUP_FOLDER = ".star-code/backups"
MANIFEST = "manifest.json"
EARLIER = "Star Code (earlier version)"

# Skill and plugin families that overlap with Star Code. A name matches when it contains one of the words.
FAMILIES = {
    "Karpathy": ("karpathy",),
    "Superpowers": ("superpowers",),
    "Ponytail": ("ponytail",),
    "Caveman": ("caveman",),
    "Star Tools": ("star-tools", "star_tools", "startools"),
    "Code Simplifier": ("code-simplifier", "code_simplifier"),
}
# The six skills in the Star Tools collection, matched by their exact names.
STAR_TOOLS = ("code-tester", "clean-code", "project-bounds", "all-american-beta", "clean-claude",
              "claude-compression")
# Every skill name earlier Star Code versions installed. One left outside a receipt is an earlier version.
STAR_CODE_SKILLS = ("code-privacy", "code-bounds", "plain-english", "cross-code", "code-design", "code-structure",
                    "clean-code", "code-tester", "code-requests", "code-hygiene", "code-compression", "star-code")
# Every command file earlier Star Code versions installed (0.1 to 0.4), without the .md.
STAR_CODE_COMMANDS = frozenset({
    "star-bounds", "star-clean", "star-compression", "star-design", "star-explain", "star-hygiene", "star-privacy",
    "star-quality", "star-review", "star-start", "star-status", "star-structure", "star-test", "star-update",
    "star-upgrade", "star-versions", "starcode-pass", "always-allow", "autonomous-mode"})
# Where every Star Code version so far put its files for each platform, relative to a project (per-project
# installs, 0.1 to 0.4) or to the home folder (global installs, 0.4 on). A folder is Star Code's when its shared/
# folder holds authority.py and protocol.md, which every version shipped. "whole" means the folder is Star Code's
# alone; otherwise only the names listed under it are.
LAYOUTS = {
    "claude": ((("project", ".claude"), ("home", ".claude")), False),
    "opencode": ((("project", ".opencode"), ("config", "opencode")), False),
    "chatgpt": ((("project", "plugins/star-code"), ("codex", "plugins/star-code")), True),
    "antigravity": ((("project", ".agents/plugins/star-code"), ("home", ".gemini/config/plugins/star-code")), True),
}
# What an earlier Star Code left inside a shared folder such as .claude or .opencode, besides its skills and commands.
LAYOUT_PARTS = ("shared", "starcode.py", "LICENSE", "rules/star-code.md", "plugins/star-code.ts", "star-code-import",
                "hooks/star-code-session.js")
# Superpowers ships skills with ordinary names. These match only when their own files name Superpowers.
SUPERPOWERS_NAMES = frozenset({
    "brainstorming", "writing-plans", "executing-plans", "test-driven-development", "systematic-debugging",
    "requesting-code-review", "receiving-code-review", "verification-before-completion",
    "subagent-driven-development", "using-git-worktrees", "finishing-a-development-branch",
    "dispatching-parallel-agents", "writing-skills", "using-superpowers", "root-cause-tracing",
    "condition-based-waiting", "defense-in-depth", "testing-anti-patterns", "sharing-skills",
    "brainstorm", "write-plan", "execute-plan",
})
# Front-matter and manifest fields that say where a skill or plugin comes from.
ORIGIN_FIELDS = re.compile(
    r"^\s*\"?(?:name|author|source|repository|repo|homepage|url|marketplace|plugin)\"?\s*[:=]\s*(.+)$",
    re.IGNORECASE | re.MULTILINE)
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$")
FENCE = re.compile(r"^\s*(```|~~~)")

_KINDS = ("skill", "skills", "command", "commands", "agent", "agents", "plugin", "plugins")
# Where each platform keeps skills, commands, agents and plugins, its settings and its instruction files.
# Each platform's install looks only in its own places.
PLACES = {
    "claude": {
        "folders": (("home", ".claude/skills"), ("home", ".claude/commands"), ("home", ".claude/agents"),
                    ("home", ".claude/hooks"), ("project", ".claude/skills"), ("project", ".claude/commands"),
                    ("project", ".claude/agents"), ("project", ".claude/hooks")),
        "settings": (("home", ".claude/settings.json"), ("project", ".claude/settings.json"),
                     ("project", ".claude/settings.local.json")),
        "hook_files": (("home", ".claude/settings.json"), ("home", ".claude/settings.local.json"),
                       ("project", ".claude/settings.json"), ("project", ".claude/settings.local.json")),
        "instructions": (("project", "CLAUDE.md"), ("project", ".claude/CLAUDE.md"), ("project", "CLAUDE.local.md"),
                         ("home", ".claude/CLAUDE.md")),
    },
    "chatgpt": {
        "folders": (("codex", "skills"), ("codex", "prompts"), ("codex", "hooks"), ("codex", "plugins"),
                    ("home", ".agents/skills"), ("project", ".codex/skills"), ("project", ".codex/prompts"),
                    ("project", ".codex/hooks"), ("project", ".agents/skills"), ("project", "plugins")),
        "settings": (),
        "hook_files": (("codex", "hooks.json"), ("project", ".codex/hooks.json")),
        "instructions": (("project", "AGENTS.md"), ("project", "AGENTS.override.md"), ("codex", "AGENTS.md"),
                         ("codex", "AGENTS.override.md")),
    },
    "opencode": {
        "folders": tuple(("config", f"opencode/{kind}") for kind in _KINDS)
        + tuple(("project", f".opencode/{kind}") for kind in _KINDS),
        "settings": (("config", "opencode/opencode.json"), ("project", "opencode.json"),
                     ("project", ".opencode/opencode.json")),
        "instructions": (("project", "AGENTS.md"), ("config", "opencode/AGENTS.md")),
    },
    # Antigravity 2.0 keeps global plugins, skills and rules under ~/.gemini/config. Its
    # ~/.gemini/config/config.json holds the app's own settings and permission grants: Star Code never
    # reads or changes it, so it is in no list here.
    "antigravity": {
        "folders": (("home", ".gemini/config/plugins"), ("home", ".gemini/config/skills"), ("home", ".agents/skills"),
                    ("home", ".gemini/antigravity/skills"), ("home", ".gemini/antigravity/workflows"),
                    ("home", ".gemini/skills"), ("project", ".agent/skills"), ("project", ".agent/workflows"),
                    ("project", ".agents/skills"), ("project", ".agents/workflows"), ("project", ".agents/plugins"),
                    ("home", ".gemini/hooks"), ("project", ".gemini/hooks")),
        "settings": (),
        "hook_files": (("home", ".gemini/config/hooks.json"), ("home", ".gemini/settings.json"),
                       ("project", ".gemini/settings.json")),
        "instructions": (("project", "GEMINI.md"), ("home", ".gemini/config/GEMINI.md"), ("home", ".gemini/GEMINI.md")),
    },
    "manual": {"folders": (), "settings": (), "instructions": ()},
}


class CleanupError(ValueError):
    """A clean install, backup or restore could not finish safely."""


# ---------- where things are ----------

def home() -> Path:
    value = os.environ.get(HOME_ENV)
    return Path(value) if value else Path.home()


def _config_home() -> Path:
    """Where OpenCode keeps its settings: XDG_CONFIG_HOME, or .config in the home folder on every system."""
    value = None if os.environ.get(HOME_ENV) else os.environ.get("XDG_CONFIG_HOME")
    return Path(value) if value else home() / ".config"


def _codex_home() -> Path:
    """Where Codex keeps its settings: CODEX_HOME, or .codex in the home folder on every system."""
    value = None if os.environ.get(HOME_ENV) else os.environ.get("CODEX_HOME")
    return Path(value) if value else home() / ".codex"


codex_home = _codex_home
config_home = _config_home


def _place(base: str, relative: str, project: Path) -> Path:
    roots = {"home": home, "config": _config_home, "codex": _codex_home}
    return roots.get(base, lambda: project)() / Path(*relative.split("/"))


def _inside(path: Path, project: Path) -> str | None:
    """``path`` relative to the install root as receipts name it, or None when it is outside."""
    try:
        return Path(path).relative_to(project).as_posix()
    except ValueError:
        return None


def _label(path: Path, project: Path) -> str:
    """How the list shows a path: project-relative, or with ~ for the home folder."""
    order = ((home(), "~/"), (project, "")) if Path(project) == home() else ((project, ""), (home(), "~/"))
    for root, mark in order:
        try:
            return mark + path.relative_to(root).as_posix()
        except ValueError:
            continue
    return str(path)


# ---------- telling what overlaps ----------

def family(name: str) -> str | None:
    """Return the overlapping family a skill, command or plugin name belongs to, or None."""
    folded = str(name).casefold().replace(" ", "-")
    for label, words in FAMILIES.items():
        if any(word in folded for word in words):
            return label
    return None


def _read_head(path: Path, limit: int = 65536) -> str:
    try:
        with path.open("rb") as stream:
            return stream.read(limit).decode("utf-8", errors="replace")
    except OSError:
        return ""


def _files_of(path: Path, limit: int = 40) -> list[Path]:
    if path.is_file():
        return [path]
    try:
        return sorted(item for item in path.rglob("*") if item.is_file() and not item.is_symlink())[:limit]
    except OSError:
        return []


def _origin_family(path: Path) -> str | None:
    """Look at a skill's front matter or a plugin manifest for an overlapping origin."""
    candidates = [path] if path.is_file() else [
        path / "SKILL.md", path / ".claude-plugin" / "plugin.json", path / "plugin.json", path / "package.json"]
    for candidate in candidates:
        if not candidate.is_file() or candidate.is_symlink():
            continue
        text = _read_head(candidate, 8192)
        if candidate.suffix == ".md":
            if not text.startswith("---"):
                continue
            text = text.split("\n---", 1)[0]
        for value in ORIGIN_FIELDS.findall(text):
            found = family(value)
            if found:
                return found
    return None


def _mentions(path: Path, word: str) -> bool:
    return any(word in _read_head(item).casefold() for item in _files_of(path))


def entry_family(path: Path) -> str | None:
    """Return what one skill folder, command file, agent or plugin overlaps as, or None."""
    stem = path.stem if path.is_file() else path.name
    folded = stem.casefold()
    if folded.startswith("star-code") or folded.startswith("star_code") or folded == "starcode":
        return EARLIER
    found = family(stem) or _origin_family(path)
    if not found and path.is_file() and path.suffix.casefold() in SCRIPT_SUFFIXES:
        found = hook_family(_read_head(path))
    if found:
        return found
    if folded in STAR_TOOLS and folded in STAR_CODE_SKILLS:  # both collections ship these two names
        return EARLIER if _mentions(path, "star code") else "Star Tools"
    if folded in STAR_TOOLS:
        return "Star Tools"
    if folded in STAR_CODE_SKILLS:
        return EARLIER
    if folded in SUPERPOWERS_NAMES and _mentions(path, "superpowers"):
        return "Superpowers"
    return None


SCRIPT_SUFFIXES = frozenset({".py", ".sh", ".bash", ".zsh", ".ps1", ".cmd", ".bat", ".js", ".mjs", ".cjs", ".ts"})


def hook_family(command: str) -> str | None:
    """Return what a hook command (or a hook script's text) belongs to, when a clean install removes it.

    Every Star Code hook so far, on every platform, runs ``shared/hooks.py --host``; any hook that names
    Star Code counts too. Hooks that name an overlapping plugin or a Star Tools skill belong to it.
    """
    folded = str(command).casefold().replace("\\", "/")
    if ("hooks.py" in folded and "--host" in folded) or re.search(r"star[-_ ]?code", folded):
        return EARLIER
    found = family(folded)
    if found:
        return found
    for name in STAR_TOOLS:
        if re.search(rf"(?<![a-z0-9-]){re.escape(name)}(?![a-z0-9-])", folded):
            return "Star Tools"
    return None


def _hook_tables(data) -> list[dict]:
    """The event tables in a hooks file.

    Claude Code, Codex and Gemini keep one table under ``hooks``. Antigravity keeps one table per named
    block (``{"star-code": {"PreToolUse": [...]}}``), in its own settings and in ``~/.gemini/config/hooks.json``.
    """
    if not isinstance(data, dict):
        return []
    hooks = data.get("hooks")
    if isinstance(hooks, dict):
        return [hooks]
    return [table for table in data.values() if isinstance(table, dict)
            and any(isinstance(value, list) for value in table.values())]


def _handlers(groups):
    """Each command handler in one event's list: either direct handlers or groups that hold them."""
    for group in groups if isinstance(groups, list) else []:
        if not isinstance(group, dict):
            continue
        if isinstance(group.get("hooks"), list):
            yield from (handler for handler in group["hooks"] if isinstance(handler, dict))
        elif "command" in group:
            yield group


def _hook_entries(data) -> list[tuple[str, str]]:
    """Every (event, command) in a settings or hooks file, in any shape the platforms use."""
    found = []
    for table in _hook_tables(data):
        for event, groups in table.items():
            for handler in _handlers(groups):
                command = handler.get("command")
                if isinstance(command, str):
                    found.append((str(event), command))
    return found


def _drop_hook(data: dict, event: str, command: str) -> None:
    """Take one hook command out of a hooks file, and any group, event or block it leaves empty."""
    def same(handler):
        return isinstance(handler, dict) and handler.get("command") == command

    for table in _hook_tables(data):
        groups = table.get(event)
        if not isinstance(groups, list):
            continue
        kept = []
        for group in groups:
            if isinstance(group, dict) and isinstance(group.get("hooks"), list):
                group["hooks"] = [h for h in group["hooks"] if not same(h)]
                if not group["hooks"]:
                    continue
            elif same(group):
                continue
            kept.append(group)
        if kept:
            table[event] = kept
        else:
            table.pop(event, None)
    if isinstance(data.get("hooks"), dict):
        if not data["hooks"]:
            data.pop("hooks", None)
        return
    for name in [name for name, table in data.items() if isinstance(table, dict) and not table]:
        data.pop(name)


def heading_family(text: str) -> str | None:
    """Return what an instruction-file heading is about, when it is one of the things a clean install wipes."""
    folded = re.sub(r"[`*_\[\]()$]", "", text).casefold().strip()
    slug = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")
    if "star-code" in slug or "starcode" in slug:
        return EARLIER
    found = family(slug)
    if found:
        return found
    for name in STAR_TOOLS:
        if re.search(rf"(^|-){re.escape(name)}($|-)", slug):
            return "Star Tools"
    for name in STAR_CODE_SKILLS:
        if re.search(rf"(^|-){re.escape(name)}($|-)", slug):
            return EARLIER
    return None


# ---------- receipts ----------

def _receipts(project: Path) -> dict[str, dict]:
    found = {}
    for receipt in project.glob(".star-code-install-*.json"):
        match = re.fullmatch(r"\.star-code-install-([a-z][a-z0-9-]*)\.json", receipt.name)
        try:
            record = json.loads(receipt.read_bytes())
        except (OSError, ValueError):
            record = None
        if match and isinstance(record, dict):
            found[match[1]] = record
    return found


def _owned(records) -> set[str]:
    """Every path, and every folder above one, that a receipt owns."""
    owned = set()
    for record in records:
        for name in (*record.get("files", {}), *record.get("merged_files", {})):
            parts = name.split("/")
            owned.update("/".join(parts[:depth]) for depth in range(1, len(parts) + 1))
    return owned


# ---------- the claude command ----------

def _claude_cli() -> str | None:
    named = os.environ.get(CLI_ENV)
    if named:
        return named
    if os.environ.get(HOME_ENV):
        return None
    return shutil.which("claude")


def _run_cli(arguments: list[str], project: Path, timeout: int = 120):
    cli = _claude_cli()
    if not cli:
        return None
    try:
        return subprocess.run([cli, *arguments], cwd=project, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None


def _claude_plugins(project: Path) -> list[dict]:
    result = _run_cli(["plugin", "list", "--json"], project, timeout=60)
    if result is None or result.returncode:
        return []
    try:
        value = json.loads(result.stdout)
    except ValueError:
        return []
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _plugin_family(plugin_id: str) -> str | None:
    name, _, market = str(plugin_id).partition("@")
    if name.casefold().startswith("star-code"):
        return EARLIER
    return family(name) or family(market) or ("Star Tools" if name.casefold() in STAR_TOOLS else None)


# ---------- instruction files ----------

CLASH = "Rules that clash with Star Code"
# A section clashes when its heading is about asking, approvals or pushes, and its text tells the agent to ask,
# confirm or wait for approval. Star Code itself asks only before sudo and pushes, so such rules mean extra prompts
# (or block a push the user said yes to).
_CLASH_HEADING = re.compile(r"permission|approv|confirm|ask(?:ing)?[ -]+(?:first|before)|autonom")
_CLASH_GIT_HEADING = re.compile(r"\bgit\b|\bpush|sudo|\bcommit|deploy|release")
_CLASH_PUSH = re.compile(r"\b(?:git push|push|pushes|pushing|sudo)\b")
_CLASH_ASK = re.compile(r"\b(?:ask|asks|asking|confirm|confirmation|approval|approve|permission|wait for)\b")
_CLASH_WHAT = re.compile(r"\b(?:git push|push|pushes|pushing|sudo|commands?|run|running|edit|edits|changes?|files?)\b")


def clash(heading: str, body: str) -> bool:
    """True when an instruction-file section asks for approvals or confirmations that Star Code handles itself."""
    folded = re.sub(r"[`*_\[\]()$]", "", heading).casefold()
    text = body.casefold()
    if not _CLASH_ASK.search(text):
        return False
    if _CLASH_HEADING.search(folded):
        return bool(_CLASH_WHAT.search(text))
    return bool(_CLASH_GIT_HEADING.search(folded) and _CLASH_PUSH.search(text))


def strip_sections(text: str, clashes: bool = True) -> tuple[str, list[str]]:
    """Take out marked Star Code blocks and every section whose heading is about something a clean install wipes.

    A section runs from its heading to the next heading at the same level or higher. Headings inside
    code fences are not headings. With ``clashes``, sections whose rules clash with Star Code (see ``clash``) go
    too. Returns the new text and the removed headings.
    """
    text, removed = _strip(text, clashes)
    return text, [heading for heading, _ in removed]


def section_families(text: str) -> list[tuple[str, str]]:
    """Each section a clean install takes out of an instruction file, with what it belongs to."""
    return _strip(text, True)[1]


def _strip(text: str, clashes: bool) -> tuple[str, list[tuple[str, str]]]:
    lines = text.splitlines(keepends=True)
    # First pass: where each heading is, outside marked blocks and code fences.
    headings = []  # (line index, level, title)
    in_fence = in_block = False
    for index, line in enumerate(lines):
        bare = line.rstrip("\r\n")
        if bare == "<!-- star-code:start -->":
            in_block = True
            continue
        if in_block:
            if bare == "<!-- star-code:end -->":
                in_block = False
            continue
        if FENCE.match(bare):
            in_fence = not in_fence
        heading = None if in_fence else HEADING.match(bare)
        if heading:
            headings.append((index, len(heading[1]), heading[2], heading[1]))
    drop = set()
    removed: list[tuple[int, str, str]] = []
    for position, (index, level, title, marks) in enumerate(headings):
        if index in drop:
            continue
        end = next((other for other, other_level, *_ in headings[position + 1:] if other_level <= level), len(lines))
        found = heading_family(title)
        # A clash never takes a file's top heading, which usually stands over the whole file.
        if not found and clashes and level > 1 and clash(title, "".join(lines[index + 1:end])):
            found = CLASH
        if found:
            drop.update(range(index, end))
            removed.append((index, f"{marks} {title}", found))
    keep = []
    in_block = False
    for index, line in enumerate(lines):
        bare = line.rstrip("\r\n")
        if bare == "<!-- star-code:start -->":
            in_block = True
            removed.append((index, "Star Code section (between the star-code markers)", EARLIER))
            continue
        if in_block:
            if bare == "<!-- star-code:end -->":
                in_block = False
            continue
        if index not in drop:
            keep.append(line)
    result = "".join(keep)
    if removed:
        result = re.sub(r"\n{3,}", "\n\n", result).strip("\n")
        result = result + "\n" if result else ""
    return result, [(heading, label) for _, heading, label in sorted(removed)]


# ---------- settings that clash ----------

_GATED = re.compile(r"^\s*(?:sudo|git\s+push)\b", re.IGNORECASE)


def clashing_rules(adapter: str, data) -> list[dict]:
    """Settings that would turn Star Code's checks off, skip them or ask a second time.

    Claude Code: ``disableAllHooks`` (it turns off Star Code's hooks too) and permission rules for ``sudo`` or
    ``git push`` (allow rules skip Star Code's own question, ask rules ask a second time, deny rules block a push
    the user said yes to). OpenCode: ``permission`` rules for the same commands. Nothing else is touched.
    """
    found: list[dict] = []
    if not isinstance(data, dict):
        return found
    if adapter == "claude":
        if data.get("disableAllHooks") is True:
            found.append({"key": ["disableAllHooks"], "what": "disableAllHooks (it turns off Star Code's checks)"})
        permissions = data.get("permissions")
        for kind in ("allow", "ask", "deny"):
            rules = permissions.get(kind) if isinstance(permissions, dict) else None
            for rule in rules if isinstance(rules, list) else []:
                match = re.fullmatch(r"\s*Bash\((.*)\)\s*", rule) if isinstance(rule, str) else None
                if match and _GATED.match(match[1]):
                    found.append({"key": ["permissions", kind], "entry": rule, "what": f"{rule} in permissions.{kind}"})
    elif adapter == "opencode":
        permission = data.get("permission")
        for tool in ("bash", "shell"):
            rules = permission.get(tool) if isinstance(permission, dict) else None
            for pattern in sorted(rules) if isinstance(rules, dict) else []:
                if _GATED.match(pattern):
                    found.append({"key": ["permission", tool], "entry": pattern,
                                  "what": f"{pattern} in permission.{tool}"})
    return found


_BEFORE_TOOL = re.compile(r"pre[-_ ]?tool|before[-_ ]?tool|beforetool|pre[-_ ]?command|permission", re.IGNORECASE)
_PUSH_OR_SUDO = re.compile(r"\bgit\s+push\b|\bsudo\b|\bpre-push\b", re.IGNORECASE)


def _clashing_hook(event: str, command: str) -> bool:
    """Another tool's hook that steps in before commands to handle pushes or sudo, which Star Code handles itself."""
    return bool(_BEFORE_TOOL.search(str(event)) and _PUSH_OR_SUDO.search(str(command)))


def _drop_rule(data: dict, rule: dict) -> None:
    *parents, last = rule["key"]
    holder = data
    for key in parents:
        holder = holder.get(key) if isinstance(holder, dict) else None
    if not isinstance(holder, dict):
        return
    if "entry" not in rule:
        holder.pop(last, None)
        return
    value = holder.get(last)
    if isinstance(value, list):
        holder[last] = [item for item in value if item != rule["entry"]]
    elif isinstance(value, dict):
        value.pop(rule["entry"], None)


# ---------- what earlier Star Code versions left behind ----------

def is_star_code_folder(folder: Path) -> bool:
    """True when ``folder`` holds a Star Code install of any version (its shared/ has authority.py and protocol.md)."""
    shared = folder / "shared"
    return (not folder.is_symlink() and not shared.is_symlink() and (shared / "authority.py").is_file()
            and (shared / "protocol.md").is_file())


def layout_paths(adapter: str, root: Path, bases=("project", "home", "config", "codex"), project: Path | None = None):
    """Every file and folder an earlier Star Code version put in ``root`` for ``adapter``, receipt or not.

    Yields (folder, [paths]) for each Star Code folder found. Skills and commands count only when their names are
    ones Star Code shipped; the user's own files beside them are left alone.
    """
    forms, whole = LAYOUTS.get(adapter, ((), False))
    for base, relative in forms:
        if base not in bases:
            continue
        folder = (Path(root) / relative) if base == "project" else _place(base, relative, Path(root))
        if not folder.is_dir() or not is_star_code_folder(folder):
            continue
        if whole:
            yield folder, [folder]
            continue
        found = [folder / part for part in LAYOUT_PARTS if (folder / part).exists() or (folder / part).is_symlink()]
        if base == "project" and (Path(root) / "star-code-import" / "star-code.zip").is_file():
            found.append(Path(root) / "star-code-import")
        skills = folder / "skills"
        if skills.is_dir() and not skills.is_symlink():
            found += [entry for entry in sorted(skills.iterdir())
                      if entry.name.casefold() in STAR_CODE_SKILLS or entry.name.casefold().startswith("star-code")]
        commands = folder / "commands"
        if commands.is_dir() and not commands.is_symlink():
            found += [entry for entry in sorted(commands.iterdir())
                      if entry.is_file() and entry.suffix == ".md" and entry.stem.casefold() in STAR_CODE_COMMANDS]
        yield folder, found


def _layout_show(folder: Path, paths: list[Path], project: Path) -> str:
    """One line for one earlier Star Code folder: where it is and, in short, what is in it."""
    skills = sum(1 for path in paths if path.parent.name == "skills")
    commands = sum(1 for path in paths if path.parent.name == "commands")
    other = sorted(path.name for path in paths if path.parent.name not in ("skills", "commands") and path != folder)
    parts = other + ([f"{skills} skills"] if skills else []) + ([f"{commands} commands"] if commands else [])
    inside = f": {', '.join(parts)}" if parts else ""
    return f"{_label(folder, project)}{inside} ({EARLIER})"


# ---------- the plan ----------

def plan(adapter: str, project: Path, files: dict[str, bytes] | None = None, previous: dict | None = None,
         workspace: Path | None = None, bases: tuple[str, ...] | None = None) -> list[dict]:
    """List everything a clean install of ``adapter`` would back up and remove. Changes nothing.

    ``files`` is the new install (so nothing it brings counts), ``previous`` the earlier receipt for the
    same platform when it differs from the new install. ``workspace`` is the folder a global install was
    started from; a per-project Star Code and anything else there that would clash with the global one is listed
    too. ``bases`` limits the places looked at (``("project",)`` for that folder).
    """
    project = Path(project).absolute()
    places = PLACES.get(adapter, PLACES["manual"])
    receipts = _receipts(project)
    others = {name: record for name, record in receipts.items() if name != adapter}
    foreign = _owned(others.values())
    own = [record for record in (previous, receipts.get(adapter)) if record]
    mine = _owned(own)
    own_merged = {name for record in own for name in record.get("merged_files", {})}
    # A global install lives in the home folder; a per-project install leaves it alone.
    top = home().absolute()
    global_records = [] if project == top else list(_receipts(top).values())
    global_owned = {str(top / name) for name in _owned(global_records)}
    global_merged = {str(top / name) for record in global_records for name in record.get("merged_files", {})}
    items: list[dict] = []
    if previous:
        items.append({"kind": "previous", "family": EARLIER, "version": previous.get("version", "unknown"),
                      "show": f"Star Code {previous.get('version', '(unknown version)')} for this platform, "
                              f"{len(previous.get('files', {}))} files"})
    def owned(path: Path) -> bool:
        inside = _inside(path, project)
        return (inside is not None and (inside in mine or inside in foreign)) or str(path.absolute()) in global_owned

    # Whatever any earlier Star Code version left for this platform, with or without a receipt.
    covered: list[Path] = []
    layout_bases = bases or (("home", "config", "codex") if project == top else ("project",))
    for folder, paths in layout_paths(adapter, project, layout_bases):
        keep = []
        for path in paths:
            if not owned(path):
                keep.append(path)
            elif path.is_dir() and not path.is_symlink():
                keep += [item for item in _files_of(path, 10000) if not owned(item)]
        if keep:
            covered += keep
            items.append({"kind": "layout", "family": EARLIER, "paths": [str(path) for path in keep],
                          "show": _layout_show(folder, keep, project)})

    def is_covered(path: Path) -> bool:
        return any(path == done or done in path.parents for done in covered)

    new = set(files or {})
    for name in sorted(new):
        path = project / name
        if name in starmerge.MERGEABLE or name in mine or name in foreign or not (path.exists() or path.is_symlink()):
            continue
        if is_covered(path):
            continue
        # An identical copy with no receipt is in the way too: the install never takes over files it did not put there.
        items.append({"kind": "path", "family": EARLIER, "path": str(path),
                      "show": f"{_label(path, project)} (in the way of the new install)"})
    catalog = project / starmerge.CATALOG
    if (adapter == "chatgpt" and project != top and starmerge.CATALOG not in mine and starmerge.CATALOG not in foreign
            and catalog.is_file() and not catalog.is_symlink()):
        try:
            listed = json.loads(catalog.read_bytes())
        except (OSError, ValueError):
            listed = None
        if isinstance(listed, dict) and any(isinstance(entry, dict) and entry.get("name") == starmerge.PLUGIN_NAME
                                            for entry in listed.get("plugins", []) if isinstance(listed.get("plugins"), list)):
            items.append({"kind": "catalog", "family": EARLIER, "file": str(catalog),
                          "show": f"the Star Code entry in {_label(catalog, project)} ({EARLIER})"})
    seen = {item.get("path") for item in items} | {str(path) for path in covered}
    for base, relative in places["folders"]:
        if bases and base not in bases:
            continue
        folder = _place(base, relative, project)
        if folder.is_symlink() or not folder.is_dir():
            continue
        for entry in sorted(folder.iterdir()):
            if entry.name.startswith(".") or str(entry) in seen or is_covered(entry):
                continue
            try:
                inside = entry.relative_to(project).as_posix()
            except ValueError:
                inside = None
            if inside is not None and (inside in foreign or inside in mine or any(
                    name == inside or name.startswith(inside + "/") for name in new)):
                continue
            if str(entry.absolute()) in global_owned:
                continue  # the global install's own file
            label = entry_family(entry)
            if label:
                seen.add(str(entry))
                items.append({"kind": "path", "family": label, "path": str(entry),
                              "show": f"{_label(entry, project)} ({label})"})
    for base, relative in places["settings"]:
        if bases and base not in bases:
            continue
        path = _place(base, relative, project)
        if path.is_symlink() or not path.is_file():
            continue
        try:
            data = json.loads(path.read_bytes())
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        for key in (("enabledPlugins", "extraKnownMarketplaces") if adapter == "claude" else ("plugin",)):
            value = data.get(key)
            entries = sorted(value) if isinstance(value, dict) else [v for v in value if isinstance(v, str)] \
                if isinstance(value, list) else []
            for entry in entries:
                label = _plugin_family(entry)
                if label:
                    items.append({"kind": "setting", "family": label, "file": str(path), "key": key, "entry": entry,
                                  "show": f"{entry} in {_label(path, project)} ({label})"})
    looked: set[str] = set()
    for base, relative in places.get("hook_files", ()) + places["settings"]:
        if bases and base not in bases:
            continue
        path = _place(base, relative, project)
        inside = _inside(path, project)
        if str(path) in looked or path.is_symlink() or not path.is_file():
            continue
        looked.add(str(path))
        if inside is not None and (inside in foreign or (inside in mine and inside not in own_merged)):
            continue
        if str(path.absolute()) in global_owned and str(path.absolute()) not in global_merged:
            continue
        try:
            data = json.loads(path.read_bytes())
        except (OSError, ValueError):
            continue
        found = clashing_rules(adapter, data)
        if found:
            items.append({"kind": "rules", "family": CLASH, "file": str(path), "rules": found,
                          "show": f"{_label(path, project)}: {'; '.join(rule['what'] for rule in found)} ({CLASH})"})
    looked = set()
    for base, relative in places.get("hook_files", ()):
        if bases and base not in bases:
            continue
        path = _place(base, relative, project)
        relative = _inside(path, project)
        if str(path) in looked:
            continue
        looked.add(str(path))
        if relative is not None and (relative in foreign or (relative in mine and relative not in own_merged)):
            continue
        if str(path.absolute()) in global_owned and str(path.absolute()) not in global_merged:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        try:
            data = json.loads(path.read_bytes())
        except (OSError, ValueError):
            continue
        grouped: dict[str, list[list[str]]] = {}
        for event, command in _hook_entries(data):
            if (relative in own_merged or str(path.absolute()) in global_merged) and all(
                    mark in command for mark in starmerge.HOOK_MARKS):
                continue  # an install's own hook entries; its receipt takes them out
            label = hook_family(command) or (CLASH if _clashing_hook(event, command) else None)
            if label and [event, command] not in grouped.get(label, []):
                grouped.setdefault(label, []).append([event, command])
        # One line for each tool's hooks in one file, so the list stays short.
        for label, hooks in grouped.items():
            events = ", ".join(dict.fromkeys(event for event, _ in hooks))
            many = "hooks" if len(hooks) > 1 else "hook"
            items.append({"kind": "hook", "family": label, "file": str(path), "hooks": hooks,
                          "show": f"{label} {many} on {events} in {_label(path, project)}: {_short(hooks[0][1])}"})
    if adapter == "claude" and not bases:
        for plugin in _claude_plugins(project):
            label = _plugin_family(plugin.get("id", ""))
            if label and plugin.get("scope") in ("user", "project", "local"):
                items.append({"kind": "plugin", "family": label, "id": plugin["id"], "scope": plugin["scope"],
                              "install_path": plugin.get("installPath", ""),
                              "show": f"Claude Code plugin {plugin['id']} ({plugin['scope']} scope, {label})"})
    foreign_files = {name for record in others.values() for name in record.get("merged_files", {})}
    looked = set()
    for base, relative in places["instructions"]:
        if bases and base not in bases:
            continue
        path = _place(base, relative, project)
        relative = _inside(path, project)
        if str(path) in looked:
            continue
        looked.add(str(path))
        if relative is not None and (relative in foreign_files or (relative in mine and relative not in own_merged)):
            continue
        if str(path.absolute()) in global_owned and str(path.absolute()) not in global_merged:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        original = path.read_bytes().decode("utf-8", errors="replace")
        if relative in own_merged or str(path.absolute()) in global_merged:
            split = starmerge.split_marked(original.encode("utf-8"), CleanupError)
            if split is not None:
                original = (split[0] + split[2]).decode("utf-8", errors="replace")
        for heading, label in section_families(original):
            note = " (rules that clash with Star Code)" if label == CLASH else ""
            items.append({"kind": "section", "family": label, "file": str(path), "heading": heading,
                          "show": f"{_label(path, project)}: {heading}{note}"})
    if workspace is not None and not bases:
        items += _workspace_items(adapter, Path(workspace).absolute(), project)
    return items


def _workspace_items(adapter: str, workspace: Path, project: Path) -> list[dict]:
    """What a global install also clears in the folder it runs from: a per-project Star Code of any version and
    anything else there that would clash with the global one. Only that folder's own places are looked at."""
    top = home().absolute()
    if workspace == project or workspace == top or workspace in top.parents or workspace.parent == workspace:
        return []
    record = _receipts(workspace).get(adapter)
    where = _label(workspace, project)
    items = []
    for item in plan(adapter, workspace, None, record, None, bases=("project",)):
        if item["kind"] == "previous":
            items.append({"kind": "workspace", "family": EARLIER, "workspace": str(workspace),
                          "show": f"{where}: Star Code {item['version']} installed for that project only "
                                  f"(it would clash with the global one)"})
        elif item["kind"] == "layout" and not record:
            items.append(dict(item, show=f"{where}: {item['show']} (a per-project Star Code; it would clash with "
                                         f"the global one)"))
        else:
            items.append(dict(item, show=f"{where}: {item['show']}"))
    return items


def _short(command: str, limit: int = 90) -> str:
    one = " ".join(command.split())
    return one if len(one) <= limit else one[:limit - 3] + "..."


def approval(items: list[dict]) -> str:
    """A short code for one exact list. The install removes nothing unless it gets this code back."""
    shown = json.dumps([item["show"] for item in items], ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(shown).hexdigest()[:16]


def summary(items: list[dict]) -> list[str]:
    return [item["show"] for item in items]


# ---------- backups ----------

class Backup:
    """One backup folder: every saved file or folder goes in ``saved/``, and the manifest says where it came from."""

    def __init__(self, project: Path, adapter: str):
        self.project = Path(project).absolute()
        folder = self.project / ".star-code"
        if folder.is_symlink():
            raise CleanupError("The .star-code folder is a link.")
        folder.mkdir(mode=0o700, exist_ok=True)
        ignore = folder / ".gitignore"
        if not ignore.exists():
            ignore.write_text("# Star Code keeps this folder private. Nothing in it belongs in Git.\n*\n",
                              encoding="utf-8")
        root = self.project / BACKUP_FOLDER
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        for counter in range(1000):
            self.path = root / (f"{stamp}-{adapter}" + (f"-{counter}" if counter else ""))
            try:
                self.path.mkdir(mode=0o700)
                break
            except FileExistsError:
                continue
        else:
            raise CleanupError("Could not create a backup folder.")
        self.manifest = {"format": 1, "adapter": adapter, "created": stamp, "previous_version": None,
                         "saved": [], "plugins": [], "removed": []}
        self.write()

    def write(self) -> None:
        write_manifest(self.path, self.manifest)

    def save(self, path: Path) -> None:
        """Copy one file or folder into the backup, once. Links are kept as links."""
        path = Path(path)
        if any(item["path"] == str(path) for item in self.manifest["saved"]):
            return
        if not (path.exists() or path.is_symlink()):
            return
        stored = f"saved/{len(self.manifest['saved']):04d}-{path.name}"
        target = self.path / stored
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.is_dir() and not path.is_symlink():
            shutil.copytree(path, target, symlinks=True)
        else:
            shutil.copy2(path, target, follow_symlinks=False)
        self.manifest["saved"].append({"path": str(path), "stored": stored,
                                       "folder": path.is_dir() and not path.is_symlink()})
        self.write()


def read_manifest(backup: Path) -> dict:
    try:
        data = json.loads((backup / MANIFEST).read_bytes())
    except (OSError, ValueError) as error:
        raise CleanupError(f"The backup {backup.name} has no readable manifest.") from error
    if not isinstance(data, dict) or data.get("format") != 1:
        raise CleanupError(f"The backup {backup.name} has an unexpected manifest.")
    return data


def write_manifest(backup: Path, data: dict) -> None:
    starmerge.atomic_write(backup / MANIFEST, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def _delete(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def _prune(project: Path, names) -> None:
    for name in sorted(set(names), key=lambda item: -item.count("/")):
        try:
            (project / name).rmdir()
        except OSError:
            pass


def _remove_previous(project: Path, adapter: str, record: dict, backup: Backup) -> None:
    """Back up and take out an earlier install's files, its part of shared files and its receipt."""
    receipt = project / f".star-code-install-{adapter}.json"
    for name in (*record.get("files", {}), *record.get("merged_files", {})):
        backup.save(project / name)
    for extra in (receipt, project / f".star-code-install-{adapter}.pending",
                  project / f".star-code-install-{adapter}.cleanup"):
        backup.save(extra)
    for name in record.get("files", {}):
        _delete(project / name)
    for name, info in record.get("merged_files", {}).items():
        path = project / name
        if not path.is_file():
            continue
        data = path.read_bytes()
        try:
            if starmerge.current_digest(name, data, CleanupError) is None:
                continue
            starmerge.atomic_write(path, starmerge.unmerge(name, data, info.get("separator", "").encode("ascii"),
                                                           CleanupError))
        except CleanupError:
            if name in starmerge.JSON_MERGEABLE:
                raise
            text, _ = strip_sections(data.decode("utf-8", errors="replace"), clashes=False)
            starmerge.atomic_write(path, text.encode("utf-8"))
    for extra in (project / f".star-code-install-{adapter}.pending", project / f".star-code-install-{adapter}.cleanup",
                  receipt):
        _delete(extra)
    _prune(project, record.get("directories", []))


def clear(adapter: str, project: Path, items: list[dict], previous: dict | None, files: dict[str, bytes] | None) -> dict:
    """Back up and remove everything ``plan`` listed. Return the backup folder name and what was done."""
    project = Path(project).absolute()
    backup = Backup(project, adapter)
    manifest = backup.manifest
    if previous:
        manifest["previous_version"] = previous.get("version", "unknown")
        _remove_previous(project, adapter, previous, backup)
    sections: dict[str, list[str]] = {}
    for item in items:
        kind = item["kind"]
        if kind == "path":
            path = Path(item["path"])
            backup.save(path)
            _delete(path)
        elif kind == "setting":
            path = Path(item["file"])
            backup.save(path)
            try:
                data = json.loads(path.read_bytes())
            except (OSError, ValueError):
                continue
            value = data.get(item["key"])
            if isinstance(value, dict):
                value.pop(item["entry"], None)
            elif isinstance(value, list) and item["entry"] in value:
                value.remove(item["entry"])
            starmerge.atomic_write(path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        elif kind == "hook":
            path = Path(item["file"])
            backup.save(path)
            try:
                data = json.loads(path.read_bytes())
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                for event, command in item.get("hooks") or [[item["event"], item["command"]]]:
                    _drop_hook(data, event, command)
                starmerge.atomic_write(path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        elif kind == "plugin":
            install_path = Path(item["install_path"]) if item.get("install_path") else None
            if install_path and install_path.is_dir():
                backup.save(install_path)
            result = _run_cli(["plugin", "uninstall", item["id"], "--scope", item["scope"]], project)
            manifest["plugins"].append({"id": item["id"], "scope": item["scope"],
                                        "removed": result is not None and result.returncode == 0})
        elif kind == "section":
            sections.setdefault(item["file"], []).append(item["heading"])
        elif kind == "workspace":
            workspace = Path(item["workspace"])
            record = _receipts(workspace).get(adapter)
            if record:
                _remove_previous(workspace, adapter, record, backup)
            path = Path(item["path"]) if item.get("path") else None
            if path is not None and (path.exists() or path.is_symlink()):
                backup.save(path)
                _delete(path)
        elif kind == "rules":
            path = Path(item["file"])
            backup.save(path)
            try:
                data = json.loads(path.read_bytes())
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                for rule in item["rules"]:
                    _drop_rule(data, rule)
                starmerge.atomic_write(path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        elif kind == "layout":
            for name in item["paths"]:
                path = Path(name)
                if path.exists() or path.is_symlink():
                    backup.save(path)
                    _delete(path)
        elif kind == "catalog":
            path = Path(item["file"])
            backup.save(path)
            try:
                data = json.loads(path.read_bytes())
            except (OSError, ValueError):
                continue
            data["plugins"] = [entry for entry in data.get("plugins", [])
                               if not (isinstance(entry, dict) and entry.get("name") == starmerge.PLUGIN_NAME)]
            if not data["plugins"] and str(data.get("name", "")).startswith("star-code"):
                _delete(path)  # the list held nothing but Star Code
            else:
                starmerge.atomic_write(path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        manifest["removed"].append(item["show"])
        backup.write()
    for file in sections:
        path = Path(file)
        if not path.is_file():
            continue
        backup.save(path)
        text, _ = strip_sections(path.read_bytes().decode("utf-8", errors="replace"))
        starmerge.atomic_write(path, text.encode("utf-8"))
    backup.write()
    return {"backup": backup.path.name, "backup_folder": _label(backup.path, project), "removed": manifest["removed"]}


# ---------- listing and restoring ----------

def list_backups(project: Path) -> list[dict]:
    root = Path(project).absolute() / BACKUP_FOLDER
    if not root.is_dir():
        return []
    result = []
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        try:
            manifest = read_manifest(folder)
        except CleanupError:
            continue
        result.append({"backup": folder.name, "adapter": manifest.get("adapter"), "created": manifest.get("created"),
                       "previous_version": manifest.get("previous_version"), "removed": manifest.get("removed", []),
                       "restored": manifest.get("restored")})
    return result


def restore(project: Path, name: str) -> dict:
    """Put one backup back exactly as it was before that install.

    What the newer install added for that platform is taken out first, and every file it would
    overwrite is saved in the same backup under ``before-restore/``, so a restore can itself be undone.
    """
    project = Path(project).absolute()
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-z][a-z0-9-]*?(?:-[0-9]+)?", name or ""):
        raise CleanupError("Name one backup from the list, for example 20261212T040000Z-claude.")
    backup = project / BACKUP_FOLDER / name
    manifest = read_manifest(backup)
    adapter = manifest.get("adapter", "")
    aside = backup / "before-restore"
    aside.mkdir(exist_ok=True)
    count = len(list(aside.iterdir()))

    def keep_aside(path: Path) -> None:
        nonlocal count
        if path.exists() or path.is_symlink():
            target = aside / f"{count:04d}-{path.name}"
            count += 1
            if path.is_dir() and not path.is_symlink():
                shutil.copytree(path, target, symlinks=True)
            else:
                shutil.copy2(path, target, follow_symlinks=False)

    taken_out = []
    receipt = project / f".star-code-install-{adapter}.json"
    if receipt.is_file():
        try:
            current = json.loads(receipt.read_bytes())
        except ValueError as error:
            raise CleanupError("The current installation receipt cannot be read.") from error
        for file in (*current.get("files", {}), *current.get("merged_files", {})):
            keep_aside(project / file)
        keep_aside(receipt)
        for file in current.get("files", {}):
            _delete(project / file)
            taken_out.append(file)
        for file, info in current.get("merged_files", {}).items():
            path = project / file
            if path.is_file() and starmerge.current_digest(file, path.read_bytes(), CleanupError) is not None:
                starmerge.atomic_write(path, starmerge.unmerge(file, path.read_bytes(),
                                                               info.get("separator", "").encode("ascii"), CleanupError))
        _delete(receipt)
        _prune(project, current.get("directories", []))
    put_back = []
    for item in manifest.get("saved", []):
        source = backup / item["stored"]
        target = Path(item["path"])
        if not (source.exists() or source.is_symlink()):
            continue
        keep_aside(target)
        _delete(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        if item.get("folder"):
            shutil.copytree(source, target, symlinks=True)
        else:
            shutil.copy2(source, target, follow_symlinks=False)
        put_back.append(_label(target, project))
    reinstall = []
    for plugin in manifest.get("plugins", []):
        if not plugin.get("removed"):
            continue
        outcome = _run_cli(["plugin", "install", plugin["id"], "--scope", plugin["scope"]], project)
        if outcome is None or outcome.returncode:
            reinstall.append(f"claude plugin install {plugin['id']} --scope {plugin['scope']}")
    manifest["restored"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    write_manifest(backup, manifest)
    result = {"summary": "restored", "backup": name, "adapter": adapter, "taken_out": taken_out, "put_back": put_back,
              "previous_version": manifest.get("previous_version")}
    if reinstall:
        result["reinstall_yourself"] = reinstall
    return result
