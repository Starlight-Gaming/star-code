"""The welcome screen a person sees once, when Star Code's first install for an app finishes.

It is the end of DACI (Detect, Announce, Clean, Install). The screen is plain text that works in every app and on
every system:

1. "Welcome to Star Code"
2. one line on what DACI just did
3. Star Code's features as a bulleted list, in two columns when the terminal is wide enough, otherwise one
4. the commands that this app has, each with a few words on what it does

``first_time()`` and ``mark_welcomed()`` keep a small flag in the global Star Code folder (``~/.star-code``), one
entry per app with no personal data, so later reinstalls and updates show only the short summary. An earlier Star
Code had no such flag, so its users see the screen once. ``starcode.py welcome`` shows the screen again at any time.

Standard library only, and no network.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

WELCOME = "Welcome to Star Code"
APPS = {"claude": "Claude Code", "chatgpt": "Codex", "antigravity": "Google Antigravity", "opencode": "OpenCode"}
FLAG = "welcomed.json"
TWO_COLUMNS = 84  # narrower than this, the list is one column

FEATURES = (
    "Asks you only before sudo and pushes",
    "Checks for private details before every push",
    "Keeps your private terms in an encrypted list",
    "Installs cleanly every time, with a backup",
    "Helps you plan a new project from your idea",
    "Explains code and progress in plain English",
    "Tests, reviews and tidies your changes",
    "Keeps CODE_MAP.md and API_MAP.md up to date",
    "Keeps the work inside the project you chose",
    "Autonomous mode when you want it to just work",
)
# What each command does, in a few words. Only the commands an app has are shown.
COMMANDS = {
    "star-start": "start a project from your idea",
    "star-design": "plan how to build something",
    "star-structure": "sort out folders and modules",
    "star-clean": "make code clearer",
    "star-test": "test it and fix bugs",
    "star-review": "review a change",
    "star-explain": "explain code in plain English",
    "star-bounds": "check what is in scope",
    "star-hygiene": "dependencies, old files and branches",
    "star-compression": "find what makes the project big",
    "star-quality": "check the project's quality",
    "star-status": "see where the work stands",
    "starcode-pass": "a full read-only check of the project",
    "star-privacy": "open your private-terms list",
    "star-update": "check for a newer Star Code",
    "star-upgrade": "move to the newest Star Code",
    "star-versions": "pick a Star Code version",
    "autonomous-mode": "stop asking, with unsafe steps still blocked",
    "always-allow": "stop asking before pushes in this project",
}
# Codex and Antigravity load Star Code as skills: there you ask in words, and these few typed commands work.
TYPED = {"chatgpt": ("star-privacy", "autonomous-mode", "always-allow"), "antigravity": ("star-privacy",)}


def _flag_file(home=None) -> Path:
    home = Path(home or os.environ.get("STAR_CODE_HOME") or Path.home())
    return home / ".star-code" / FLAG


def _welcomed(home=None) -> list:
    try:
        data = json.loads(_flag_file(home).read_text(encoding="utf-8"))
        return [app for app in data.get("apps", []) if app in APPS]
    except (OSError, ValueError, AttributeError):
        return []


def first_time(app: str, home=None) -> bool:
    """True until Star Code 0.4 or later has finished an install for this app."""
    return app not in _welcomed(home)


def mark_welcomed(app: str, home=None) -> None:
    """Record that this app's first install is complete. The file holds only app names."""
    apps = sorted(set(_welcomed(home)) | {app})
    path = _flag_file(home)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"format": 1, "first_install_complete": True, "apps": apps}) + "\n",
                        encoding="utf-8")
    except OSError:
        pass  # without the flag the screen shows again next time, which is harmless


def forget_welcomed(app: str, home=None) -> None:
    """Forget that this app was welcomed, after Star Code's own uninstall, so the next install is a first install
    again: it shows the welcome screen and opens the private-terms list."""
    apps = [name for name in _welcomed(home) if name != app]
    path = _flag_file(home)
    try:
        if apps:
            path.write_text(json.dumps({"format": 1, "first_install_complete": True, "apps": apps}) + "\n",
                            encoding="utf-8")
        elif path.is_file():
            path.unlink()
    except OSError:
        pass  # a stale flag only means the next install shows the short summary


def commands_for(app: str, command_names=None) -> list:
    """(how to type it, what it does) for the commands this app has."""
    if app in TYPED:
        found = [(f"/{name}", COMMANDS[name]) for name in TYPED[app]]
        return found + [("or just say it", "for example: Star Code review my change")]
    names = command_names if command_names is not None else COMMANDS
    return [(f"/{name}", COMMANDS[name]) for name in COMMANDS if name in names]


def _columns(items, width):
    """Bulleted items in two columns when they fit in the width, otherwise one."""
    bullets = [f"- {item}" for item in items]
    left = max(len(b) for b in bullets) + 3
    if width is None or width < TWO_COLUMNS or left * 2 > width:
        return bullets
    half = (len(bullets) + 1) // 2
    rows = []
    for index in range(half):
        right = bullets[index + half] if index + half < len(bullets) else ""
        rows.append((bullets[index].ljust(left) + right).rstrip())
    return rows


def terminal_width(stream=None):
    """The terminal's width, or None when the output is not a terminal (so the list is one column)."""
    stream = stream or sys.stdout
    try:
        if not stream.isatty():
            return None
    except (AttributeError, ValueError):
        return None
    return shutil.get_terminal_size((80, 24)).columns


def screen(app: str, os_name: str, command_names=None, width=None) -> str:
    """The whole welcome screen as plain text."""
    name = APPS.get(app, "your coding app")
    lines = [WELCOME, "",
             f"DACI (say it Dacky) just ran: it Detected {name} on {os_name}, Announced it, Cleaned out what got in "
             "the way (backed up first, so it can come back), and Installed Star Code for every project.", "",
             "What Star Code does:"]
    lines += _columns(FEATURES, width)
    commands = commands_for(app, command_names)
    if commands:
        pad = max(len(typed) for typed, _ in commands) + 2
        lines += ["", "Commands:"] + [f"- {typed.ljust(pad)}{what}" for typed, what in commands]
    return "\n".join(lines)
