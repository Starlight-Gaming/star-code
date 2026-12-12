# Install Star Code 0.4 on Google Antigravity

## What this is

This guide installs Star Code into Google Antigravity, checks the install and runs its tests. It uses the `antigravity` adapter and leaves other coding agents' files and tests alone. For another coding agent, use [Claude Code and Claude desktop](CLAUDE-INSTALL.md), [ChatGPT desktop and Codex](CHATGPT-INSTALL.md) or [OpenCode](OPENCODE-INSTALL.md). Words such as hook, sudo, receipt and vault are explained in the [README's word list](README.md#words-used-in-these-docs).

## Contents

- [Before you start](#before-you-start)
- [What installing does](#what-installing-does)
- [Install](#install)
- [Sudo](#sudo)
- [Keep your own details out](#keep-your-own-details-out)
- [Self-test](#self-test)
- [Check](#check)
- [Tests](#tests)
- [Restore, update or remove](#restore-update-or-remove)

## Before you start

- **Python:** Python 3.9 or later. Nothing else is needed.
- **Your operating system:** Star Code installs and runs on Windows, macOS and Linux. What changes between them (folder paths, the shell, how Python starts, the admin password prompt, file permissions and line endings) is in one guide per system: [WINDOWS.md](WINDOWS.md), [MAC.md](MAC.md) and [LINUX.md](LINUX.md). Windows is not yet tested on a real Windows desktop; the automated tests run on a Windows machine on GitHub.
- **Commands:** this guide shows `python3` for macOS and Linux. On Windows, in PowerShell, use `py -3` in its place.

Antigravity runs plugin hooks from the plugin folder. On Windows the installer writes them to start Python with `py -3`, and on macOS and Linux with `python3`. They are written for the operating system you install on, so run the install again on another system.

## What installing does

### Global install (the default)

Star Code installs **globally** by default: once, into Google Antigravity's own folders in your home folder, so every project you open has it. It adds:

- the Star Code plugin in `~/.gemini/config/plugins/star-code/`: the skills, the `/star-code` command router, the always-on rules file and the hooks

Nothing else changes. Antigravity's own settings file, `~/.gemini/config/config.json`, is never read or changed.

The install keeps its receipt in `~/.star-code-install-antigravity.json` and its backups in `~/.star-code/backups/`. The hooks work out which project is open each time they run, so the privacy check before every push, Star Code's project state (the `.star-code/` folder in that project) and the test reminder all act on that project.

### Per-project install

You can install into **one project only** instead. Then that project's own copy is used there, and a global install steps out of its way. A per-project install adds the plugin (skills, the `/star-code` command router, the always-on rules file and the hooks) in `.agents/plugins/star-code/` in the project.

### Clean install

Every install is a clean one, a reinstall or an upgrade from any earlier version included. Before it adds anything, it lists what would overlap with Star Code, and after your yes it backs each item up and removes it:

- **Earlier Star Code:** any earlier Star Code install, and Star Code copies left in the folders listed below.
- **Overlapping plugins and skills:** Karpathy, Superpowers, Ponytail, Caveman, Code Simplifier, and the six Star Tools skills (`code-tester`, `clean-code`, `project-bounds`, `all-american-beta`, `clean-claude`, `claude-compression`).
- **Old hooks:** every hook that an earlier Star Code or one of those plugins added, in `~/.gemini/config/hooks.json`, `~/.gemini/settings.json` and the project's `.gemini/settings.json`, and hook scripts in `~/.gemini/hooks/` and `.gemini/hooks/`. Your own hooks stay.
- **Instruction files:** in `GEMINI.md` in the project, `~/.gemini/config/GEMINI.md` and `~/.gemini/GEMINI.md`, it takes out old Star Code sections and every section about those plugins. Your other rules stay.
- **Sections that clash:** sections in those instruction files that tell the agent how to handle pushes or sudo, such as a `## Pushing` or `## Sudo` section, because Star Code handles both itself.
- **Never touched:** `~/.gemini/config/config.json`.

It looks for overlaps in `~/.gemini/config/plugins` (plugins such as Superpowers, Ponytail, Caveman, Karpathy skills and Code Simplifier; others, such as Google Docs, Drive or language servers, stay), `~/.gemini/config/skills`, `~/.agents/skills`, `~/.gemini/antigravity/skills`, `~/.gemini/antigravity/workflows` and `~/.gemini/skills`, and the project's `.agent/skills`, `.agent/workflows`, `.agents/skills`, `.agents/workflows` and `.agents/plugins`. A global install also offers to remove a per-project Star Code in the folder you install from, because two plugins named star-code clash.

Every item is shown in the same yes or no list, and every one goes into the backup, so a restore puts it back exactly.

## Install

### Ask Antigravity to install it

1. In Google Antigravity, say: install Star Code from https://github.com/starlight-gaming/star-code. Antigravity follows the setup recipe at https://starlight-gaming.github.io/star-code/experimental/install.txt with the adapter `antigravity` and installs globally. To install into one project only, open that project and say so; the recipe then adds `--project`.
2. If anything would be removed, nothing changes yet. The setup helper answers `waiting for your yes` with the list (`needs_your_yes`), the question "Star Code will back up and remove these before it installs. Would you allow that?" and an approval code. Antigravity shows you the list and asks you with its `ask_question` control.
3. **Yes:** Antigravity runs the same command again with `--approve` and that code. Star Code backs up every item, removes it and installs 0.4.
4. **No:** nothing is changed.

When there is nothing to remove, it installs straight away with no question. Apart from sudo and pushes, this yes or no is the only question Star Code asks. (Experimental builds also ask one temporary question to start the [self-test](#self-test).)

The recipe follows DACI (say it "Dacky"): **Detect** which app and system it runs in, **Announce** it ("Installing for Antigravity on Linux", for example), **Clean** with the one yes or no above, then **Install**. The installer checks the app for itself and refuses, changing nothing, if it runs inside a different app than `antigravity`. Add `--for-another-app` only when you mean to install for another app on purpose.

After the first finished install for Antigravity you see **Welcome to Star Code**: a line on what DACI did, the main features in two columns (one column in a narrow window), the slash commands Antigravity has, then the summary. Later installs show only the summary. To see it again, run `python3 -B starcode.py welcome`. When a coding agent runs `install.py` itself, the result also carries `show_first`, which tells it to show the screen exactly as given before anything else. On each app's first install your private-terms list also opens in your own text editor, even when it already has terms from another app, so you can check it there; later installs open it only while it is empty. When your editor can't be opened from inside the app, the install says so and the list opens at your next session there.

### Install by hand

From the unzipped release you can do the same yourself. `preview` lists what would be installed and removed, and gives the approval code. On macOS or Linux, globally:

```sh
python3 -B install.py preview antigravity
python3 -B install.py install antigravity --approve CODE
```

On Windows, in PowerShell:

```powershell
py -3 -B install.py preview antigravity
py -3 -B install.py install antigravity --approve CODE
```

For one project only, add the project's folder after the adapter, for example `python3 -B install.py install antigravity "PROJECT"`. Put paths that contain spaces in quotes.

## Sudo

Sudo runs a command with administrator rights. When a command uses sudo and sudo needs your password, a password box opens on your desktop and the password goes straight to sudo; the assistant never sees it. When sudo needs no password, no box shows.

- **macOS:** the box is the system dialog (`osascript`) and needs a logged-in desktop session.
- **Linux:** the box is `kdialog`, `ksshaskpass`, `zenity` or a similar program, and needs a desktop.
- **Windows:** there is no password box. `sudo` (built into Windows 11), `gsudo` and `Start-Process -Verb RunAs` open the Windows UAC prompt, which Windows shows itself, and nothing is typed through the assistant. [WINDOWS.md](WINDOWS.md#admin-prompt-sudo) has the details.

On macOS and Linux in Antigravity: The hook adds the password box to the command through Antigravity's `overwrite` reply, and asks with `force_ask`, so Antigravity asks you every time, even where you chose Always Allow. The command runs once.

## Keep your own details out

Star Code's privacy check finds common secrets by itself, but it can't know your name, your email addresses or other details that are yours. You add those to your private-terms list. The install ends by printing these steps with the full paths. On Windows, use `py -3` in place of `python3`.

1. Open your private-terms list in your own text editor, add one term per line (your full name, each email address, usernames, a street address, a company name), then save and close:
   ```
   python3 -B ~/.gemini/config/plugins/star-code/starcode.py privacy terms edit
   ```
2. Check where the list is, whether it is locked and how many entries it has (it never shows the entries):
   ```
   python3 -B ~/.gemini/config/plugins/star-code/starcode.py privacy status
   ```
3. Watch the check catch and hide fake data, on this computer:
   ```
   python3 -B ~/.gemini/config/plugins/star-code/starcode.py privacy test
   ```

From then on, the privacy check before every push and release blocks a push when one of your terms is in the project, and `privacy remove-terms` replaces each one it finds with `[private]`. The list is locked with a key in your system's own vault (or kept as a plain-text file only you can read, where there is no vault), and it never leaves this computer. The assistant can't read or change it: if it tries, the hooks block it and open the list in your editor instead, so add terms there rather than in the chat. [PRIVACY.md](PRIVACY.md#your-private-terms-list) has the details and the honest limits.

## Self-test

The self-test checks every 0.4 feature for Antigravity and prints PASS or FAIL for each:

- the global and per-project install, and the clean install with backup and restore
- the hooks (asking only before sudo and pushes), the sudo password box (checked without running sudo) and autonomous mode
- the Windows, macOS and Linux layer, and Antigravity's own plugin files
- the privacy scanner and the privacy check before every push, the private-terms list, `privacy test`, `privacy status` and the no-networking check
- that the guides and maps are present

Run it from the unzipped release you installed from:

```
python3 -B selftest.py antigravity --owner NAME
```

It runs in throwaway folders with fake data and a private, empty home folder. It never pushes, never uses sudo, never asks you anything, never touches your own private-terms list, settings or files, and uses no network.

**Experimental builds only (temporary):** before the self-test starts, Star Code asks "Enter the repository owner's name to start the tests." In your own terminal it asks there, or takes `--owner NAME`. When the self-test runs inside your coding agent, the assistant never asks you in the chat: a small box opens on your desktop each time, and only your answer there counts, so the assistant can't answer for you or reuse an earlier answer. The box stays open on its own while you type; if the assistant's command finishes first, it runs the same command again and picks up your answer. Where no box can show (for example over SSH), the self-test refuses and says why; run it in your own terminal then. Type the owner's name shown in the repository address. The name is public: it is a start switch, not a password. Any other answer skips the tests and shows the command above, where `NAME` is that same name. This question and `--owner` are removed before 0.4 reaches `main`; from then on the command is `python3 -B selftest.py antigravity`.

## Check

1. Run `python3 -B install.py check antigravity`. It says `already installed` when 0.4 is in place. A preview says `ready to reinstall` instead, because every install is a clean one.
2. Turn on the Star Code plugin in **Customizations > Installed**, then open a new Antigravity conversation in any project and check that the plugin is listed and its hooks show on the **Hooks** page.

## Tests

From the unzipped release, run the shared tests and Antigravity's own tests only.

On macOS or Linux:

```sh
python3 -B tests/run.py antigravity
```

On Windows, in PowerShell:

```powershell
py -3 -B tests\run.py antigravity
```

## Restore, update or remove

**Restore a backup.** A global install keeps its backups in `~/.star-code/backups/`, a per-project install in the project's `.star-code/backups/`. To list them, and to put one back exactly as it was (this also takes 0.4 out):

```sh
python3 -B install.py backups antigravity
python3 -B install.py restore antigravity --backup NAME
```

**Update.** `/star-code update`, `upgrade` and `versions` work with either install; they find the global install through its receipt. To pick another official Star Code release by hand, run this in any project:

```sh
python3 -B ~/.gemini/config/plugins/star-code/starcode.py --project . versions --form
```

For a per-project install, use `python3 -B .agents/plugins/star-code/starcode.py --project . versions --form` instead.

**Remove.** Run `python3 -B install.py uninstall antigravity`.

For a per-project install, add `"PROJECT"` after the adapter in each of these commands. On Windows, use `py -3` in place of `python3`. More about Google Antigravity is in [adapters/ANTIGRAVITY.md](adapters/ANTIGRAVITY.md).
