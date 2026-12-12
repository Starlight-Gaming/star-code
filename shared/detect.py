"""DACI, the first two steps of every Star Code install: Detect the app and the system, then Announce them.

DACI is the install's fixed order: **D**etect, **A**nnounce, **C**lean, **I**nstall. This module does the first two.
The clean install in install.py does the other two, under the one yes.

- ``running_in()`` names the coding apps this process is running inside, from the markers each app sets for the
  commands it runs (for example ``CLAUDECODE`` in Claude Code and ``CODEX_THREAD_ID`` in Codex). That is the
  strongest evidence there is, so a mismatch with the chosen app stops the install.
- ``installed()`` lists the apps that have a settings folder or a command on this computer. That only shows an app
  is installed, not which one is running, so it never stops an install by itself.
- ``check()`` compares the chosen app with that evidence and returns the announcement, such as
  "Installing for Codex on Linux", or raises ``Mismatch`` when the evidence points to another app.

Standard library only, and no network. Nothing here reads files or runs a program; it looks at names only.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from shared import system

# What each app is called, keyed by Star Code's adapter name.
APPS = {"claude": "Claude Code", "chatgpt": "Codex", "antigravity": "Google Antigravity", "opencode": "OpenCode"}
# Markers each app sets in the environment of the commands it runs. Any one of them is enough.
MARKERS = {
    "claude": ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID"),
    "chatgpt": ("CODEX_THREAD_ID", "CODEX_SANDBOX", "CODEX_CI"),
    "antigravity": ("ANTIGRAVITY_AGENT", "ANTIGRAVITY_PROJECT_ID"),
    "opencode": ("OPENCODE", "OPENCODE_PID", "OPENCODE_BIN_PATH", "OPENCODE_SERVER", "OPENCODE_CLIENT"),
}
# Where each app keeps its own settings, under the home folder, and the command it puts on the PATH.
FOLDERS = {"claude": (".claude",), "chatgpt": (".codex",), "antigravity": (".gemini/config", ".antigravity"),
           "opencode": (".config/opencode",)}
COMMANDS = {"claude": ("claude",), "chatgpt": ("codex",), "antigravity": ("antigravity", "agy"),
            "opencode": ("opencode",)}
# Tells install.py that the person asked for an app other than the one this runs in, so the mismatch is on purpose.
OTHER_APP_FLAG = "--for-another-app"


class Mismatch(ValueError):
    """The chosen app is not the app the evidence shows."""


def running_in(environ=None) -> list[str]:
    """The adapters whose markers are set, in a fixed order."""
    environ = os.environ if environ is None else environ
    return [app for app, names in MARKERS.items() if any(environ.get(name) for name in names)]


def installed(home=None, which=shutil.which) -> dict[str, list[str]]:
    """For each app, the plain evidence that it is on this computer: its settings folder and its command."""
    home = Path(home or Path.home())
    found = {}
    for app in APPS:
        evidence = [f"~/{folder}" for folder in FOLDERS[app] if (home / folder).is_dir()]
        evidence += [f"the {command} command" for command in COMMANDS[app] if which(command)]
        if evidence:
            found[app] = evidence
    return found


def announcement(app: str, os_name: str | None = None) -> str:
    """The sentence an install says before it changes anything."""
    return f"Installing for {APPS[app]} on {system.NAMES[os_name or system.current()]}"


def check(app: str, environ=None, another_app: bool = False, os_name: str | None = None) -> dict:
    """Detect and Announce. Raise Mismatch when the app this runs in is not the chosen one, unless the person asked
    for another app on purpose."""
    if app not in APPS:  # the manual adapter has no app to detect
        return {"announce": f"Installing the manual Star Code files on {system.NAMES[os_name or system.current()]}"}
    running = running_in(environ)
    if running and app not in running and not another_app:
        names = " and ".join(APPS[name] for name in running)
        raise Mismatch(
            f"This is running inside {names}, but the install was for {APPS[app]}. Nothing was changed. Run it "
            f"again for {names}, or, only if the person asked for {APPS[app]} on purpose, add {OTHER_APP_FLAG}.")
    result = {"announce": announcement(app, os_name)}
    if len(running) > 1:
        result["note"] = ("More than one app's markers are set (" + ", ".join(APPS[name] for name in running)
                          + f"), and {APPS[app]} is one of them.")
    elif not running:
        result["note"] = f"No app markers are set, so this goes by the choice of {APPS[app]}."
    return result
