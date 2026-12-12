# Star Code privacy (`0.4`)

## What this is

This page explains how Star Code's **Code Privacy** skill and its local privacy scanner work in `0.4`: what they read, what they store, what they never send anywhere, what their limits are, and how anyone can repeat the checks offline. If you only read one part, read the [summary](#summary), [Your private-terms list](#your-private-terms-list) and [Honest limits](#honest-limits). Words such as vault, redact and hook are explained in the [README's word list](README.md#words-used-in-these-docs).

## Contents

- [See your list any time](#see-your-list-any-time)
- [Summary](#summary)
- [Your private-terms list](#your-private-terms-list)
- [No false alarms](#no-false-alarms)
- [The privacy review at commit and push](#the-privacy-review-at-commit-and-push)
- [The first-session welcome](#the-first-session-welcome)
- [What Star Code does and doesn't do](#what-star-code-does-and-doesnt-do)
- [Honest limits](#honest-limits)
- [Your AI provider is separate](#your-ai-provider-is-separate)
- [More limits: hooks, coverage and Git history](#more-limits-hooks-coverage-and-git-history)
- [Exactly what is read, stored and sent](#exactly-what-is-read-stored-and-sent)
- [Check it yourself, offline](#check-it-yourself-offline)
- [Privacy review history](#privacy-review-history)

## See your list any time

You can open your private-terms list whenever you like, to view it or change it:

- **In your coding agent:** type `/star-privacy` (or `/star-privacy list`, `open` or `edit`). It works in Claude Code, Codex, Google Antigravity and OpenCode. The list opens in your own text editor, outside the chat.
- **In a terminal:** run `starcode.py privacy terms edit`.
- **To check it without opening it:** type `/star-privacy status`, or run `starcode.py privacy terms status`. You see where it is, whether it is locked and how many entries it has, never the entries.

The list lives in a folder called `.star-code` in your home folder:

| System | Folder |
| --- | --- |
| macOS | `~/.star-code`: the `.star-code` folder inside your user folder in `/Users` |
| Linux | `~/.star-code`: the `.star-code` folder inside your user folder in `/home` |
| Windows | `%USERPROFILE%\.star-code`: the `.star-code` folder inside your user folder in `C:\Users` |

The list is kept locked (encrypted) with your computer's own vault: the macOS Keychain, Windows Credential Manager, or Secret Service on Linux (GNOME Keyring or KWallet). Opening the file directly shows only scrambled text. `/star-privacy` unlocks it through the vault for you, which may ask for your computer password. Where there is no vault, the list is a plain-text file that only your user account can read. [Your private-terms list](#your-private-terms-list) has the details.

## Summary

- **Loaded first.** Code Privacy, added in 0.3 and kept in 0.4, is the eleventh skill and the **first** of the three foundations that load on every supported setup (Google Antigravity, Claude Code and the Claude desktop upload, ChatGPT/Codex, OpenCode and the manual import), including `--foundations-only` mode. Code Bounds and Plain English load after it.
- **Nothing is sent anywhere.** Star Code collects no usage data, sends no analytics, uploads no code or findings and uses no third-party packages. Every privacy check runs on your computer with Python 3.9 or later and its standard library only.
- **Anonymous publishing by default.** Work done without you watching uses a pseudonym or organization name you have confirmed, with a safe noreply email address. Permission to commit, push or publish never includes permission to reveal who you are.
- **A privacy check before every push.** `starcode.py --project . privacy gate` checks files, file names, staged changes, Git author **and** committer details, commit messages, co-author lines, branch and tag names, reachable Git history (merge commits included), draft pull request, issue and release text, and ZIP archives. It never relies on the incremental scan's cache. If a check fails or cannot run, publishing is held.
- **A privacy review at commit and push, never on what you type.** Before a commit (the staged changes only) and before a push or publish (for a git push, your Git identity and the commits the remote doesn't have yet, in the repository the push really runs from; for any other publish, also the project's files), the hooks run `starcode.py --project . privacy review`. If nothing is found you see one line: "Privacy check: nothing found." If something is found, a review list opens in your own text editor, outside the chat, and you choose what happens to each item. The assistant sees only counts, file names and your decision, never the values. See [The privacy review at commit and push](#the-privacy-review-at-commit-and-push).
- **Your own private-terms list, filled in only by you:** the names, email addresses and other details a pattern can't know. It is used only to find and remove those terms from your project before anything is published. It stays in `~/.star-code`, outside every project, locked with a key in your system's own vault where there is one, and is never committed, packaged, uploaded or recorded. The hooks block every read, write or command by the assistant that targets it, and your own text editor opens instead. You can open it yourself any time with `/star-privacy`. See [Your private-terms list](#your-private-terms-list).
- **No false alarms.** The block fires only on a real step that targets the list, its vault entry, its editor copy or the review files. It never fires on chat text, on words such as "privacy" or "private", or on files with a similar name elsewhere. Star Code's own public names are never flagged. See [No false alarms](#no-false-alarms).
- **A project-wide pause on a confirmed leak.** Unclear matches are reported as `suspected` for you to look at, without stopping work. A **confirmed** leak pauses the whole project in `.star-code/workflow.sqlite3`: the coordinator, every helper agent (including ones that join later) and any unattended task stop, while unfinished work and evidence are kept. Work resumes only after you decide what to do, the fix is checked and you say to resume.

---

## Your private-terms list

Star Code's patterns find common secrets, keys, local paths and personal email addresses by themselves, but they can't know your name, your other email addresses, your usernames or your street address. You list those yourself, in your private-terms list. The install prints these commands with the full path of your `starcode.py`; for a global Claude Code install it is `~/.claude/starcode.py`, and each install guide's "Keep your own details out" section gives the path for that coding agent.

| Step | Command | What it does |
| --- | --- | --- |
| 1 | `privacy terms edit` (or type `/star-privacy`) | Opens your list in your own text editor. Add one term per line and save. A JSON list you paste in is read too. |
| 2 | `privacy status` (or type `/star-privacy status`) | Shows where the list is, whether it is locked, which vault holds the key and how many entries it has. Never the entries. |
| 3 | `privacy test` (or type `/star-privacy test`) | Plants a fake email and a fake access token in a throwaway folder, scans it here, shows both caught and hidden, and deletes the folder. Your list is not read. |
| Any time | `privacy remove-terms` | Replaces every term it finds in the project's text files with `[private]` and reports counts only. |
| Any time | `privacy terms export FILE` | Writes an unlocked copy to a file you choose (mode `0600`), with a warning to delete it after. |
| Any time | `privacy terms wipe` | Deletes the list, any editor copy and its key in your vault. |

A full command looks like this:

```
python3 -B ~/.claude/starcode.py privacy terms edit
```

**How it is locked.** A random 256-bit key is kept in your system's own vault: the macOS Keychain, Windows Credential Manager, or your Linux keyring through Secret Service (GNOME Keyring or KWallet). The list is encrypted with that key and checked for tampering before it is read. Star Code ships with no dependencies, so the encryption uses Python's own `hashlib` and `hmac` (HMAC-SHA256 as a stream cipher, with a separate HMAC-SHA256 tag). It has not been independently audited. With no vault (for example a headless Linux server), the list is an owner-only plain-text file, and `privacy status` says so. Star Code asks no extra question either way.

**Where the files are.** All of them are in the `.star-code` folder in your home folder (see [See your list any time](#see-your-list-any-time) for the exact folder on each system):

- `private-terms.enc` is the locked list. Its first line names the format and the vault, and the rest is scrambled text. Opening it in an editor shows nothing readable.
- `private-terms.txt` is used instead only where there is no vault. It is a plain-text file that only your user account can read (mode `0600` on macOS and Linux).
- `private-terms-edit.txt` exists only while you edit a locked list. It is the unlocked copy your editor shows.
- `editor-status.json` says only whether your editor really came up (`open` or `failed`), so an install never says the list is open when no window showed. `open-terms-pending.json` holds only app names: the apps whose install could not show the list, so it opens at that app's next session, and the apps where the list has really come up once. Neither holds any of your terms.
- `selftest-start.json` exists only while an Experimental self-test waits for its start box. It holds a format number, the box's state (`answered`, `cancelled` or `no_box`), the name typed in the box (the public repository owner's name) and a short error code when no box could show. The next self-test run reads it once and deletes it.

**How `/star-privacy` and `privacy terms edit` open it.** Star Code asks your vault for the key, which may ask for your computer password first. It writes an unlocked, owner-only copy (`private-terms-edit.txt`) and opens it in your own text editor. The top of the file is notes on what the list is for. Type your terms at the very bottom, one per line, below the line that says **TYPE YOUR TERMS BELOW THIS LINE**. Each time you save, the list is locked again from that copy. When you close the editor, or after 20 minutes without a save, the copy is overwritten and deleted. With no vault, your editor opens the owner-only `private-terms.txt` directly. With no desktop (an SSH session or CI), no editor opens, and you are told the command to run from your desktop.

**After an install.** Each app's first install opens the list in your editor, even when another app's install already filled it, so you can check it there. The install waits a few seconds and says it is open only when your editor really came up. Some apps run commands in a sandbox that keeps them from your desktop; then the install says so, and the list opens by itself at the start of your next session in that app (one try). Later installs open it only while the list is empty.

**`/star-privacy` in each coding agent.** `/star-privacy`, `/star-privacy list`, `open` or `edit` opens the list. `/star-privacy status` shows where it is, whether it is locked and how many entries it has. `/star-privacy test` runs the fake-data test. In Claude Code and Codex, Star Code's message hook answers the command itself, so the assistant never sees it. In Google Antigravity and OpenCode, the assistant runs the matching `starcode.py` command and passes on only the one line it prints.

**Only you can fill it in.** The hooks block the assistant from reading, writing or running any command that targets the list, its key, its export or its wipe, on every supported coding agent, even when you ask it to add something. Instead they open the list in your own text editor. Please add terms in the editor rather than typing them into the chat, because what you type in the chat goes to your AI provider (the company that runs the assistant).

**It never leaves your computer.** The list is used only to find and remove those terms from your project before publication. Star Code never uploads, sends, shares or records it, or what it finds. The code is one short module, [`shared/private_terms.py`](shared/private_terms.py), and a test fails if it or the scanner ever imports networking code.

## No false alarms

The block on your private-terms list is narrow on purpose, so it stops the assistant only when it really reaches for the list.

**It fires only on a real step.** A file write, edit or read, or a shell command, is blocked when it targets one of these:

- the `.star-code` folder in your home folder itself, or everything in it at once (such as `~/.star-code/*`)
- the list's files in that folder: `private-terms.enc`, `private-terms.txt`, `private-terms-edit.txt` and `private-terms-edit.pid`
- the review files in that folder, whose names start with `privacy-review` (see [The privacy review at commit and push](#the-privacy-review-at-commit-and-push))
- the list's vault entry, `star-code-private-terms`, through a vault tool such as `security` or `secret-tool`
- code that calls the module's functions that read or change the list, or the scanner's own loading of the terms
- the `privacy terms export` and `privacy terms wipe` commands

**It never fires on:**

- what you type in the chat, or the text of your prompts
- words such as "privacy", "private" or "add this to the privacy file", in chat, in other files or in other commands
- files with a similar name somewhere else, such as a `private-terms.txt` inside a project, a project's `.star-code/privacy.json` or `PRIVACY.md`
- other folders in `~/.star-code`, such as `backups`

**Star Code's public names are never flagged.** A built-in list of public names is never treated as private: `starlight-gaming`, "starlight gaming", `star-code`, "star code" and `starcode`. These outrank your private-terms list. Even if you put one of them, or a word inside one of them such as "gaming", on your own list, the public name itself is not flagged and `privacy remove-terms` leaves it as written. The same word elsewhere is still caught. The repository owner's name that the Experimental self-test asks for is one of these public names, so it is never flagged either. The list is `PUBLIC_IDENTIFIERS` in [`shared/privacy.py`](shared/privacy.py).

## The privacy review at commit and push

Star Code checks your work at the two moments it leaves your hands, and never on what you type in the chat.

**When it runs.** The hooks run `starcode.py --project . privacy review` before every commit and before every push or publish that the assistant starts:

- **Before a commit,** it checks only the staged changes, and the Git name and email the commit will be signed with.
- **Before a push or publish,** it checks the project's files, your Git identity, and only the commits the remote does not have yet, which are what the push publishes.

You can run it yourself too: `starcode.py --project . privacy review` for a push, and add `--commit` for the staged changes.

**What it looks for.** Your private-terms list, plus the scanner's own detectors: email addresses, phone numbers, street addresses, home folder paths, private links, secrets, private keys and access tokens.

**What it skips,** because it isn't your own work:

- dependency and vendor folders, such as `node_modules`, `vendor`, `third_party`, `venv`, `.venv` and `site-packages`
- lock files, such as `package-lock.json`, `yarn.lock`, `poetry.lock`, `Cargo.lock` and `go.sum`
- Git submodules
- anything Git ignores
- anything your exceptions name (see below)

**Exceptions.** When something keeps being flagged that you're happy to publish, such as a folder of build logs or a handle that is yours to share, add an exception. Exceptions are lines in your private-terms list, locked with it on this computer and never written into a project:

- `except path: build/` names a folder, file or pattern in the project (a bare name or pattern such as `*.log` matches at any depth), or a full path anywhere on this computer, which can name a folder outside the project.
- `except term: example-handle` names a value, or the start of one.

Add them with `/star-privacy` (or `/star-privacy exceptions`), by choosing `except` for an item in the review list, or by typing an `except path:` line anywhere in the review list. To see or remove one, open the list with `/star-privacy` and delete its line. Private keys and tokens are never skipped by an exception.

**The right repository, and only what is sent.** The check follows `git -C`, `cd` and `--git-dir` with `--work-tree` to the repository a push or commit really runs on, so files in your coding app's own folder are never read for it. A git push sends commits, so files you never committed, ignored files and stashes are not checked; every commit the push sends is, with every file it adds or changes. When Star Code can't be sure which repository it is, or the push is a package or release, it runs the full check of the open project instead.

**Push anyway, once.** If you've looked at what the review found and want the push to go out as it is, change `push anyway: no` to `yes` in the review list (or `commit anyway` for a commit), or run `starcode.py privacy override` in your own terminal and type yes. It covers exactly the items you saw, for the next push only. A new item, or a private key or token, still blocks. Only you can do this: the hooks block your coding agent from the review list and from that command.

**When nothing is found,** you see one line: "Privacy check: nothing found." The commit or push goes ahead as usual.

**When something is found,** one review list opens in your own text editor, outside the chat, and the commit or push waits. The top of the list explains what to do. Each item starts with a choice, which you can change before you save and close the file:

| Choice | What it does |
| --- | --- |
| `keep` (the default) | Keeps it out. The commit or push stays blocked until you remove it. |
| `allow` | Lets it go out. Allowed for this session only. |
| `never` | Keeps it out and adds it to your private-terms list, so it is caught automatically in every check from now on. |

An item you delete, or leave unclear, counts as `keep`. Items that are already on your list, or that are not a word or phrase (such as a possible password), offer only `keep` or `allow`. When you have saved your choices, try the commit or push again. Once nothing is left that blocks it, Star Code shows one summary line for the session, such as "Privacy check: 1 kept out, 2 allowed, 1 added to your private list, so they'll be caught automatically from now on."

**Secrets are always kept out.** Private keys, credentials such as tokens, and key or credentials files are never put on the list and are never offered as `allow`. They block the commit or push until they are removed, and the assistant is told which kind each is ("1 private key"), never the value.

**A missing Git name or email is not a secret.** It means Git has nothing set to sign commits with, so it could use your computer's own name. A commit stops with one plain line saying so and the fix: set a name and email that don't identify you, for example `git config user.name "your-handle"` and `git config user.email "noreply@local"`. A push only gets a note, because the commits it sends already carry their names and those are checked. Creating an empty repository (`gh repo create` without `--push`) sends nothing from this computer, so it is not checked at all.

**One review at a time.** While a review list is open, a second commit or push opens nothing new. Your choices are remembered for each item for the rest of the session, so the same item is never put to you twice.

**What the assistant sees.** Only how many items there are, the names of the files they are in, and what you decided. Never the values.

**Where the review is kept.** The list is `privacy-review.txt` in the `.star-code` folder in your home folder. It is owner-only, it shows the found values to you in plain text while it is open, and it is overwritten and deleted when you close it (or after 30 minutes without a save). `privacy-review.json` keeps your choices for the session as fingerprints only: a hash of each item's kind, place and value, never the value. The hooks block the assistant from all of these files.

**With no desktop.** Where no text editor can be shown (an SSH session or CI), no list is written. You get the exact command to run in a terminal instead. Run there, the same review asks you about each item, one question at a time.

The code is [`shared/privacy_review.py`](shared/privacy_review.py). Like the scanner, it imports no networking code, and a test fails if it ever does.

## The first-session welcome

The first time you open a project, the session-start hook takes a small look at its top level and writes nothing but a marker file, `.star-code/project.json`, that says whether the project was new or already had work and that the welcome was shown.

- **Local and offline.** The hook reads only the project's top-level folder names, its build files (such as `package.json`, `pyproject.toml`, `Cargo.toml`, `go.mod` and `requirements.txt`) and the first heading of its README. Your private terms are hidden from what it passes on. The hook itself makes no network calls.
- **Only public package names may be searched.** The hook marks the public package and framework names it found in the build files, such as `phaser` or `requests`. The assistant may search the web for one of those names alone, and only when it does not recognise it. It is told never to search for the project's own name, its README, its code, its file paths or anything marked `[private]`. Local, linked and Git dependencies, the project's own package names and anything that matches your private-terms list are never on that list. With no build file, the assistant is told not to search at all.
- **No waiting on the network.** If the assistant cannot search, it writes the welcome from the local facts alone.
- **Not repeated.** The welcome and its one offer to look deeper are given once per project. A deeper look starts only if you say yes.

After an app's first finished install, `~/.star-code/welcomed.json` records that the welcome screen was shown. It holds only a format number, a done flag and app names.

## What Star Code does and doesn't do

| Star Code does | Star Code doesn't |
| --- | --- |
| Scan your project, Git history, drafts and archives on this computer | Send code, findings, terms or usage data anywhere |
| Block a push or release when its privacy check fails or can't run | Ask about anything except sudo and pushes (plus the one install question, the review list when a commit or push check finds something, and on Experimental builds the temporary self-test start question) |
| Keep your private-terms list in your home folder, locked with your vault's key | Put the list in a project, a commit, a package or a backup |
| Open the list in your own editor when the assistant tries to touch it, or when you type `/star-privacy` | Show the assistant the list, the key or a count of which terms matched |
| List what a commit or push check found in your own editor, for you to keep out, allow or add to your list | Show the assistant a found value, or run the review on what you type in the chat |
| Redact what it finds in every report | Repeat what it found back to you, unless you pass `--reveal` in a private session, and never your own list's terms |
| Let you export, wipe and test the list any time | Install third-party packages. For privacy checks and your list it runs only Git, your vault's own tool and your text editor |

## Honest limits

- **Anything you type into the chat is seen by your AI provider.** That is why the editor opens instead of the assistant taking your terms.
- **The blocks are not a sandbox.** They catch the usual ways in: file tools and commands that target the list, its key, its module, export or wipe. A program running as you, including code an assistant writes and runs in a roundabout way, or malware on an unlocked computer, can still ask your vault for the key and unlock the list.
- **An unlocked keychain unlocks the list.** Your vault protects the key as well as your login protects the vault.
- **The plain-text fallback is only owner-only.** Without a vault, anyone who can read your files as you can read the list.
- **Deleted copies may linger.** The editor copy is overwritten and deleted, but an SSD, a journaling filesystem, an editor's own backup file or a cloud-synced home folder may keep an older copy.
- **Patterns miss what they don't know.** A name or handle you haven't listed is not found.
- **The review list shows values to you.** While it is open, `privacy-review.txt` holds the found values in plain text so that you can decide. It is owner-only and is deleted when you close it, but the point above about deleted copies applies to it too.
- **`allow` lets an item out.** An item you allow is published with that commit or push. It is allowed for the current session only.
- **The review runs only where the hooks run.** A commit or push you make yourself outside a supported coding agent is not reviewed unless you run `privacy review` first.

## Your AI provider is separate

Star Code's scanner runs entirely on your computer and never sends scanned files, private terms or findings anywhere. But anything you paste into a coding agent's chat, or let the assistant read there (in Google Antigravity, Claude, ChatGPT/Codex, OpenCode or another model provider), is covered by **that provider's own privacy policy, data retention and network handling**. Star Code cannot change or check what your provider does in its cloud.

---

## More limits: hooks, coverage and Git history

1. **Hooks in the coding agent, no Git hooks.** On Claude Code, Codex, Google Antigravity and OpenCode, Star Code installs hooks ([HOOKS.md](HOOKS.md)) that block a write putting a confirmed secret into a tracked file, and run the privacy review before every commit, push or publish the assistant starts. They run only where the coding agent supports hooks and you have trusted them. Star Code installs no Git hooks, background monitors or operating-system sandboxes, so a push you make yourself, or a tool outside those coding agents, is not blocked automatically unless you add your own Git hook or a check on the remote repository. The hooks keep only edit and test times, and whether you turned on `/always-allow` or `/autonomous-mode` (on or off, the project path and the time), in `.star-code/hooks-state.json`. `/always-allow` never skips the privacy check.
2. **Names and handles you haven't listed.** Pattern matching cannot know a personal name or handle you haven't told it about. Add it to your [private-terms list](#your-private-terms-list), to the project's `.star-code/privacy.json`, or pass it with `--private-terms-stdin`.
3. **What is skipped.** Binary files, images, screenshots, files that are not UTF-8, symlinks, cache and dependency folders (`node_modules`, `__pycache__`, `.venv`, `venv`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`) and files over 1 MiB are not read as text, and are listed under `coverage.skipped`. The check before a commit or push also leaves out files and folders that Git ignores and doesn't track, because no commit or push publishes them; it lists how many under `coverage.skipped` (a plain `privacy scan` still reads them). Past commits are read one commit at a time, and a big file in one is read in pieces, so every added line is checked; a single commit that adds more than 256 MiB of text is not read, and the check names that commit. ZIP archive scans stop at 32 MiB of uncompressed data or 4,096 files. Past those limits the check fails closed and reports `coverage.unavailable`.

   Some things that look like personal details are not: an image at a screen scale such as an `icon@2x` PNG file is not an email address, and an address that belongs to a service (any no-reply mailbox such as GitHub's, a `[bot]` account, or the fixed addresses GitHub Actions, Dependabot and Renovate sign commits with) is not a person's identity.
4. **Your hosting account.** A pseudonymous Git name and a provider noreply email protect the details inside Git, **not** who owns or pays for a public hosting account.
5. **History and copies elsewhere.** Deleting a file in a new commit does not erase earlier commits, published pull request refs, forks or remote caches. After an approved fix, check reachable history (`privacy git`) and check remote refs separately.

---

## Exactly what is read, stored and sent

| What | How Star Code handles it |
| --- | --- |
| **Inputs read** | Project-relative UTF-8 text files and filenames inside the approved scope; staged Git diffs/names (`git -c core.quotepath=false diff --cached`); local Git config (`user.name`, `user.email`), ambient `GIT_AUTHOR_*`/`GIT_COMMITTER_*` overrides, branch/tag names, annotated tagger metadata/messages, and reachable commit headers/messages/trailers plus bounded added commit diffs (`git diff-tree -m`); optional user-supplied draft text (`--file` / stdin); optional log input for `condense` (refusing `.star-code/*`, `.env*`, and sensitive credential/key filenames); optional ZIP archive members (stream-capped against ZIP bombs) and comments; optional local `.star-code/privacy.json`, your own private-terms list in `~/.star-code`, or `--private-terms-stdin`. |
| **Processing** | Pure local deterministic matching in [`shared/privacy.py`](shared/privacy.py) separating `confirmed` findings (configured private terms, private keys, high-confidence tokens, local user paths, private document URLs, non-noreply emails outside license attribution, unsafe/missing Git identities, sensitive filenames, labeled phone/street values), `suspected` matches (unlabeled phone/street/secret-assignment heuristics; a secret assignment is found with a prefixed name such as `MYAPP_API_KEY` or as a quoted JSON/YAML key such as `"password": "..."`), and `benign` entries (recognized license/copyright attribution, safe provider noreply addresses, RFC 2606 synthetic example domains). When `condense --redact` runs, `scrub_text_for_condenser` scrubs full multi-line PEM/OpenSSH key blocks, credentials, suspected secrets, phone/address patterns, local paths, private URLs, personal emails, and Unicode NFKC/NFD `private_terms`, and verifies zero residual `scan_text` hits before returning. |
| **Local storage** | Read-only by default. Optional `.star-code/privacy.json` (mode `0600`, created only on explicit `privacy init-config`, kept out of Git and never packaged). Optional `.star-code/privacy-cache.json` (mode `0600`, created only on explicit `privacy scan --incremental`, keyed by SHA-256 of project-relative paths alongside `policy_digest`, `config_digest`, and `scanner_digest`, storing only clean file hashes, sizes, mtimes, and `benign_count` (zero raw paths, dirty files or private terms), written atomically via `O_EXCL` temp files and never trusted by `privacy gate`). Install backups in `~/.star-code/backups/` for a global install, or the project's `.star-code/backups/` for a per-project install (written only after the user says yes to the clean-install list: full copies of the earlier Star Code files, overlapping plugins and skills, settings and instruction files that were removed, plus a `manifest.json` of where each came from; they can hold whatever those files held, stay on this computer, are kept out of Git (a project's `.star-code/` has its own `.gitignore`) and are never packaged). Project workflow state in `.star-code/workflow.sqlite3` (including `/starcode-pass` `pass-record` entries) fails closed on invalid `.star-code/privacy.json` and rejects raw emails, credentials, suspected secrets, keys, local paths, private URLs, labeled/unlabeled phones and addresses, and configured local private terms across authority/privacy/grant/map/pass fields (holding all authority and evidence writes including `revision` and `signoff` while any privacy incident is active). |
| **Your private-terms list** | In `~/.star-code` (or under `STAR_CODE_HOME`). Locked: `private-terms.enc`, mode `0600`, with its key in your system's vault under the name `star-code-private-terms`. No vault: `private-terms.txt`, mode `0600`, with a warning. While you edit, an unlocked copy `private-terms-edit.txt` (mode `0600`) exists; it is locked again on every save and wiped when the editor closes or after 20 minutes without a save. A marker `.editor-opened` holds only a session key. `privacy status` reports a count, never the terms, and reports redact the terms even with `--reveal`. `privacy terms wipe` or uninstalling from the last agent deletes the files and the key. |
| **Privacy review** | In `~/.star-code` (or under `STAR_CODE_HOME`), only while a commit or push check has found something. `privacy-review.txt` (mode `0600`) is the list you edit; it shows the found values to you and is overwritten and deleted when you close it or after 30 minutes without a save. `privacy-review-items.json` and `privacy-review.pid` (both mode `0600`) are working files deleted the same way. `privacy-review.json` (mode `0600`) keeps the session's choices as fingerprints (hashes) and counts, never a value. An item you mark `never` is added to your private-terms list. The hooks block the assistant from all of these files, and it is told only counts, file names and your decision. |
| **Retention & deletion** | Project files (`.star-code/profile.sqlite3`, `.star-code/workflow.sqlite3`, `.star-code/privacy.json`, `.star-code/privacy-cache.json` and, for a per-project install, `.star-code/backups/`) stay inside the project's `.star-code/` folder. Your private-terms list and the backups of a global install stay in `~/.star-code/` in your home folder. All of them stay on this computer, are checked and kept through Star Code upgrades and rollbacks, and are yours to delete. `privacy terms wipe`, or uninstalling Star Code from the last coding agent, deletes the private-terms list and its key. |
| **Outputs** | Redacted reports by default (`[REDACTED:<category>:<hash8>]`) listing affected repository, path/ref/commit, category, `current` vs `historical` exposure, evidence, coverage (`scanned`, `skipped`, `unavailable`), limitations, and next steps. Raw values appear only when the verified owner explicitly passes `--reveal` in a private session. |
| **Network behavior** | `shared/privacy.py` and `shared/efficiency.py` make **zero** network calls and import no networking modules. Only explicit user-invoked release commands (`update`/`upgrade`/`versions` in `shared/releases.py`) contact official Star Code GitHub Pages/Releases URLs. |
| **Third-party dependencies** | **None.** Python 3.9+ standard library only. |

---

## Check it yourself, offline

Anyone can check Star Code's privacy code on their own computer, without installing it and with no network, using made-up test data only:

```sh
# 1. Run the privacy and efficiency tests (made-up data only)
python3 -B -m unittest tests/test_privacy.py tests/test_efficiency.py -v

# 2. Run every offline test, the repeatable benchmark, and the self-test for one coding agent
python3 -B -m unittest discover -s tests -v
python3 -B tests/synthetic_bench.py --mode deterministic
python3 -B selftest.py claude --owner NAME

# 3. Check that the release archive is complete and matches the public site
python3 -B pack.py verify --strict-repro docs/star-code-beta.zip
python3 -B tools/check_public.py .

# 4. Run Star Code's own privacy check on this repository, its history and its archive
python3 -B starcode.py --project . privacy gate --archive docs/star-code-beta.zip --json
```

`--owner NAME` is needed on Experimental builds only; see the [README's Self-test section](README.md#self-test).

---

## Privacy review history

- **0.3, reviewed by a Gemini model (`PASS FOR OWNER RELEASE REVIEW`):** A read-only review by a Gemini model acting as an independent privacy reviewer, limited to the cleaned-up Star Code 0.3 repository and made-up test data. It covered `shared/privacy.py`, `shared/authority.py`, `shared/workflow.py`, `shared/evidence.py`, `shared/releases.py`, `starcode.py`, `install.py`, `pack.py`, all 5 adapters, all 11 skills, `tests/test_privacy.py`, and the public docs and site files. All 10 material and 6 hardening findings from Round 1 (scanning past commit changes, the incident evidence lock, Unicode `_sanitize_label`, exact-fingerprint disclosures, tracking several incidents at once, `incident_assessment` bounds, ZIP-bomb limits, safe parsing of quoted paths in diffs, generated test data, and `source_selection` root checks) were fixed and checked again in Round 2. This was a model-based review, not an audit by an independent third party.
- **0.4:** The new 0.4 features (`condense`, `starcode-pass`, `map-index`, `privacy scan --incremental`, `workflow pass-record`, `handoff-summary`, the private-terms list, the privacy review, `/star-privacy` and the global install) stay on the `Experimental` channel until they get a formal independent review. The privacy review at commit and push (`shared/privacy_review.py`), the narrowed block on the private-terms list and `/star-privacy` are covered too. Local tests cover them in `tests/test_efficiency.py`, `tests/test_privacy.py`, `tests/test_private_terms.py`, `tests/test_privacy_review.py` and `tests/test_global_install.py`.
