## ⚠️ Critical bug fixed in 0.4: Star Code now installs globally

> [!IMPORTANT]
> **Every Star Code release before 0.4 could only be installed into one project at a time.** There was no way to install it once for every project in Claude Code, Codex, Google Antigravity or OpenCode, and no test checked for it. We found the bug when a coding agent, asked to install Star Code globally, had to refuse. That was our mistake.
>
> **What we fixed:** Star Code 0.4 installs globally by default, into each coding agent's own folders in your home folder, on Windows, macOS and Linux. Its hooks find whichever project you have open. The one yes or no question at install, backups, restore and uninstall work the same way, and your own settings and files are kept. Naming a project folder still installs into that project only. New tests check the global install on every coding agent and every operating system.
>
> **What happened next:** As soon as we found the bug, we paused all other integration work and fixed it first. We then moved straight into safety work, so 0.4 is a safety release that followed from that bug, not just one fix.
>
> **0.4 also brings the Privacy Update.** The Stable branch is on 0.2.1, so 0.4 is the first Stable release with Code Privacy: a local, offline privacy scanner that redacts what it finds, a privacy check before every push that blocks the push when it finds a problem, a block on secrets going into files Git tracks, and your own private-terms list (your name, email addresses and the like) that only you can fill in and that never leaves your computer. See [PRIVACY.md](PRIVACY.md).
>
> **The full account** of what went wrong, how we found it and exactly what changed is at the top of the [0.4 change history](CHANGELOG.md).

# Star Code (`v0.4` · The Efficiency Update)

> **Experimental channel (`Experimental` branch):** `0.4` is in active development. It has **not** entered formal `Testing` and has **not** had an independent privacy or security audit. For recommended releases use **`main` (Stable)**. For release candidates under review use **`Testing`**.

## What this is

Star Code is a set of eleven written skills, plus a small hook script, that you add to a coding agent such as Claude Code, Codex, Google Antigravity or OpenCode. It helps you decide what to build, keeps personal details and secrets out of what you publish, explains code in plain English, and checks whether the result works. You can ask it one question, ask for a review, or use the whole workflow. Everything runs on your own computer with Python 3.9 or later and nothing else.

**See your private-terms list any time:** type `/star-privacy` in your coding agent, or run `starcode.py privacy terms edit`. The list opens in your own text editor, outside the chat. It lives in `.star-code` in your home folder (`~/.star-code`, inside your user folder under `/Users` on macOS or `/home` on Linux, and `%USERPROFILE%\.star-code` on Windows), locked with your computer's own vault. See [Keep your own details out](#keep-your-own-details-out).

## Contents

- [Get started](#get-started)
- [Describe your idea](#describe-your-idea)
- [What you can ask for](#what-you-can-ask-for)
- [How Star Code protects your work](#how-star-code-protects-your-work)
- [Keep your own details out](#keep-your-own-details-out)
- [Self-test](#self-test)
- [Command-line tools](#command-line-tools)
- [Remove, verify and license](#remove-verify-and-license)
- [Words used in these docs](#words-used-in-these-docs)
- [All documents](#all-documents)

## Get started

Each coding agent has its own install guide, with its own steps, checks and tests:

- [Claude Code and Claude desktop](CLAUDE-INSTALL.md)
- [ChatGPT desktop and Codex](CHATGPT-INSTALL.md)
- [Google Antigravity](ANTIGRAVITY-INSTALL.md)
- [OpenCode](OPENCODE-INSTALL.md)

Star Code makes a **global install** by default: once per coding agent, into that agent's own folders in your home folder, so every project you open has it. You can instead make a **per-project install** into one project folder only.

Every install follows the same four steps, called **DACI** (say it "Dacky"): **Detect**, **Announce**, **Clean**, **Install**. Your coding agent only works out which app and system it is running in and picks the matching installer. The installer checks that choice, says what it is installing for (for example "Installing for Codex on Linux"), and refuses to install for a different app than the one it runs inside unless you asked for that on purpose (`--for-another-app`). Nothing is changed when it refuses.

Every install is a clean one, including a reinstall or an upgrade. Before it changes anything, it lists what it would back up and remove for that app: any earlier Star Code, of any version, global or in a project; overlapping plugins and skills (Karpathy, Superpowers, Ponytail, Caveman, Code Simplifier and the Star Tools skills); old hooks those added; their sections in your instruction files; and permission rules that would make the coding agent ask where Star Code should not. It asks you once whether you allow that. This is the only question the install asks. A no changes nothing. Your own hooks, rules and settings stay, and `install.py restore` puts a backup back.

After the first finished install for an app you see **Welcome to Star Code**: a short line on what DACI just did, the main features in two columns, the slash commands that app has, and the usual summary. Later reinstalls and updates show only the summary. `starcode.py welcome` shows the screen again. When a coding agent runs `install.py` itself, the result also carries `show_first`, which tells it to show the screen exactly as given before anything else. On each app's first install your private-terms list also opens in your own text editor, even when it already has terms from another app, so you can check it there; later installs open it only while it is empty. When your editor can't be opened from inside the app, the install says so and the list opens at your next session there.

Star Code runs on Windows, macOS and Linux. [WINDOWS.md](WINDOWS.md), [MAC.md](MAC.md) and [LINUX.md](LINUX.md) explain what differs on each: paths, the shell, how Python starts, the admin password prompt, file permissions and line endings. Windows is not yet tested on a real Windows desktop; the automated tests do run on Windows, macOS and Linux machines on GitHub.

### Manual setup, for any other app

If your app is not one of the four above, use the manual setup. From the unzipped release, run these commands, replacing `PROJECT` with your project folder. Put paths that contain spaces in quotes. `preview` lists the files before anything is written.

```sh
python3 -B install.py preview manual "PROJECT"
python3 -B install.py install manual "PROJECT"
python3 -B install.py upgrade manual "PROJECT"
```

Then open the generated `star-code/START.md` in your project and add its foundation block to your app's project instructions. An app that only has a chat window can take the instructions, and the skill files you need, at the start of a conversation.

When a project already has a `CLAUDE.md` or `AGENTS.md`, the installer adds Star Code between `<!-- star-code:start -->` and `<!-- star-code:end -->` markers and leaves your existing rules untouched. It adds its hook entries to an existing `.claude/settings.json` the same way. Uninstall removes only those parts. Two options change this:

- `--no-merge-instructions` stops the install instead when such a file exists.
- `--foundations-only` keeps only the three foundations (Code Privacy first, then Code Bounds and Plain English) in the always-on rule, for established projects that don't need first-project onboarding. `cross-code` and `start` stay available when you ask for them.

The [integration guide](adapters/README.md) lists every setup and what has and hasn't been checked on each.

## Describe your idea

The first time you open a project, Star Code notices whether it is new or already has work in it. A new project gets a short introduction. A project that already has work gets a personal welcome written from a quick look at its top level (its build files and folder layout, with your private terms hidden), and one offer to take a deeper look, which starts only if you say yes. Neither is repeated in that project; `/star-start` shows the introduction again.

After setup, open a new chat in your project and describe what you want to make, for example: "I've never coded. I want to make a bird journal in Python." Star Code uses the details you gave and asks only for the choices it still needs, at most three (such as where the journal should run). You can pick an answer, type your own or skip. If you let Star Code remember your choices, the next chat picks up from there. A quick code question still gets a direct answer.

To understand code, select some lines and ask **"Explain this code in my project."** You see the selected lines, then what they do, why they are there and how they help your project. If a caller or requirement is missing, the explanation says what is uncertain. Code Privacy refuses or redacts credentials, keys and personal data in the selection. Where the coding agent can read files, you can give a file name and line numbers instead.

## What you can ask for

| Request | What you get |
| --- | --- |
| `privacy` | A read-only privacy scan of the project and its Git history, and the privacy check that must pass before a push |
| `start` | A few project choices, a profile you can change later and a small roadmap |
| `design` | Requirements, public interfaces with short examples, alternatives and acceptance checks |
| `structure` | What each part is responsible for, its dependencies, project maps and a step-by-step migration plan |
| `clean` | A readability improvement you approve, that keeps public interfaces the same and updates the maps |
| `test` | Test results tied to the exact source version, including failures and checks that did not run |
| `review` | Separate findings for correctness and privacy, maintainability and docs, with priorities and what closes each one |
| `bounds` | The current scope, permissions, project map settings, owners and anything on hold |
| `explain` | Your selected code (when safe to show) and a plain-English explanation |
| `hygiene` | A list of what is safe to clean up and how to recover it, for cleanup you approve |
| `starcode-pass` | A read-only assessment of the whole project (`quick`, `comprehensive` or `followup`), with what it did not cover and an optional roadmap |
| `compression` | Size measurements you can compare, a privacy check of archives and a check that quality and speed held up |
| `quality` | One coordinated pass with an owner and evidence for each stage |
| `status` | Recorded progress, privacy state, open findings and the source version checked |
| `update` | A read-only check of your installed version against the latest compatible official release, with its change history |
| `upgrade` | A preview of the latest compatible official release, installed only after you approve |
| `versions` | A list of compatible official releases, older ones included, to preview or install safely |

Three skills, called the foundations, apply to every request, in this order: **Code Privacy**, **Code Bounds** and **Plain English**.

- Code Bounds keeps two project maps up to date as approved edits are made: `API_MAP.md` (public interfaces) and `CODE_MAP.md` (internal structure). They are on by default. To turn them off for one project, use `start --maps off --save` or `workflow map-config --enabled off`.
- A review is read-only unless you ask for changes.
- An ordinary pause holds only the work that depends on it; other approved work continues. A **confirmed privacy leak** pauses the whole project until you have looked at it, fixed it and said to resume.
- For a hard check before sign-off is recorded, pass `--require-recheck` to `starcode.py --project "PROJECT" workflow signoff`.

## How Star Code protects your work

On Claude Code, Codex, Google Antigravity and OpenCode, Star Code installs hooks: small commands the coding agent runs at fixed moments. They load the three foundations when a session starts, check file writes and shell commands, run the privacy review before every commit and push, and ask for tests before a turn ends with untested changes.

Star Code asks you about two kinds of step only: **sudo** (commands that run with administrator rights) and **pushes** (anything that sends your work off this computer). Everything else that passes its checks is approved without a question. Type `/always-allow` to stop the push question in a project when you want pushes to go through unattended; the privacy check still runs. Star Code installs no Git hooks.

[HOOKS.md](HOOKS.md) explains each hook, what it blocks, which skills switch on when, and how to turn the hooks on in each coding agent.

## Keep your own details out

The privacy scanner finds common secrets, keys, local paths and personal email addresses by itself. It can't know your name, your other email addresses or your usernames. You add those to your **private-terms list**, which lives in your home folder outside every project, is locked with a key in your system's own password vault where there is one, and never leaves your computer. Only you can fill it in: the hooks stop the assistant from reading or changing it and open it in your own text editor instead. Each install guide shows the three commands to edit, check and test it, and [PRIVACY.md](PRIVACY.md#your-private-terms-list) explains how it works and its limits.

New in 0.4:

- **`/star-privacy` in every coding agent** (Claude Code, Codex, Google Antigravity and OpenCode) opens your list in your own text editor through the same unlock and re-lock. `/star-privacy status` shows where it is, whether it is locked and how many entries it has, never the entries. `/star-privacy test` runs the fake-data test.
- **Locked with your vault:** the macOS Keychain, Windows Credential Manager, or Secret Service on Linux (GNOME Keyring or KWallet). Opening the file directly shows only scrambled text, and the vault may ask for your computer password when you open the list. With no vault, the list is a plain-text file only your user account can read.
- **A privacy review at commit and push, never on what you type.** Before a commit (the staged changes) and before a push (the project's files, your Git identity and history), Star Code runs `starcode.py --project . privacy review`. If it finds nothing it says "Privacy check: nothing found." If it finds something, one list opens in your own text editor, outside the chat, where you choose keep, allow (this session only) or never (add it to your list) for each item. Secrets are always kept out. The assistant sees only counts, file names and your decision, never the values. See [PRIVACY.md](PRIVACY.md#the-privacy-review-at-commit-and-push).
- **No false alarms.** The block on your list fires only on a real step that targets it, never on chat text or words such as "privacy". Star Code's own public names, such as `starlight-gaming` and `star-code`, are never flagged. See [PRIVACY.md](PRIVACY.md#no-false-alarms).

## Self-test

`selftest.py`, in the unzipped release, checks every 0.4 feature for one coding agent and prints PASS or FAIL for each. Use `claude`, `chatgpt` (or `codex`), `antigravity` or `opencode`:

```sh
python3 -B selftest.py claude
```

It works in throwaway folders with fake data and a private, empty home folder. It never pushes, never uses sudo, never asks you anything, never touches your own private-terms list, settings or `~/.gemini/config/config.json`, and uses no network.

**Experimental builds only, for now:** the command needs `--owner NAME`, where `NAME` is the repository owner's name from the repository address. Right after an install, the installer asks "Enter the repository owner's name to start the tests." and starts the self-test only when the name matches. The name is public: it is a start switch, not a password. This step is removed before 0.4 reaches `main`. Each install guide's Self-test section has the details.

## Command-line tools

From the unzipped release you can run read-only checks, or preview onboarding, against an existing project. Add `--save` only when you want Star Code to remember project choices. Your coding agent does the reasoning and makes the changes you approve.

```sh
python3 -B starcode.py --project "PROJECT" privacy gate
python3 -B starcode.py --project "PROJECT" start "A stock counter for the web" --platform web --experience never --language recommend
python3 -B starcode.py --project "PROJECT" ask "Help me understand the next step."
python3 -B starcode.py --project "PROJECT" status
python3 -B starcode.py --project "PROJECT" workflow morning
python3 -B starcode.py --project "PROJECT" audit instructions
python3 -B starcode.py --project "PROJECT" audit shortcuts
python3 -B starcode.py --project "PROJECT" learn --form
python3 -B starcode.py --project "PROJECT" update
python3 -B starcode.py --project "PROJECT" upgrade
python3 -B starcode.py --project "PROJECT" versions --form
```

Try a read-only code explanation on the bundled example:

```sh
python3 -B starcode.py --project examples explain count.py 1 2
```

The [workflow protocol](shared/protocol.md) covers the private project record (`.star-code/workflow.sqlite3`), how helper agents confirm the privacy rules before they start, privacy pauses, approvals, coverage, findings, hand-offs and morning summaries. Each skill has its own instructions and references.

## Remove, verify and license

`install.py uninstall` removes an install. It checks the install receipt first, keeps any file you changed, and takes out only Star Code's marked section from a shared `AGENTS.md` or `CLAUDE.md`. Your project profile, workflow records and `.star-code/privacy.json` are left alone.

```sh
python3 -B install.py uninstall manual "PROJECT"
python3 -B tests/run.py claude
python3 -B -m unittest discover -s tests
python3 -B tests/synthetic_bench.py --mode deterministic
python3 -B pack.py verify "PATH-TO-RELEASE.zip"
```

- `tests/run.py` runs the shared tests and one coding agent's tests (`claude`, `chatgpt`, `antigravity` or `opencode`). `unittest discover` runs everything.
- Run tests from a spare unzipped copy. They create and remove made-up project folders there.
- The installer uses hard links to create and recover files safely, so the destination must support hard links and keep its files on one drive.
- `pack.py verify` checks the release archive's exact list of files, their details, the `MANIFEST.sha256` checksums and the privacy rules. Add `--strict-repro` to also check that the compressed bytes are identical on the same Python build.

Star Code is released under the [MIT License](LICENSE), which ships inside every release and every install.

## Words used in these docs

- **Coding agent:** the app where an AI assistant writes code for you, such as Claude Code, Codex (in the ChatGPT desktop app, the Codex CLI or an IDE), Google Antigravity or OpenCode.
- **The assistant:** the AI working inside your coding agent.
- **Adapter:** Star Code's setup for one coding agent: `claude`, `chatgpt`, `antigravity`, `opencode`, or `manual` for any other app.
- **Global install / per-project install:** a global install goes once into the coding agent's folders in your home folder and covers every project. A per-project install goes into one project folder only.
- **Hook:** a small command your coding agent runs at a fixed moment, such as when a session starts or before a file is written. Star Code's hooks are in one script, `shared/hooks.py`.
- **Sudo:** running a command with administrator rights, which usually needs your password. On Windows the same job is done by `sudo`, `gsudo`, `runas` and the UAC prompt.
- **Push:** anything that sends your work off this computer, such as `git push`, opening a pull request or publishing a package.
- **Privacy check before every push:** the `privacy gate` command checks everything a push or release would publish; if it finds a problem, or a check can't run, publishing is held.
- **Privacy review:** the `privacy review` command, which the hooks run before every commit and push. It uses the same checks, and anything it finds is listed for you in your own text editor, not in the chat.
- **Private-terms list:** your own list of words to keep out of what you publish, such as your name and email addresses. See [PRIVACY.md](PRIVACY.md#your-private-terms-list).
- **Vault:** your operating system's password store: the macOS Keychain, Windows Credential Manager, or your Linux keyring.
- **Redact:** replace a found value with a placeholder, so a report never repeats the secret back to you.
- **Receipt:** a file the installer writes that lists every file it installed and its checksum, so update, upgrade and uninstall know exactly which files are Star Code's.
- **Stable, Testing, Experimental:** the three release channels. Stable (`main`) is recommended. Testing holds release candidates under review. Experimental holds work in active development.

## All documents

- [CHANGELOG.md](CHANGELOG.md): what changed in each release
- [PRIVACY.md](PRIVACY.md): what Code Privacy does and doesn't do, and its limits
- [HOOKS.md](HOOKS.md): the hooks, per coding agent
- [AGENT-NOTES.md](AGENT-NOTES.md): research notes on how each coding app loads settings, skills and hooks, with sources
- [API_MAP.md](API_MAP.md): public interfaces and commands
- [CODE_MAP.md](CODE_MAP.md): internal structure and how each part is checked
- [CODE_COMMENTS.md](CODE_COMMENTS.md): notes that AI coding agents left in code comments, moved out of the code
- [adapters/README.md](adapters/README.md): every setup and what has been checked on each
- [LICENSE](LICENSE): MIT License
