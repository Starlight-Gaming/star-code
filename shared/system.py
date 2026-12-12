"""What changes between Windows, macOS and Linux, kept in one place.

Every adapter and the installer ask this module, so a fix for one operating system is made once:

- ``current()`` names the system Star Code is installing or running on: ``windows``, ``mac`` or ``linux``.
  ``STAR_CODE_OS`` overrides it, to render files for another system or to test one.
- ``python()`` is how a hook or a step starts Python there: ``py -3`` on Windows, ``python3`` elsewhere.
- ``hook()`` builds one hook command in the shell each app uses for hooks there: PowerShell on Windows,
  ``sh`` on macOS and Linux.
- ``GUIDES`` names each system's own guide (``WINDOWS.md``, ``MAC.md``, ``LINUX.md``).

Standard library only, and no network.
"""

from __future__ import annotations

import os
import sys

OS_ENV = "STAR_CODE_OS"
SYSTEMS = ("windows", "mac", "linux")
GUIDES = {"windows": "WINDOWS.md", "mac": "MAC.md", "linux": "LINUX.md"}
NAMES = {"windows": "Windows", "mac": "macOS", "linux": "Linux"}
_ALIASES = {"windows": "windows", "win": "windows", "win32": "windows", "nt": "windows",
            "mac": "mac", "macos": "mac", "darwin": "mac", "osx": "mac", "linux": "linux"}
# How each system's admin prompt works. Star Code never sees or types a password on any of them.
ADMIN_PROMPT = {
    "mac": "sudo opens the macOS password dialog (osascript) when it needs your password",
    "linux": "sudo opens a desktop password box (kdialog, ksshaskpass, zenity or ssh-askpass) when it needs your password",
    "windows": "sudo, gsudo or Start-Process -Verb RunAs opens the Windows UAC prompt, which Windows itself shows",
}


def current() -> str:
    """Return ``windows``, ``mac`` or ``linux`` for this computer, or for ``STAR_CODE_OS`` when set."""
    chosen = os.environ.get(OS_ENV, "").strip().casefold()
    if chosen:
        if chosen not in _ALIASES:
            raise ValueError(f"{OS_ENV} must be one of: {', '.join(SYSTEMS)}")
        return _ALIASES[chosen]
    if os.name == "nt":
        return "windows"
    return "mac" if sys.platform == "darwin" else "linux"


def python(system: str | None = None) -> str:
    """The command that starts Python 3 on ``system``: the py launcher on Windows, python3 elsewhere."""
    return "py -3" if (system or current()) == "windows" else "python3"


def hook(host: str, event: str, script: str, root: str | None, fail_open: bool,
         system: str | None = None) -> dict:
    """The command fields of one hook handler for ``host`` on ``system``.

    ``script`` is the hook script's path under ``root``, the environment variable the app sets for the
    project or plugin folder (``None`` when the app runs hooks from the plugin folder itself).
    ``fail_open`` turns any failure into exit code 1, an ordinary hook error, so a broken install never
    blocks typing or stopping.

    - Claude Code runs a hook in ``sh`` on macOS and Linux. On Windows Star Code names PowerShell
      (``"shell": "powershell"``), so the command never depends on Git Bash being installed.
    - Codex reads ``commandWindows`` on Windows, where it runs hooks through ``cmd.exe``, and ``command``
      everywhere else, so one Codex file works on every system.
    - Antigravity runs plugin hooks from the plugin folder, so the command names no variable and works in
      any shell; on Windows it starts Python with the py launcher.
    """
    system = system or current()
    if root:
        path = f'"${{{root}}}/{script}"' if root == "CLAUDE_PLUGIN_ROOT" else f'"${root}/{script}"'
    else:
        path = script
    posix = f"python3 -B {path} --host {host} --event {event}"
    if fail_open:
        # Python exits 2 when it cannot open the script, and exit 2 blocks these events.
        posix += " || exit 1"
    if host == "codex":
        windows = f'py -3 -B "${{{root}}}/{script}"' if root else f"py -3 -B {script}"
        windows += f" --host {host} --event {event}" + (" || exit /b 1" if fail_open else "")
        return {"command": posix, "commandWindows": windows}
    if system != "windows":
        return {"command": posix}
    if host == "claude":
        target = f'"$env:{root}/{script}"' if root else f'"{script}"'
        missing = "exit 1" if fail_open else "exit 127"
        ending = "if ($LASTEXITCODE) { exit 1 }" if fail_open else "exit $LASTEXITCODE"
        command = (f"if (-not (Get-Command py -ErrorAction SilentlyContinue)) {{ {missing} }}; "
                   f"& py -3 -B {target} --host {host} --event {event}; {ending}")
        return {"command": command, "shell": "powershell"}
    command = f"py -3 -B {path} --host {host} --event {event}"
    return {"command": command + (" || exit /b 1" if fail_open else "")}
