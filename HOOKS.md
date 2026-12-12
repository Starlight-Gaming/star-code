# Star Code hooks

## What this is

A **hook** is a small command that your coding agent runs at fixed moments, such as when a session starts or before a file is written. Hooks let Star Code guide every request, not just the ones where the assistant remembers to read its rules. This page explains what Star Code's hooks do, what they ask, what they block, how to turn them on in each coding agent, and their limits.

Star Code ships one hook script, `shared/hooks.py`, and a hook file for each coding agent that supports hooks (Claude Code, Codex, Google Antigravity and OpenCode). The installer puts both in your coding agent's own folders in your home folder, so they run in every project (or in one project, if you name it). The script uses Python 3.9 or later and nothing else; each coding agent needs `python3` (`py -3` on Windows) on its path.

## Contents

- [What the hooks do](#what-the-hooks-do)
  - [What counts as a push](#what-counts-as-a-push)
  - [The privacy review before a commit or push](#the-privacy-review-before-a-commit-or-push)
  - [What Star Code still blocks without asking](#what-star-code-still-blocks-without-asking)
- [Always allow pushes](#always-allow-pushes)
- [Autonomous mode](#autonomous-mode)
- [Sudo password box](#sudo-password-box)
- [Hooks on Windows, macOS and Linux](#hooks-on-windows-macos-and-linux)
- [Your private-terms list](#your-private-terms-list)
  - [What the block covers, and what it never touches](#what-the-block-covers-and-what-it-never-touches)
  - [Open your list with /star-privacy](#open-your-list-with-star-privacy)
- [How you know protection is on](#how-you-know-protection-is-on)
- [How Codex, Antigravity and OpenCode differ](#how-codex-antigravity-and-opencode-differ)
- [Which skills switch on when](#which-skills-switch-on-when)
- [Turn the hooks on](#turn-the-hooks-on)
- [Settings](#settings)
- [Limits](#limits)

## What the hooks do

Star Code asks you about two kinds of step only: **sudo** (anything that runs with administrator rights) and **pushes** (anything that sends your work off this computer). Everything else that passes its checks is approved, so Star Code adds no other prompt of its own. (The installer asks one yes or no question about overlaps; that is the installer, not a hook.)

| Moment | What Star Code does |
| --- | --- |
| A session starts (or resumes, or is compacted) | Loads Code Privacy, Code Bounds and Plain English, in that order, plus the skill map below, and in Claude Code shows that protection is on. It also warns if the Star Code section has gone missing from `CLAUDE.md` or `AGENTS.md`. The first session in a project adds a short introduction for a new project, or a personal welcome from a small local look for one that already has work, with one offer to look deeper; it is not repeated in that project (see [PRIVACY.md](PRIVACY.md#the-first-session-welcome)). `/star-start` shows the introduction again. |
| You send a message | Reminds the assistant of the three foundations and names the task skill your message matches, such as Code Requests for a review. It also answers `/always-allow`, `/autonomous-mode` and `/star-privacy` itself in Claude Code and Codex (see [Always allow pushes](#always-allow-pushes), [Autonomous mode](#autonomous-mode) and [Open your list with /star-privacy](#open-your-list-with-star-privacy)). The privacy review never runs on what you type. |
| Before a file is written | Approves the write. Code Privacy blocks a change that would put a confirmed secret or private value into a tracked file. Git-ignored files, `.star-code/` and files outside the project are not scanned, so a local `.env` still works. |
| Before a file is read | Leaves ordinary reads to your coding agent's own settings. Blocks a read of your private-terms list or the review files in `~/.star-code` (see [Your private-terms list](#your-private-terms-list)). |
| Before a shell command | Asks before `sudo` and its relatives (`doas`, `su`, `pkexec`, `run0`, `gsudo`, `runas`). Runs Code Privacy's privacy review (the `privacy review` command) before every commit and every push. It first removes or replaces the private details it can, so the work goes on, and asks you before every push, naming what the push would still publish. Only a secret, something you chose to keep out, or a push check that cannot run stops the step. Approves everything else, including deletes, `git reset --hard`, `git clean`, history rewrites, commits that pass the review and tags, except a delete that would wipe the whole filesystem, your home folder, the project folder or its `.git`. |
| The assistant starts another agent, or sends one a new task | Adds one line to that agent's prompt naming the Star Code skills its task needs, with their files, so a helper agent follows them too (in Antigravity and OpenCode the line also names the three foundations). In Claude Code and Codex the new agent also gets the three foundations and the skill list when it starts (`SubagentStart`). Never asks and never blocks. |
| The first time in a session the assistant starts a file, writes a very long one, runs tests, commits or deletes, or reviews a diff | Names the matching skill once (Clean Code, Code Structure, Code Design, Code Compression, Code Tester, Code Hygiene or Code Requests), in Claude Code and Codex. It records each skill the assistant really reads. |
| Claude Code is about to show its own permission prompt | In [autonomous mode](#autonomous-mode) only, answers it: approves it, or refuses a step Star Code blocks. Otherwise Star Code stays out of it and you see the prompt as usual. |
| The assistant tries to finish | Checks what really happened, not what the assistant says. If files changed after the last test run, Code Tester asks once for tests (and for `API_MAP.md` and `CODE_MAP.md` to be updated if the change affects them). If the work called for skills the assistant never read, it names them once. If the assistant stops again without doing it, the turn ends and you see one line saying what was left undone, so it never loops. A turn you cancelled is left alone. |

### What counts as a push

`git push` (any form, including a forced push), `gh pr create`, `gh pr merge`, `gh release create`, `gh release upload`, `gh release edit`, `gh repo create`, `gh gist create`, `npm publish`, `pnpm publish`, `yarn publish`, `yarn npm publish`, `bun publish`, `uv publish`, `poetry publish`, `twine upload`, `cargo publish`, `gem push`, `docker push`, `podman push`, `dotnet nuget push`, `nuget push`, `vsce publish` and `ovsx publish`. Star Code finds them inside chains (`&&`, `;`, `|`), on any line of a multi-line command (a `#` comment line hides nothing after it), behind `sudo` and its options (`sudo -u deploy git push`), `env` or `xargs`, and inside `bash -c '...'`. A command that only mentions one, such as `git commit -m "fix git push"`, `grep -rn sudo` or a line of text inside a here-document (`cat > notes.md <<'EOF'`), is not one.

`gh repo create` without `--push` only makes an empty repository (or one from a template) on GitHub: nothing from this computer goes with it, so it still asks like any push but runs no privacy review. With `--push` it sends this folder's commits and is reviewed like `git push`. This is the same in all four apps.

### The privacy review before a commit or push

Before a `git commit` (found the same way as a push, inside chains, behind `sudo` and inside `bash -c`), and before every push above, the hook runs `starcode.py --project . privacy review` in its own process. It never runs on what you type in the chat.

- **A commit** checks the staged changes and the Git name and email the commit will be signed with. **A push or publish** checks the project's files, your Git identity and its history.
- **It cleans first.** Your words: "the obvious answer is not to block it. It's to remove it." So before checking, it fixes what it can exactly, and the message starts with what it did ("Star Code cleaned this commit: ..."):
  - **Git name and email** missing or personal: set for that repository to an anonymous one (`anonymous` and `noreply@local`). To use your own handle, set `git config starcode.anonName` to it and `git config starcode.anonEmail` to a no-reply address, such as the one GitHub gives you, once. A name set for one command (`GIT_AUTHOR_NAME` and the like) is left alone.
  - **Staged files** before a commit: personal email addresses become `noreply@local`, your home folder becomes `~`, and your private terms become `[private]`; the file is staged again. A file with other unstaged changes is left for the review, so your own edits are never mixed in.
  - **Key and credentials files** staged for a commit are taken out of it, kept on disk and added to `.git/info/exclude`.
  - **Commits not pushed yet** that carry a personal name or email: written again before the push with the anonymous one, keeping their dates, messages and files. The old ones are kept under `refs/star-code/backup/`, so nothing is lost. It never rewrites a commit already on a remote or in a tag, a merge, or a mirror push.
- **A commit** then goes ahead with anything left that is not a secret, since a commit stays on your computer, and it is asked about at the push.
- It looks for your private-terms list and the scanner's own detectors (email addresses, phone numbers, secrets, keys and the like). It skips dependency and vendor folders (`node_modules`, `vendor`, `venv` and similar), lock files, Git submodules and anything Git ignores.
- **Nothing found:** the step goes ahead and you see "Privacy check: nothing found."
- **Something found at a push, in Claude Code and Google Antigravity:** the push question itself says how many items of each kind the push would publish ("this push would publish 1 item(s) (1 email address) in 1 place(s). Approve it only if they are meant to be public."), and you decide there. Nothing stops the project.
- **Something found at a push, in Codex and OpenCode** (they can't ask): one review list opens in your own text editor, outside the chat, and the push is blocked for now. For each item you choose `keep` (keep it out, the default), `allow` (for this session only) or `never` (keep it out and add it to your private-terms list). Save and close the list, then try again. Secrets such as private keys and tokens are always kept out and are never offered as `allow`.
- **What the assistant is told:** how many items there are of each kind ("1 email address, 2 home folder paths", "1 private key"), which files they are in, and what you decided. Never the values.
- **One review at a time:** while a list is open, another commit or push opens nothing new, and each choice is remembered for the session.
- **No desktop:** no list is written, and the assistant is told the terminal command to give you, which asks you about each item in the terminal.

When a push passes the review, Star Code still asks you before it goes, unless you turned on [Always allow pushes](#always-allow-pushes) or [Autonomous mode](#autonomous-mode). A commit that passes goes ahead without a question. [PRIVACY.md](PRIVACY.md#the-privacy-review-at-commit-and-push) has the full detail.

### What Star Code still blocks without asking

These are blocks, not questions, so they never add a prompt:

- A push whose privacy check fails or cannot run.
- A commit or push while its privacy review has items waiting for your choice, items you chose to keep out, or a secret (a private key, a password or token, or a key or credentials file).
- A commit while Git has no name or email set here, with the one-line fix.
- A write that would put a confirmed secret or private value into a tracked file.
- Any read, write or shell command that targets your private-terms list, its key, its editor copy, the review files, its export or its wipe.
- A delete of the whole filesystem (`rm -rf /`, `--no-preserve-root`), your home folder (`~`, `$HOME`), the project folder (`rm -rf .`, `rm -rf *` at the project root, `"$PWD"`, its full path), any folder that holds your home folder or the project (`rm -rf ..`), or the project's `.git`.
- A tool call that would change whether Star Code asks before pushes, or turn autonomous mode on or off (see below).
- A push while the hook script itself has crashed, because its privacy check did not run.

Because Claude Code shows a hook's approval as an approval, Claude Code's own deny and ask rules in your settings (including ones your organization manages) still apply, and so do the prompts it always shows, such as for its protected `.git` and `.claude` folders. Plan mode still decides file edits. Star Code's hooks cover file writes and shell commands only; other tools, such as web fetches or MCP tools, follow your Claude Code settings.

## Always allow pushes

For automated or long unattended work, you can tell Star Code to stop asking before pushes:

- **Turn it on:** type `/always-allow` in Claude Code. Star Code's message hook answers it itself, so the assistant never sees or acts on it. It stays on in this project, in this and later sessions, until you turn it off. `/aways-allow` and `/star-code:always-allow` work too.
- **Turn it off:** type `/always-allow off`.
- **Check it:** type `/always-allow status`.
- **For CI and headless runs:** set `STAR_CODE_ALLOW_PUSH=1` (or `true`, `yes`, `on`) in the environment that starts the coding agent. It works for every project that run touches.

With it on, a push that passes the privacy check goes through without asking. A push that fails the privacy check is still blocked, and `sudo` still asks. When a session starts, the protection line says that pushes go through without asking.

Only you can turn it on. The assistant cannot: the slash command is set so Claude cannot run it, a tool call never reaches the message hook, and Star Code blocks any tool call that would write its state file (`.star-code/hooks-state.json`), run `claude ... /always-allow`, or set `STAR_CODE_ALLOW_PUSH` in a shell, a profile, a settings file or a workflow file.

## Autonomous mode

For a run that has to go from start to finish with nobody watching, autonomous mode stops every prompt Star Code can reach except one: **pushes still ask**. Local commits go through.

- **Turn it on in Claude Code or Codex:** type `/autonomous-mode` (`/autonomous` and `/star-code:autonomous-mode` work too). Like `/always-allow`, Star Code's message hook answers it itself. It stays on in this project, in this and later sessions, until you turn it off.
- **Turn it on in Google Antigravity or OpenCode:** these apps have no message hook, so type the command in your own terminal window, in the project folder: `python3 -B STARCODE autonomous on`, where `STARCODE` is the `starcode.py` your install guide names (Antigravity: `~/.gemini/config/plugins/star-code/starcode.py`). It works only in a real terminal and refuses inside the app's own tool calls.
- **Turn it off:** `/autonomous-mode off`, or `starcode.py autonomous off`. If you had also typed `/always-allow`, pushes keep going through without asking.
- **Check it:** `/autonomous-mode status`, or `starcode.py autonomous status`.
- **For headless runs:** set `STAR_CODE_AUTONOMOUS=1` (or `true`, `yes`, `on`) in the environment that starts the coding agent.

With it on:

- `sudo` and its relatives go through without asking.
- When `sudo` needs your password, a password box opens on your desktop (see [Sudo password box](#sudo-password-box)).
- Commits that pass the privacy review go through without asking.
- Pushes still ask, even when they pass the privacy check. Type `/always-allow` as well if you want those to go through too.
- **Claude Code:** its own permission prompts are approved for you through its `PermissionRequest` hook: web fetches, MCP tools, reads outside the project, and edits inside `.git` or `.claude`. A push is left to Claude Code's prompt. Questions Claude puts to you (`AskUserQuestion`) and the plan approval at the end of plan mode are left to you.
- **Codex:** Star Code's `PermissionRequest` hook approves Codex's own approval prompts for commands, patches, MCP tools and network access, after Star Code's own checks. A push is left to Codex's prompt. An older Codex without that event still shows its own prompts; everything else works.
- **Google Antigravity:** Star Code gives no answer for sudo or commits, and asks before a push. Antigravity's own review setting (Request Review, Auto or Turbo) still decides its own prompts, so choose Auto or Turbo for a run with nobody watching.
- **OpenCode:** a plugin can only block or change a step, never ask, so Star Code can't ask before a push there. OpenCode's own permission settings decide, and by default they ask nothing. Autonomous mode changes nothing else there.

These stay on, because they are blocks and never prompts: a push whose privacy check fails or cannot run, a secret going into a tracked file, a delete of the filesystem, your home folder, the project or its `.git`, and any tool call that would change these settings. If Star Code's own check crashes, `sudo` still goes through when the setting can still be read, and pushes stay blocked.

Two things autonomous mode cannot change. Each app's own deny and ask rules in your settings still apply, as do the few prompts an app never lets a hook answer, such as reads from network paths and MCP tools marked as needing you in Claude Code. And if the hook script cannot start at all (no `python3`, a deleted script), Claude Code still blocks every tool call, so a broken install stops the run instead of running unchecked.

Only you can turn it on. The commands are set so the assistant cannot run them, a tool call never reaches the message hook, and Star Code blocks any tool call that would write its state file, run `claude ... /autonomous-mode`, run `starcode.py autonomous on` or `off`, or set `STAR_CODE_AUTONOMOUS` in a shell, a profile, a settings file or a workflow file.

## Sudo password box

Coding agents run commands where nobody can type into a terminal, so a `sudo` that needs your password would otherwise stall or fail. On every platform, in every mode, Star Code makes each command that runs `sudo` use a password box:

- **A password box opens on your desktop** when `sudo` needs your password. On macOS that is the system's own dialog (`osascript`), shown in your logged-in desktop session. On Linux it is `kdialog` (or `ksshaskpass`) on KDE, and elsewhere `zenity`, `qarma`, `yad` or an `ssh-askpass` program. It names Star Code and says your coding assistant is running a command with sudo.
- **No password needed, no box:** if `sudo` already has your credentials cached, or your sudoers rule needs no password, the command runs and you see nothing. A command that doesn't use `sudo` is never changed.
- **No desktop, no waiting:** on macOS with no logged-in desktop session (for example over SSH), or on Linux with no `DISPLAY` or `WAYLAND_DISPLAY` or no password program, `sudo` runs with `-n`. It fails at once with a Star Code message instead of waiting for a terminal, unless no password is needed.
- **Your password stays between the box and sudo.** The box writes it straight to `sudo`. Star Code, its state file, its logs and the assistant never see it.

How it works: Star Code writes two small owner-only scripts into `.star-code/sudo/` (kept out of Git like the rest of `.star-code/`), puts its `sudo` wrapper first on that command's `PATH` and sets `SUDO_ASKPASS` to the box helper. The wrapper runs your real `sudo` with `-A`, which also covers `sudo` inside `bash -c`. `sudo -S`, which reads the password from standard input, is left as it is. The rule lives in one place, `sudo_password_box` in `shared/hooks.py`, and each coding agent gets it the way its hooks allow:

- **Claude Code** and **OpenCode** let a hook change a command before it runs, so Star Code adds the prefix and the command runs once. On Claude Code it still asks before `sudo` outside autonomous mode.
- **Antigravity** gets the change through its `overwrite` reply, so the command runs once, and the question is a `force_ask`, which Antigravity shows every time, even where you chose Always Allow.
- **Codex** hooks can't change a command, so Star Code stops the first try and names the exact prefix to add. The assistant runs the command again with it, and the box shows then.

Limits: `doas` and `su` have no password-box option and still need a terminal. `pkexec` and `run0` use your desktop's own polkit dialog. A command that calls sudo by full path, such as `/usr/bin/sudo`, skips the wrapper. A Codex sandbox that blocks `sudo` blocks the box too.

On Windows there is no password box. `sudo` (built into Windows 11), `gsudo`, `runas` and `Start-Process -Verb RunAs` open the Windows UAC prompt, which Windows shows itself, and nothing is typed through the assistant. Star Code treats them like `sudo`: it asks before them outside autonomous mode and lets them through in it. See [WINDOWS.md](WINDOWS.md).

## Hooks on Windows, macOS and Linux

Each hook is written for the system you install on, from one place, `shared/system.py`:

- **Claude Code:** `python3 -B ...` in `sh` on macOS and Linux. On Windows, a PowerShell command with `"shell": "powershell"` that starts `py -3`, so Git Bash isn't needed.
- **Codex:** each hook carries `command` for macOS and Linux and `commandWindows`, which Codex runs through `cmd.exe` on Windows, so one file works everywhere.
- **Antigravity:** `python3` on macOS and Linux, `py -3` on Windows, run from the plugin folder.
- **OpenCode:** the plugin starts `py -3` on Windows and `python3` elsewhere when it runs.

Windows is not yet tested on a real Windows desktop. [WINDOWS.md](WINDOWS.md), [MAC.md](MAC.md) and [LINUX.md](LINUX.md) have the rest.

## Your private-terms list

Your own list of private terms (your name, email addresses, usernames and the like) lives in `~/.star-code`, in your home folder, outside every project. It is locked with a key in your system's own vault where there is one. Only you fill it in. The privacy review before every commit and push, and the privacy check before every release, look for each term. Everything runs on this computer, and nothing is uploaded.

The assistant can never read, change, export or wipe the list. On Claude Code, Codex, Google Antigravity and OpenCode, the hooks block a real step that targets it. This is a block, not a question. Instead, the hook opens the list in your own text editor (once per session) and tells the assistant: "Add it yourself in the editor that just opened. Avoid typing personal details into the chat." Nothing from the list is passed back to the assistant. With no desktop (an SSH session or CI), no editor opens and the assistant is told the command to give you.

### What the block covers, and what it never touches

The block fires only on a file write, edit or read, or a shell command, that targets one of these:

- the `.star-code` folder in your home folder itself, or everything in it at once (such as `~/.star-code/*`)
- the list's files there: `private-terms.enc`, `private-terms.txt`, its editor copy `private-terms-edit.txt` and `private-terms-edit.pid`
- the review files there, whose names start with `privacy-review`
- the list's vault entry (`star-code-private-terms`) through a vault tool such as `security`, `secret-tool` or `cmdkey`
- code that calls the module's functions that read or change the list, or the scanner's own loading of the terms
- the `privacy terms export` and `privacy terms wipe` commands

It never fires on chat text or prompts, on words such as "privacy" or "private" in commands and other files (`grep -rn privacy docs`, `cat PRIVACY.md`), on a file with a similar name elsewhere (a project's `private-terms.txt` or `.star-code/privacy.json`), or on other folders in `~/.star-code`, such as `backups`. Star Code's own public names (`starlight-gaming`, "starlight gaming", `star-code`, "star code" and `starcode`) are never flagged by the scanner, even if one is on your own list.

### Open your list with /star-privacy

You can view or change your list any time:

- `/star-privacy` (or `/star-privacy list`, `open` or `edit`) opens it in your own text editor, outside the chat, through the same unlock and re-lock as `privacy terms edit`. Your vault may ask for your computer password.
- `/star-privacy status` shows where the list is, whether it is locked and how many entries it has, never the entries.
- `/star-privacy test` runs the fake-data test (`privacy test`).

In **Claude Code** and **Codex**, the message hook answers the command itself, so the assistant never sees it. In **Google Antigravity** and **OpenCode**, the assistant runs the matching `starcode.py` command and passes on only the one line it prints. In Claude Code and Codex, `/star-code:privacy` works too.

To open the list yourself, run `privacy terms edit` with the `starcode.py` your install put in place (the install prints the exact command):

```
python3 -B ~/.claude/starcode.py privacy terms edit
```

These blocks match the usual ways in. They are not a sandbox: a program that runs as you, including code an assistant writes and runs, could still unlock the list. [PRIVACY.md](PRIVACY.md#honest-limits) explains.

## How you know protection is on

Loading the instructions and checking a tool call are two different things, so Star Code tells you about the check, not just the instructions.

- **Healthy session (Claude Code):** each time a session starts, resumes, is cleared or is compacted, Claude Code shows the line *"Star Code protection is on for this session: it asks only before sudo and pushes, and checks privacy before every push."* The line comes from the hook script running in that session. An old record in `.star-code/` is never used as proof. If a foundation could not be read or the Star Code section is missing from `CLAUDE.md`, the same line says so.
- **The script crashes:** you see a warning that names the error and says *"Protection is not verified until this is fixed."* The step is left to your coding agent's own approval, so a Star Code bug never adds a prompt. `sudo` still asks, and pushes are blocked because their privacy check did not run.
- **The secret check cannot run:** the write goes ahead with a warning. The privacy check before every push still blocks pushes.
- **The hook never starts** (no `python3`, the script deleted, a timeout): Claude Code blocks shell commands, because Star Code sets `"onFailure": "block"` on the shell check (where pushes and sudo are found), and shows the session-start hook's error. Edits, reads, agents and skills go on, so a broken hook never stops your work. This needs Claude Code 2.1.295 or later; older versions ignore the setting and only show a "hook failed" notice. The message and stop hooks turn a missing script into an ordinary hook error, so a broken install never stops you typing.
- **The hooks are off** (`disableAllHooks`, an untrusted folder, the plugin turned off): nothing runs, so nothing can warn you. The sign is that the protection line is missing when a session starts. If you do not see it, treat the session as unprotected.

## How Codex, Antigravity and OpenCode differ

- **Codex** cannot pause to ask from its tool hook, so Star Code gives no answer for `sudo` (once it carries the password-box prefix) or a push that passes the privacy check, and Codex's own approval settings decide. It still blocks the steps listed above. In autonomous mode its `PermissionRequest` hook approves Codex's own prompts except pushes (see [Autonomous mode](#autonomous-mode)). Its message hook answers `/star-privacy` itself, as in Claude Code. Codex has six hooks (`SessionStart`, `SubagentStart`, `UserPromptSubmit`, `PreToolUse`, `PermissionRequest`, `Stop`); an older Codex without `PermissionRequest` or `SubagentStart` still works.
- **Antigravity** asks before `sudo` and pushes like Claude Code and stays silent otherwise. It asks with `force_ask`, because Antigravity skips a plain `ask` for anything you marked Always Allow. In autonomous mode, or for pushes after `/always-allow`, it stays silent for those too.
- **OpenCode** plugins can only block or change a command, so Star Code blocks what it blocks everywhere, adds the password-box prefix to `sudo`, and approves the rest. `sudo` and pushes are left to OpenCode's own permission settings. In Antigravity and OpenCode, Star Code's hooks don't answer `/star-privacy`, so the assistant runs it as a command and passes on only its one line.

## Which skills switch on when

**Always on.** Code Privacy, Code Bounds and Plain English apply to every request, in that order. The session-start hook loads them, and every message gets a reminder.

**At set moments.**

- Every file write: Code Bounds (where it goes) and Code Privacy (what it contains).
- Every commit, push or publish: Code Privacy's privacy review.
- Every command that would wipe the filesystem, your home folder, the project or its Git history: blocked by Code Hygiene.
- The end of a turn that changed files: Code Tester, and any skill the work called for that was never read.
- An agent the assistant starts: the skills its task needs, added to its prompt.
- The first new file, long file, test run, commit or delete, or diff review of a session: Clean Code, Code Structure and Code Design, Code Compression, Code Tester, Code Hygiene, or Code Requests, named once.

No coding app lets a hook load a skill by itself, so Star Code names the skill and its file at that moment, records whether the assistant read it, and checks that record at the end of the turn. It never blocks a step for a skill.

**By kind of task.** These switch on when your message is about that kind of work:

- **Cross-Code:** starting a new project.
- **Code Design:** planning features, contracts and architecture.
- **Code Structure:** organizing files, folders and modules.
- **Clean Code:** refactoring and making code easier to read.
- **Code Tester:** tests, bugs, failures and fixes.
- **Code Requests:** reviews, pull requests and diffs.
- **Code Hygiene:** dependencies, upgrades, versions and cleanup.
- **Code Compression:** making code or text shorter.
- **Plain English (explain):** explaining what code does.

The message hook matches on plain words, so it can miss or over-match. The assistant still decides with the skill text in front of it.

## Turn the hooks on

Install Star Code for your coding agent first, as its install guide shows ([Claude Code](CLAUDE-INSTALL.md), [Codex](CHATGPT-INSTALL.md), [Google Antigravity](ANTIGRAVITY-INSTALL.md), [OpenCode](OPENCODE-INSTALL.md)). Star Code installs globally by default, into your coding agent's own folders in your home folder, so its hooks run in every project; each hook works out which project is open and keeps that project's state in its own `.star-code/`. Name a project folder to install into that project only; there the project's hooks run and the global ones step aside. For one project the installer adds a marked Star Code section between `<!-- star-code:start -->` and `<!-- star-code:end -->` to your existing `CLAUDE.md` or `AGENTS.md`, and adds its hook entries to an existing `.claude/settings.json`, without touching anything else in those files. `install.py uninstall` takes the section and the hook entries back out. Pass `--no-merge-instructions` if you would rather the installer stop when those files already exist.

### Claude Code (terminal, desktop Code tab and IDE)

1. Run `python3 -B install.py install claude`. This writes the hooks into `~/.claude/settings.json` (pointing at `~/.claude/shared/hooks.py`) and the Star Code section into `~/.claude/CLAUDE.md`. For one project only, run `python3 -B install.py install claude "PROJECT"`, which uses `PROJECT/.claude/settings.json` and `PROJECT/CLAUDE.md`.
2. Open a project in Claude Code and accept the prompt to trust the folder if it asks.
3. Type `/hooks` to see the Star Code hooks listed (SessionStart, SubagentStart, UserPromptSubmit, PreToolUse, PermissionRequest and Stop), and look for the protection line when a session starts.

If you use the uploaded plugin (`star-code-import/star-code.zip`) instead, the plugin carries its own `hooks/hooks.json`. Turn the plugin on and check `/hooks` the same way.

If the hooks do not appear, look for `"disableAllHooks": true` in any Claude settings file, including ones your organization manages. That setting turns every hook off.

### Claude desktop app (Chat and Cowork)

Cowork loads the hooks in the uploaded plugin. Chat does not run plugin hooks, so there Star Code works only through its written instructions: add `PROJECT-INSTRUCTIONS.txt` from the plugin to your project instructions.

### Codex (ChatGPT desktop app, CLI and IDE)

1. Run `python3 -B install.py install chatgpt`. This adds the plugin in `~/.codex/plugins/star-code/` with its `hooks/hooks.json`, an entry in your personal plugin list `~/.agents/plugins/marketplace.json`, and the Star Code section in `~/.codex/AGENTS.md`. For one project only, add `"PROJECT"`: the plugin goes in `plugins/star-code/` and the section in `AGENTS.md`.
2. Install the Star Code plugin from your personal plugin list (or the project's, for a per-project install).
3. Approve the hooks. In the desktop app, choose **Review hooks** when it appears, or open **Settings > Hooks**. Codex asks again after each Star Code update, because the hook file changed.

The plugin's manifest points Codex to its own hook file, so Star Code's hooks load from the plugin only. The install takes out any hook entries an earlier Star Code added to your own `~/.codex/hooks.json` (backed up first), because a hook in both places would run twice. Trust the hooks through Codex's own review; never start Codex with a flag that skips hook trust. On Codex, the self-test also asks the real Codex app which Star Code hooks it found and how many still wait for your trust; it shows NOT CHECKED when there is no `codex` command.

Codex cannot pause to ask you, so `sudo` and pushes that pass the privacy check are left to Codex's own approval settings. Codex hooks do not cover hosted tools such as web search. ChatGPT's regular chat and Codex cloud tasks do not run project hooks.

### Google Antigravity (app, CLI and IDE)

1. Run `python3 -B install.py install antigravity`. This adds the plugin, with its `hooks.json` and always-on rules, in `~/.gemini/config/plugins/star-code/`. Star Code never reads or changes `~/.gemini/config/config.json`. For one project only, add `"PROJECT"`: the plugin goes in `.agents/plugins/star-code/`.
2. Turn on the Star Code plugin in **Customizations > Installed**. Its hooks appear on the **Hooks** page.

Antigravity runs plugin hooks from the plugin folder, so the commands stay relative (`python3 -B shared/hooks.py ...`) in a global install too. It runs session-start, before-tool and stop hooks. Session-start and stop are flat handler lists, and every before-tool reply names a decision (`allow`, `force_ask` or `deny`), as Antigravity requires. The plugin's `rules/AGENTS.md` already loads the foundations on every request, so there is no message hook.

### OpenCode

1. Run `python3 -B install.py install opencode`. This adds `~/.config/opencode/plugins/star-code.ts` and the Star Code section in `~/.config/opencode/AGENTS.md`. For one project only, add `"PROJECT"`: the plugin goes in `.opencode/plugins/` and the section in `AGENTS.md`.
2. Restart OpenCode. It loads plugins from those folders by itself.

This plugin follows the OpenCode v2 plugin documentation, but it has not yet been checked in a live OpenCode session. Each hook call is guarded, so an OpenCode version without those hooks simply falls back to the `AGENTS.md` rules. OpenCode has no hook for the end of a turn, so the Code Tester reminder does not run there.

### Manual import and chat-only apps

These have no hooks. Star Code works through the instructions you paste in.

## Settings

The hooks keep a small record in the open project's `.star-code/hooks-state.json`: when files in the project changed (a blocked write or a write outside the project is not recorded, so it never triggers the test reminder), when tests ran, and whether you turned on `/always-allow` for pushes or `/autonomous-mode`. Like the rest of `.star-code/`, it stays private and out of Git: the hooks put a `.gitignore` inside `.star-code/` that ignores everything in it, so `git add -A` never picks it up. Writes outside the project need no setting; they are approved like any other write.

## Limits

- Hooks run only in coding agents and modes that support them, and only after you approve or trust them where the coding agent asks.
- The secret check uses the same patterns as `starcode.py privacy scan`. It cannot spot a private name or handle unless you put it on your private-terms list (`privacy terms edit`) or in `.star-code/privacy.json`.
- The test check watches for common test commands. A test run it does not recognize still counts as untested, and the assistant will say so.
- Hooks are guardrails, not a sandbox. Your coding agent's own permission settings still decide what the assistant may do.
