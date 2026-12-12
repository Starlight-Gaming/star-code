# Star Code 0.4 on macOS

## What this is

This page lists what is different about Star Code on a Mac: Python, the shell, where each coding agent keeps its settings, the hooks, the sudo password box, file permissions, line endings and drives. Each install guide ([Claude Code](CLAUDE-INSTALL.md), [Codex](CHATGPT-INSTALL.md), [Google Antigravity](ANTIGRAVITY-INSTALL.md), [OpenCode](OPENCODE-INSTALL.md)) says what to install. The code that handles the differences between operating systems is in one place, `shared/system.py`, so a fix is made once for every coding agent.

## Python

- Use Python 3.9 or newer: `python3 --version`. The `python3` that comes with Apple's command line tools works, and so does one from python.org or Homebrew.
- Every step says `python3`.

## Shell

The Terminal's shell is zsh. Commands in these guides work the same in zsh and bash:

```sh
python3 -B install.py preview claude
python3 -B install.py install claude --approve CODE
python3 -B install.py install claude "$HOME/Projects/My App"
python3 -B tests/run.py claude
```

## Where each coding agent keeps its settings

| Coding agent | User settings (global install) | In the project (per-project install) |
| --- | --- | --- |
| Claude Code | `~/.claude/` (settings.json, skills, commands, agents, hooks) | `.claude/`, `CLAUDE.md` |
| Codex | `~/.codex/`, or `CODEX_HOME` if you set it, and `~/.agents/plugins/marketplace.json` | `plugins/star-code/`, `.agents/`, `.codex/`, `AGENTS.md` |
| Antigravity | `~/.gemini/config/plugins/star-code/` (plugin), `~/.gemini/` | `.agents/plugins/star-code/`, `.gemini/`, `GEMINI.md` |
| OpenCode | `~/.config/opencode/`, or `XDG_CONFIG_HOME` if you set it | `.opencode/`, `AGENTS.md` |

In the [Shell](#shell) commands above, `install claude --approve CODE` installs globally, for every project; adding a project folder, as in the third command, installs into that project only. A global install keeps its receipt in `~/.star-code-install-ADAPTER.json` and its backups in `~/.star-code/backups/`; a per-project install keeps both in the project. Antigravity's own `config.json` is never read or changed.

## Hooks

Hooks run `python3 -B ...` in `sh`. Claude Code's global hooks name `$HOME/.claude/shared/hooks.py`, Codex sets the plugin folder, and Antigravity runs hooks from the plugin folder; each hook then finds the project that is open. Apps opened from the Dock sometimes see a shorter `PATH` than the Terminal; if a hook says Python can't be found, open the app from the Terminal once or install Python where `/usr/bin/python3` or `/opt/homebrew/bin/python3` points to it.

## Sudo password box

Sudo runs a command with administrator rights. When a command uses sudo and sudo needs a password, the macOS password dialog opens (through `osascript`) and the password goes straight to sudo. The assistant never sees it, and nothing shows when sudo needs no password.

- The dialog needs a logged-in desktop session. Over SSH there is no dialog, and sudo stops without a password.
- The box is a plain `display dialog` with a hidden answer and Cancel and OK buttons. Cancel stops the command.
- This dialog has not yet been tried on a real Mac. The hands-on check below covers it.

## File permissions

Star Code makes its private files in `.star-code/` readable by you only (mode 600) and its sudo helpers runnable by you only (mode 700). New installed files follow your umask.

## Line endings

Star Code writes every file with LF line endings, the Mac's own, so nothing changes.

## Folders and drives

APFS and Mac OS Extended drives support the hard links the installer uses. Some network and exFAT drives don't, and the install stops there without changing anything.

## Hands-on check

1. Install with the install guide for each coding agent you use (Claude Code, Codex, Antigravity or OpenCode).
2. Check the yes or no list shows the old Star Code, the overlapping plugins and their old hooks; say yes.
3. Run the preview again: it says `already installed`.
4. In Claude Code, type `/hooks` and check only Star Code's hooks are left from Star Code and those plugins.
5. Turn on autonomous mode, run a command with sudo and check the macOS password dialog opens.
6. Restore the backup with `python3 -B install.py restore ADAPTER --backup NAME` (add `"PROJECT"` for a per-project install) and check the old files are back.
7. Run `python3 -B tests/run.py ADAPTER` and `python3 -B selftest.py ADAPTER --owner NAME` (see the install guide's Self-test section).
