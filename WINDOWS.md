# Star Code 0.4 on Windows

## What this is

This page lists what is different about Star Code on Windows: how Python starts, the shell, where each coding agent keeps its settings, the hooks, the admin prompt, file permissions, line endings and drives. Each install guide ([Claude Code](CLAUDE-INSTALL.md), [Codex](CHATGPT-INSTALL.md), [Google Antigravity](ANTIGRAVITY-INSTALL.md), [OpenCode](OPENCODE-INSTALL.md)) says what to install. The code that handles these differences is in one place, `shared/system.py`, so a fix for Windows is made once for every coding agent.

> **Status: not yet tested on a real Windows desktop.** The automated tests run on a Windows machine on GitHub (`windows-latest`) for every coding agent. Running Star Code inside Claude Code, Codex, Antigravity or OpenCode on a Windows desktop has not been tried yet. Please report what you find.

## Python

- Install Python 3.9 or newer from python.org, which includes the `py` launcher.
- Start Python with `py -3` wherever a step says `python3`. If `py` isn't there, `python` works when it starts Python 3.9 or newer.
- The installer writes `py -3` into the coding agent's rules, so the assistant uses it too.

## Shell

Commands for Windows in these guides are for PowerShell. Use `\` or `/` in paths, and put a path with spaces in double quotes:

```powershell
py -3 -B install.py preview claude
py -3 -B install.py install claude --approve CODE
py -3 -B install.py install claude "$env:USERPROFILE\Projects\My App"
py -3 -B tests\run.py claude
```

## Where each coding agent keeps its settings

`~` below is your user folder, `%USERPROFILE%` (`$env:USERPROFILE` in PowerShell). The clean install looks in these places on Windows, the same as on macOS and Linux:

| Coding agent | User settings (global install) | In the project (per-project install) |
| --- | --- | --- |
| Claude Code | `%USERPROFILE%\.claude\` (settings.json, skills, commands, agents, hooks) | `.claude\`, `CLAUDE.md` |
| Codex | `%USERPROFILE%\.codex\`, or `CODEX_HOME` if you set it, and `%USERPROFILE%\.agents\plugins\marketplace.json` | `plugins\star-code\`, `.agents\`, `.codex\`, `AGENTS.md` |
| Antigravity | `%USERPROFILE%\.gemini\config\plugins\star-code\` (plugin), `%USERPROFILE%\.gemini\` | `.agents\plugins\star-code\`, `.gemini\`, `GEMINI.md` |
| OpenCode | `%USERPROFILE%\.config\opencode\`, or `XDG_CONFIG_HOME` if you set it | `.opencode\`, `AGENTS.md` |

In the [Shell](#shell) commands above, `install claude --approve CODE` installs globally, for every project; adding a project folder, as in the third command, installs into that project only. A global install keeps its receipt in `%USERPROFILE%\.star-code-install-ADAPTER.json` and its backups in `%USERPROFILE%\.star-code\backups\`; a per-project install keeps both in the project. In the installed rules, `~` means your user folder. Antigravity's own `config.json` is never read or changed.

## Hooks

- **Claude Code:** each hook is written for PowerShell with `"shell": "powershell"`, so it doesn't need Git Bash. A global install runs `py -3 -B "$env:USERPROFILE/.claude/shared/hooks.py"`, a per-project install `py -3 -B "$env:CLAUDE_PROJECT_DIR/.claude/shared/hooks.py"`. If `py` is missing, the session-start and tool hooks stop the step and say so; the message and stop hooks let you carry on.
- **Codex:** each hook has a `commandWindows` that Codex runs through `cmd.exe`: `py -3 -B "${PLUGIN_ROOT}/shared/hooks.py" ...`.
- **Antigravity:** hooks run `py -3 -B shared/hooks.py ...` from the plugin folder.
- **OpenCode:** the plugin starts `py -3` when it runs on Windows.

Hooks for Claude Code and Antigravity are written for the system you install on. If you open the same project folder on a Mac or Linux computer too, run the install there as well.

## Admin prompt (sudo)

Sudo runs a command with administrator rights. Windows has no sudo password box, and Star Code never types or sees a password on Windows:

- `sudo` (built into Windows 11 24H2 and later; turn it on in Settings, System, For developers), `gsudo`, `runas` and `Start-Process -Verb RunAs` all open the Windows UAC prompt, which Windows shows itself.
- Outside autonomous mode, Star Code asks you before them, the same as before sudo. In autonomous mode they go through, and the UAC prompt is the one prompt you see.

## File permissions

On macOS and Linux, Star Code makes its private files in `.star-code\` readable by you only (mode 600). Windows has no such modes, so those files rely on your user folder's normal Windows permissions. Keep projects inside your user folder, not in a shared folder.

## Line endings

Star Code writes every file with LF line endings, and its install receipt checks each file's contents. If Git is set to `core.autocrlf=true`, Git may turn LF into CRLF when it checks the project out, and the next preview reports those files as changed. Install Star Code in the project folder itself rather than copying its files through Git, or add this line to the project's `.gitattributes`:

```
.claude/** .codex/** .agents/** .opencode/** plugins/star-code/** text eol=lf
```

A clone of Star Code itself already keeps LF line endings, because its repository has a `.gitattributes` file that asks for them.

## Folders and drives

The installer uses hard links to swap files in safely, so install on an NTFS drive (your normal C: drive). FAT32 and exFAT drives and some network drives don't support hard links, and the install stops there without changing anything.

## Hands-on check (when a Windows computer is available)

1. Install with your coding agent's install guide, in PowerShell.
2. Check the yes or no list shows the old Star Code, the overlapping plugins and their old hooks.
3. Run the preview again: it says `already installed`.
4. In Claude Code, type `/hooks` and check the Star Code hooks show `powershell`.
5. Run a command with `sudo` or `Start-Process -Verb RunAs` and check the UAC prompt opens.
6. Restore the backup with `py -3 -B install.py restore ADAPTER --backup NAME` (add `"PROJECT"` for a per-project install).
7. Run `py -3 -B tests\run.py ADAPTER` and `py -3 -B selftest.py ADAPTER --owner NAME` (see the install guide's Self-test section).
