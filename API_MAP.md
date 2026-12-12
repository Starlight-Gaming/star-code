# Star Code API Map (`0.4`)

## What this is

This map lists what Star Code offers to people and programs that use it: every command of the command line (`starcode.py`), the installer (`install.py`), the self-test (`selftest.py`), the hook script hosts call (`shared/hooks.py`), and the Python functions other code may call. For each it gives the inputs, what it does, what it writes, and its exit codes. It describes the **Experimental** channel of version `0.4`.

For the internal layout, data locations and the test for each part, see [`CODE_MAP.md`](CODE_MAP.md). For how privacy is handled, see [`PRIVACY.md`](PRIVACY.md). For which test covers each feature, see [`TEST-COVERAGE.md`](TEST-COVERAGE.md). Both maps are kept up to date with every change, and `tests/test_map_coverage.py` fails when a command, module, hook event or guide is missing from them.

## Contents

- [Terms used in this map](#terms-used-in-this-map)
- [Stability tiers](#stability-tiers)
- [1. Command line (`starcode.py`)](#1-command-line-starcodepy)
  - [1.1 Privacy subcommands](#11-privacy-subcommands)
  - [1.2 `privacy terms` actions](#12-privacy-terms-actions)
  - [1.3 `privacy review`](#13-privacy-review)
  - [1.4 Push anyway and exceptions](#14-push-anyway-and-exceptions)
- [2. Privacy scanner (`shared/privacy.py`)](#2-privacy-scanner-sharedprivacypy)
  - [2.1 Privacy review before a commit or push (`shared/privacy_review.py`)](#21-privacy-review-before-a-commit-or-push-sharedprivacy_reviewpy)
- [3. Private-terms list (`shared/private_terms.py`)](#3-private-terms-list-sharedprivate_termspy)
- [4. Workflow journal](#4-workflow-journal-sharedworkflowpy-sharedauthoritypy-sharedevidencepy)
- [5. Efficiency tools and `/starcode-pass`](#5-efficiency-tools-and-starcode-pass-sharedefficiencypy)
- [6. Hooks (`shared/hooks.py`)](#6-hooks-sharedhookspy)
- [7. Installer, adapters, operating-system layer, packager and releases](#7-installer-adapters-operating-system-layer-packager-and-releases)
- [8. Self-test (`selftest.py`)](#8-self-test-selftestpy)
- [9. Environment variables](#9-environment-variables)

---

## Terms used in this map

| Term | Meaning |
| --- | --- |
| Host | The coding agent Star Code runs inside: Claude Code, Codex (with the ChatGPT desktop app), Google Antigravity or OpenCode. |
| Adapter | The module that renders Star Code for one host: `antigravity`, `chatgpt` (Codex), `claude`, `opencode` or `manual`. |
| Global install | One install in a host's own folders in the home folder, used in every project. The default. |
| Per-project install | An install into one project folder only. Optional. |
| Private-terms list | The user's own list of details that must never be published (names, email addresses, usernames and the like), kept in `~/.star-code`, outside every project. |
| System vault | The macOS Keychain, Windows Credential Manager, or the Linux Secret Service keyring. |
| Redacted | A matched value replaced by `[REDACTED:<category>:<hash8>]`, so a report never shows it. |
| Fail closed | When a check cannot run, the step it guards is stopped. |

## Stability tiers

- **Stable Core:** the command line, adapter `render` contracts, the installer lifecycle, the privacy scanner, workflow journal `FORMAT = 1` events and the release functions, carried over from the verified `v0.3`.
- **Experimental:** in active development, not yet formally tested or audited: `/starcode-pass` (`starcode-pass`, `workflow pass-record`, `workflow passes`), `context-digest`, `map-index`, `condense`, `privacy scan --incremental`, `workflow handoff-summary`, the hooks, the global install, the clean install, the private-terms list and its `privacy` commands, the privacy review (`privacy review`, `shared/privacy_review.py`), the self-test, and the Experimental-channel release guards in `shared/releases.py`.
- **Internal:** functions whose names start with `_`, and any function in `shared/`, `adapters/`, `install.py`, `pack.py`, `selftest.py` or `starcode.py` that this map does not list. These may change without notice.

---

## 1. Command line (`starcode.py`)

Runs with the Python 3.9+ standard library only: `python3 -B starcode.py --project PROJECT <command> ...` (`py -3` on Windows). It never runs the target project's code. Global options: `--project` (default: the current folder), `--scope`, `--revision`, `--mode read-only|approved-changes`, `--constraint`, `--output`. With no command it behaves like `ask`. An error prints one line on standard error and exits `2`.

| Command | Mode | Inputs and flags | Output and exit codes |
| --- | --- | --- | --- |
| `ask [request]` | Read-only | `--intent new-project\|ongoing` | Prints the foundation order (`code-privacy`, `code-bounds`, `plain-english`) and routing guidance. Exits `0`. |
| `start [goal]` | Read-only; writes `.star-code/profile.sqlite3` only with `--save` (and a `.gitignore` there if it has none). Cross-Code runs it with `--save` as soon as the onboarding answers are in, without asking | `--form`, `--platform`, `--experience`, `--language`, `--detail`, `--maps on\|off`, `--save` | Asks at most three onboarding choices (no compulsory privacy or map questions); `--form` returns JSON. Exits `0`. |
| `profile` | Read-only | — | Prints the saved choices from `.star-code/profile.sqlite3` as JSON (or `{}`). Exits `0`. |
| `welcome` | Read-only | `--app claude\|chatgpt\|antigravity\|opencode` (default: the app this copy is installed in) | Prints the welcome screen from the end of the first install again (`shared/welcome.py`): the welcome line, what DACI did, the features and that app's commands. Exits `0`. |
| `autonomous` | Changes `.star-code/hooks-state.json` (on and off only) | `on`, `off` or `status` (default) | The person's own switch for autonomous mode in apps with no `/autonomous-mode` (Google Antigravity, OpenCode). `on` and `off` exit `2` with the command to run in a terminal when an app's marker is set or standard input or output is not a terminal; `status` works anywhere. Prints the same lines as `/autonomous-mode`. Exits `0`. |
| `privacy <subcommand>` | Read-only, except `init-config`, `remove-terms`, `scan --incremental`, the `terms` actions that change the list, and `review` (its own files in `~/.star-code`, and the list when the user chooses never) | See [1.1](#11-privacy-subcommands) | Local privacy checks with redacted reports, and the user's private-terms list. Checks exit `0` when clean, `3` when held, `2` on error. |
| `starcode-pass` | Read-only (`writes_performed: 0`) | `--mode quick\|comprehensive\|followup`, `--previous-pass PASS_ID`, `--json` | A read-only project inventory with coverage limits, specialist recommendations, an optional comparison with a previous pass (`resolved`, `unchanged`, `new`, `regressed`, `unverified_custom_findings`), a next step and a roadmap offer. Exits `0`. |
| `context-digest` | Read-only | `--json` | A short session digest: version, foundation order, privacy policy digest, Git revision, map hashes or opt-out, root incident status. Exits `0`. |
| `map-index` | Read-only | `--query TERM`, `--no-verify`, `--json` | Searches `API_MAP.md` and `CODE_MAP.md`, checks each path they name on disk (`verified_paths`, `stale_paths`), rejects `.star-code` and `..` paths, and honors `--maps off` and `workflow map-config --enabled off`. Exits `0`. |
| `condense` | Read-only, reversible | `--file PATH` (or standard input), `--max-lines N`, `--redact`, `--json` | Refuses `.star-code/*`, `.env*` and key or credential files. Collapses repeated passing or progress lines without growing the text, and keeps errors, warnings, exit codes, counts and negations word for word. Exits `0`. |
| `trash move\|list\|restore` | `move` and `restore` move files; `list` is read-only | `move PATH... --reason TEXT [--dry-run] [--include-uncommitted]`, `list`, `restore BATCH`, `--json` | Code Hygiene's recoverable removal (`shared/hygiene.py`): moves items into a dated `.star-code/trash/BATCH/` with a `manifest.json` (path, Git state, files, bytes, reason) and never deletes. Refuses the project root, `.git`, `.star-code`, missing paths and anything outside the project. Holds items with uncommitted edits or untracked files that are not ignored (and everything in a project without Git) unless `--include-uncommitted`. `restore` never overwrites a path that is in use again. Exits `0`, `3` when any item was held, `2` on error. |
| `explain FILE FIRST LAST` | Read-only | `--explanation` | Prints the exact lines and an explanation prompt. Refuses `.star-code/*` and files or selections containing keys, credentials, local paths, private URLs, personal emails or configured private terms. Exits `0`. |
| `learn [FILE]` | Read-only | `--first`, `--last`, `--form`, `--guess`, `--skip` | An optional, ungraded guessing game on safe project source. Exits `0`. |
| `workflow <action>` | Read-only (`status`, `morning`, `admit`, `handoff`, `handoff-summary`, `passes`) or one SQLite write | `init`, `privacy-init`, `privacy-incident`, `privacy-resolve`, `privacy-disclosure`, `privacy-disclosure-revoke`, `map-config`, `pass-record`, `passes`, `handoff-summary`, `grant`, `task`, `admit`, `finish`, `pause`, `resume`, `revoke`, `criterion`, `check`, `finding`, `disposition`, `revision`, `signoff`, `handoff`, `morning`, `status` | A JSON snapshot or decision. `admit` exits `0` when allowed and `3` when held. |
| `audit instructions\|shortcuts` | Read-only | — | JSON list of instruction files, duplicates and broken links, or of `shortcut:` debt markers. Exits `0`. |
| `status` | Read-only | — | The workflow snapshot as JSON, or a plain message when there is none. Exits `0`. |
| `update`, `upgrade`, `versions` | `update` and `versions` are read-only; `upgrade` and `versions --select --apply` change installed files | `--adapter`, `--catalog`, `--select`, `--apply`, `--preview-token`, `--cancel`, `--merge-instructions`, `--form`, `--json` | Checks the official HTTPS catalog, previews a change bound to a token, applies it after approval and rolls back on failure. Updates the project's own install, or the global one when the project has none. Exits `0` on success, `1` when failed or blocked, `2` on invalid input. |
| Skill commands: `design`, `structure`, `clean`, `test`, `review`, `bounds`, `hygiene`, `compression`, `quality` | Read-only | `[request]` | Prints the three foundations and the target skill's instructions. Exits `0`. |

### 1.1 Privacy subcommands

All run on this computer and use no network.

| Subcommand | What it does | Flags | Exit codes |
| --- | --- | --- | --- |
| `privacy scan` | Scans project files and file names. | `--incremental` (reuses the mode-`0600` cache `.star-code/privacy-cache.json`), `--reveal`, `--private-terms-stdin`, `--json` | `0` clean, `3` held |
| `privacy staged` | Scans staged Git file names and added lines. | `--reveal`, `--private-terms-stdin`, `--json` | `0`, `3` |
| `privacy git` | Checks Git identity, refs, author and committer details, trailers and reachable history. | `--base-ref`, `--target-ref` (default `HEAD`), `--no-history`, `--reveal`, `--private-terms-stdin`, `--json` | `0`, `3` |
| `privacy text` | Scans draft PR, issue, review or release text. | `--file`, `--label`, `--reveal`, `--private-terms-stdin`, `--json` | `0`, `3` |
| `privacy archive PATH` | Scans a ZIP archive's file names, comments and text members. | `--reveal`, `--private-terms-stdin`, `--json` | `0`, `3` |
| `privacy gate` | The combined fail-closed publication gate. Always runs a full live scan. `privacy review` runs it inside, and the hooks run that review before every commit and push. | `--staged`, `--no-files`, `--no-git`, `--require-git`, `--destination`, `--text-file` (repeatable), `--archive` (repeatable), `--base-ref`, `--target-ref`, `--no-history`, `--reveal`, `--private-terms-stdin`, `--json` | `0` allowed, `3` held or blocked |
| `privacy init-config` | Creates the project settings file `.star-code/privacy.json` (mode `0600`) if it is absent. | `--json` | `0` |
| `privacy remove-terms` | Replaces each private term found in the project's text files with `[private]`, in place. Leaves `.git`, `.star-code`, links, binary files and files over the scan size limit alone. Reports file names and counts, never the terms. | `--private-terms-stdin`, `--json` | `0` |
| `privacy status` | Same as `privacy terms status`. | `--json` | `0` |
| `privacy test` | Plants a fake email address and a fake access token in a throwaway folder, scans it, shows both caught and hidden, and deletes the folder. Does not read or change the user's own list. | `--json` | `0` when caught, hidden and cleaned up; `1` otherwise |
| `privacy terms <action>` | The user's private-terms list. See [1.2](#12-privacy-terms-actions). | `--json` | `0`; `2` on error |
| `privacy review` | The privacy review before a commit or push. Anything found is listed for the user in their own text editor, or asked on a real terminal, never printed. The hooks run it before every commit and push. See [1.3](#13-privacy-review). | `--commit`, `--session`, `--json`, `--git-push`, `--remote`, `--all-refs`, `--fix`, `--ask` | `0` when clear, `1` otherwise |
| `privacy override` | Push (or commit) anyway, once, with exactly the items the last privacy review found. Only on a real terminal, after the user types yes; the hooks block the assistant from running it. Private keys and tokens stay kept out. See [1.4](#14-push-anyway-and-exceptions). | none | `0` when set, `1` otherwise |

`--reveal` shows matched values to the user privately for review. Terms from the private-terms list stay hidden even with `--reveal`.

### 1.2 `privacy terms` actions

`python3 -B starcode.py privacy terms <action>`. Each action prints where the list is, whether it is locked, which vault holds the key and how many entries it has. It never prints the entries.

| Action | What it does |
| --- | --- |
| `privacy terms setup` | Creates an empty list if there is none (locked when a system vault is available). |
| `privacy terms status` | Reports the location, lock state, vault and entry count. |
| `privacy terms edit` | Opens the list in the user's own text editor. A locked list opens as an owner-only editor copy that is locked again on every save and wiped when the editor closes, or after 20 minutes without a save. Where no editor can be shown (no desktop, an SSH session, CI), it says so. |
| `privacy terms export FILE` | Writes an unlocked, owner-only copy to `FILE`, with a warning to keep it out of every project. Exits `2` when `FILE` is missing. |
| `privacy terms wipe` | Deletes the list, any editor copy and its key in the vault. |

The hooks block the assistant from running `privacy terms export` and `privacy terms wipe` (see [6](#6-hooks-sharedhookspy)), so only the user can. `privacy terms status` also counts the exceptions in the list ([1.4](#14-push-anyway-and-exceptions)).

### 1.3 `privacy review`

`python3 -B starcode.py --project . privacy review [--commit] [--session ID] [--json] [--git-push [--remote=NAME] [--all-refs]] [--fix] [--ask]`. `--git-push` (the hooks pass it for a git push whose repository they worked out, with `--project` set to that repository) checks only what the push sends: the commits the remote lacks, never uncommitted files; `--remote=` with no name means an unknown destination, so the whole history; `--all-refs` is a mirror push. Runs `shared.privacy_review.run` ([2.1](#21-privacy-review-before-a-commit-or-push-sharedprivacy_reviewpy)) and prints one plain line, or with `--json` the result (status, counts and file names, never an item).

| Flag | Meaning |
| --- | --- |
| `--commit` | Check the staged changes for a commit. Without it, check what a push would publish. |
| `--session` | The coding session, so an item the user has decided is never put to them again in that session. Defaults to `terminal`. |
| `--json` | Machine-readable output. Also turns off the terminal questions. |
| `--fix` | Clean what can be cleaned before checking (the hooks always pass it): see `fix` in [2.1](#21-privacy-review-before-a-commit-or-push-sharedprivacy_reviewpy) and [2.2](#22-self-fixing-privacy-sharedprivacy_fixpy). |
| `--ask` | A push only. Put what the push would publish into the push question (status `ask`) instead of a review list. The hooks pass it on the apps that can ask (Claude Code, Antigravity). |

When standard input and output are both a terminal, `--json` is not given and no text editor can be shown, the items are asked one by one on that terminal. Outside a Git repository a commit check prints "Privacy check: nothing to check outside a Git repository." Exits `0` when the status is `clear`, and `1` for `ask`, `review`, `blocked` or `held`.

### 1.4 Push anyway and exceptions

Both are the user's own way past a blocked commit or push. The assistant can do neither: the hooks block every step that would (`privacy override`, and the `privacy_review` and `private_terms` calls that set them).

- **Push anyway, once.** In the review list, change `push anyway: no` (or `commit anyway: no`) to `yes`, or run `python3 -B starcode.py privacy override` in a terminal. It covers exactly the items that review found, for the next push of that kind in that session, and is then gone. A new item, or any private key or token, still blocks. The result then has `"overridden": N` and says the push went anyway, this once.
- **Exceptions.** Lines in the private-terms list, locked with it, that the review never flags:
  - `except path: build/`: a folder, file or pattern relative to the project (a bare name or pattern such as `*.log` matches at any depth), or a full path anywhere on the computer, which can name a folder outside the project.
  - `except term: example-handle`: a value, or the start of one.

  Add them in the list with `/star-privacy` (or `/star-privacy exceptions`), by choosing `except` for an item in the review list, or with an `except path:` line typed anywhere in the review list. Remove one by deleting its line with `/star-privacy`. Private keys and tokens are never skipped by an exception.

```sh
python3 -B starcode.py privacy override
```

**Examples (made-up data):**

```sh
python3 -B starcode.py --project examples explain count.py 1 2
python3 -B starcode.py --project . privacy gate --json
python3 -B starcode.py privacy terms edit
python3 -B starcode.py privacy status
python3 -B starcode.py privacy test
python3 -B starcode.py --project . audit instructions
```

---

## 2. Privacy scanner (`shared/privacy.py`)

Stable Core. Every function works locally, with no network calls and no telemetry. Matched values are redacted unless `reveal=True` is passed. Terms from the private-terms list are hidden even then.

- `policy_digest(bundle: Path | None = None) -> str`
  - SHA-256 hex digest of `skills/code-privacy/SKILL.md`. Raises `ValueError` if the file is missing or a link.
- `load_private_config(project: Path, extra_terms=()) -> dict`
  - Read-only. Combines the optional project file `.star-code/privacy.json` (`format: 1`), the user's private-terms list (`load_personal_terms`) and `extra_terms`. Rejects links and hard-linked files (`st_nlink != 1`) and warns on broad POSIX permissions. Adds `personal_terms` (the count), `hidden_term_list` and `hidden_terms`, so the list's terms never appear in a report. Raises `ValueError` when the list exists but cannot be unlocked, so the gate fails closed.
- `load_personal_terms() -> tuple[list[str], list[str]]` / `personal_terms_status() -> dict` / `setup_personal_terms() -> dict`
  - Hand over to `shared.private_terms.load`, `status` and `setup` ([3](#3-private-terms-list-sharedprivate_termspy)).
- `remove_terms_from_files(project: Path, config: dict | None = None) -> dict`
  - Replaces each configured private term (case-insensitive, longest first) in the project's text files with `[private]`, through a temporary file and `os.replace`, keeping each file's permission bits. Skips `.git`, `.star-code`, links, hard-linked files, binary files and files over the scan size limit. Returns `files_changed`, `replacements`, `terms` (a count) and `placeholder`.
- `init_local_config(project: Path) -> dict`
  - Creates `.star-code/privacy.json` with mode `0600` using `O_CREAT | O_EXCL`, only when absent. An existing file is kept unchanged.
- `redact_value(value: str, category: str) -> str` / `contains_raw_sensitive(text: str, private_terms=()) -> bool` / `check_sensitive_filename(rel_path, config, ...) -> list[dict]`
  - Deterministic redaction tag, raw-sensitive check (keys, credentials, suspected secrets, labeled and unlabeled phone numbers and addresses, local paths, private URLs, personal emails, and Unicode-normalized private terms), and sensitive file-name check.
- `is_safe_noreply_email(email: str, allowed_emails=None) -> bool` / `is_synthetic_email(email: str) -> bool`
  - Accept `noreply@local`, known provider no-reply domains, an explicit local allowlist, the RFC 2606 example domains, and service identities (`is_service_email`).
- `is_service_email(email: str) -> bool`
  - True for a machine address that is never a person: a no-reply local part (`noreply`, `no-reply`, `donotreply` and the like, also with a `+tag`), an account ending in `[bot]`, or a known CI and bot address in `_SERVICE_EMAILS` (GitHub Actions, Dependabot, Renovate, GitLab and Bitbucket bots).
- Email matching skips image names at a screen scale (`_ASSET_SCALE`), so an `icon@2x` or `AppIcon-60@3x` PNG file name is a file name, not an address, while an address at a domain that only starts with a scale, such as 2xample, is still an address.
- `scan_text(text, *, label="text", surface="publication-text", exposure="current", config=None, reveal=False) -> dict`
- `scan_files(project, *, scope=".", config=None, reveal=False, incremental=False, bundle=None, skip_git_ignored=False) -> dict`
  - `skip_git_ignored=True` leaves out the files and folders Git ignores (`_git_ignored`, from `git ls-files --others --ignored --exclude-standard --directory`), since no commit or push publishes them, and reports them as one `git-ignored` entry in `skipped`. A file Git tracks is always read. The publication gate uses it; a plain `privacy scan` still reads everything.
  - A full live scan by default. `incremental=True` reuses the mode-`0600` `.star-code/privacy-cache.json`, keyed by SHA-256 of project-relative paths and storing `policy_digest`, `config_digest`, `scanner_digest`, file hashes, sizes, modification times and `benign_count` (never raw paths, findings or private values). It merges scoped updates into the root entries and ignores a cache that is a link, hard-linked or readable by others.
- `scrub_text_for_condenser(text, *, config=None) -> str`
  - Replaces whole PEM and OpenSSH private-key blocks, credentials, suspected secrets, phone numbers, street addresses, local paths, private URLs, personal emails and normalized private terms with `[REDACTED:...]` markers.
- `scan_staged(project, *, config=None, reveal=False) -> dict`
- `scan_git(project, *, config=None, reveal=False, base_ref=None, target_ref="HEAD", check_history=True, unpushed_only=False, remote=None, sent_refs_only=False, all_refs=False) -> dict`
  - History is read one commit at a time, and each file's added lines in pieces of `MAX_SCAN_BYTES` (`_pieces`), so a long history is read in full. A commit that adds more than `MAX_COMMIT_DIFF_BYTES` (256 MiB) of text is reported as unavailable with its short id and `git show --stat`, and the gate holds.
  - `unpushed_only=True` checks only the commits the remote does not have yet, which is what a push publishes (the privacy review before a push uses it). With `remote`, only that remote's branches count as already sent, and a remote with no branches here, or `""` for an unknown destination, gets the whole history. `sent_refs_only` reads branches, tags and HEAD, leaving out local-only refs such as stashes and backups; `all_refs` (a mirror push) reads every ref. `_patterns_in` skips patterns whose required words (`_NEEDS`, `_NEEDS_IGNORING_CASE`) are not in a line, so the scan stays fast.
- `check_git_identity(project, *, config=None, reveal=False) -> dict`
  - Checks only the name and email the next commit would be signed with (Git settings, with `GIT_AUTHOR_*` overrides). Returns `confirmed`, `benign` and `unavailable`. The review runs it before a commit.
- `scan_archive(archive_path, *, config=None, reveal=False) -> dict`
- `gate_publication(project, *, scope=".", revision=None, destination=None, check_files=True, check_staged=False, check_git=True, check_history=True, require_git=False, base_ref=None, target_ref="HEAD", text_inputs=(), archive_paths=(), extra_terms=(), reveal=False, disclosures=(), unpushed_only=False, remote=None, sent_refs_only=False, all_refs=False) -> dict`
  - The fail-closed publication gate. Returns `decision` (`allowed`, `held`, `held-review` or `blocked-incident`), `ok`, `incident_required`, `confirmed`, `suspected`, `coverage` (`scanned`, `skipped`, `unavailable`), `limitations`, `host_data_note` and `recommended_next_steps`.
- **Star Code's public names:** `PUBLIC_IDENTIFIERS` (`starlight-gaming`, `starlight gaming`, `star-code`, `star code`, `starcode`, matched case-insensitively by `_PUBLIC_RE`) are public by design and are never flagged as private, even when a private-terms entry matches part of one, and they outrank private terms. `_mask_public` blanks them out of folded text before a term is matched (`_term_in`), in `contains_raw_sensitive`, `check_sensitive_filename`, the line scan behind `scan_text` and the other scans, and the Git identity check. `_protect_public` swaps them for placeholders and `_restore_public` puts them back around every replacement of private terms, in `remove_terms_from_files`, `scrub_text_for_condenser` and the redaction of labels, so they stay as written.
- **Concurrency:** the default scans are stateless and read-only. `init_local_config` (`O_EXCL`) and `scan_files(..., incremental=True)` (a unique `NamedTemporaryFile` and an atomic `os.replace`) are safe under concurrent calls.

**Example (made-up data):**

```python
from shared.privacy import scan_text

report = scan_text("Author: Star Code <noreply@local>", label="sample")
assert report["confirmed"] == []
assert report["benign_count"] == 0  # noreply@local has no dot in its domain
```


### 2.1 Privacy review before a commit or push (`shared/privacy_review.py`)

Experimental. Standard library only. It imports no networking code (a test fails if it does) and sends nothing anywhere. It runs the publication gate at the two moments something leaves the user's hands, a commit (the staged changes) and a push (everything the push would publish), never on what is typed in the chat. It tells the coding agent only counts, file names and the user's decisions, never an item.

- `run(project, session: str, surface: str = "push", *, terminal=False, open_editor=True, git_push=False, remote=None, all_refs=False, fix=False, ask=False) -> dict`
  - `surface` is `push` or `commit`. A commit in a folder without `.git` is `clear` with an empty message. Otherwise it calls `gate_publication` with `reveal=True` (the staged changes, with `require_git`, for a commit, plus `privacy.check_git_identity`; files, Git identity and history for a push; with `git_push=True`, `remote` and `all_refs`, set by the hooks for a git push from a known repository, the Git identity and the commits the remote lacks, never uncommitted files), then `collect`, and drops items already decided in this session. A missing Git name or email (`NO_IDENTITY`, `git_identity_missing`) is not a secret: without `fix`, before a commit it returns `blocked` with one plain line and the fix (`SET_IDENTITY`), and before a push it only adds a note to the message. With `fix` (the hooks), `fix_before(root, config, session, commit)` first sets an anonymous repository identity, and before a commit replaces private values in staged files and takes key files out of the commit (`shared/privacy_fix.py`, [2.2](#22-self-fixing-privacy-sharedprivacy_fixpy)); for a git push it then rewrites unpushed commits signed with a personal name or email (`fix_unpushed_identity`) and checks again. What it did comes first in the message (`fix_note(notes, surface)`: "Star Code cleaned this commit: ..."). Under `fix`, a commit with items left that are not secrets and not kept out goes ahead (`clear`, "... stay in this commit on this computer. Star Code asks about them before they are pushed."), and a commit check that could not run is `clear` with a note, since the push is checked in full. With `ask` on a push, new items that are not secrets give status `ask` with "Privacy check: this push would publish N item(s) (kinds) in M place(s). Approve it only if they are meant to be public." The result carries `git_identity_missing`. Messages name what was found by kind and count (`kinds`, using `LABELS` and `SECRET_LABELS`), never by value.
  - Returns `status`, `message` (one plain line), `counts` (`keep`, `allow`, `never` for the session), `surface`, `skipped`, `secrets`, `found`, `new`, `unavailable`, and for `review` and `blocked` the `files`; `review` also has `opened`. `status` is `ask` (with `ask` only) when a push should be put to the user with its items named by kind, `held` when a check could not run, `review` when there are new items (a list is waiting for the user), `blocked` when items the user kept out, or secrets, remain, and `clear` otherwise. A clear result's message is "Privacy check: nothing found." or the `summary` of the session's choices.
  - With new items and `terminal=True` it asks them with `ask_in_terminal` and checks again. Otherwise, unless a review is already open (`review_open`), it writes the review list and the items file and, when `open_editor` is true and an editor can be shown, starts `watch` in a detached process (`WATCH_HELPER`); with no editor it wipes both files again and the message gives the terminal command instead.
- `collect(project, report, config) -> tuple[list[dict], list[dict], int]`: splits a gate report's findings into items to review, secrets that are always kept out, and how many were skipped because `not_your_own_work`. Each item has `key`, `category`, `file`, `line`, `never_ok` and, for review items only, `value` (the user's own private terms are shown only to the user, in the list).
- `item_key(finding) -> str`: the fingerprint of one item, the first 24 hex digits of SHA-256 over its category, its place and its redacted tag. It holds no value.
- `finding_path(finding) -> str | None` / `not_your_own_work(project, findings) -> list[bool]`: the project file a finding is in (`None` for Git settings), and whether each finding is in `DEPENDENCY_FOLDERS`, a `LOCK_FILES` name, a Git submodule (from `.gitmodules`) or a Git-ignored file.
- `render(items, surface) -> str`: the review list: `HEADER`, then one line per item grouped by file, each starting `keep   [N]`, with a note `(keep or allow)` where never is not offered.
- `read_choices(text, items) -> dict[str, str]`: each item's choice from the saved list, read by `CHOICE_LINE`. Anything missing, unclear or not offered counts as keep.
- `apply(session, items, choices) -> dict`: records the choices in the session state and adds the values of never items to the private-terms list (`private_terms.save`), marking the matches that follow as kept out. Returns the counts only.
- `summary(counts) -> str`: "Privacy check: nothing found." or "Privacy check: N kept out, N allowed, N added to your private list...".
- `watch(session, idle_minutes=30, poll_seconds=1.0) -> dict`: opens the written list in the user's editor, applies the choices on every save, and at the end (the editor closes, or `idle_minutes` pass without a save) applies them once more and overwrites with zeros and deletes the list, the items file and the session marker.
- `ask_in_terminal(items, surface, ask=input, say=print) -> dict[str, str]`: the same review as questions, for a real terminal with no desktop.
- `load_state(session) -> dict` / `save_state(state) -> None` / `review_open() -> bool` / `review_file() -> Path` / `folder() -> Path`: the session state (a new one for another session), whether a review is open (its marker names a running process; on Windows, a marker under an hour old), the list's path and `~/.star-code`.
- **Choices:** `KEEP`, `ALLOW` and `NEVER` (`keep`, `allow`, `never`). keep keeps the item out and the step stays blocked until it is removed; allow lets it go out for this session only; never keeps it out and adds it to the private-terms list. Every item starts as keep. `ALWAYS_KEPT_OUT` (`private_key`, `credential`, `sensitive_file`) is never put to the user and always blocks. `NOT_FOR_THE_LIST` adds `private_term`, `private_filename` and `suspected_secret`, which cannot be added to the list, so they are offered keep or allow only. `LABELS` holds the readable name of each kind of item.
- **Files**, in `~/.star-code`, each written owner-only through `private_terms._write_private`: privacy-review.txt (the list, holding the items' values, present only while it is open), privacy-review-items.json (the open review's items, for the helper), privacy-review.pid (marks an open review) and privacy-review.json (the session, each item's fingerprint and choice, and the counts, never a value or a path). The first three are wiped with `private_terms._shred` when the review ends.

### 2.2 Self-fixing privacy (`shared/privacy_fix.py`)

Experimental. Standard library only, no network. The privacy review calls it with `fix` so that a private detail is removed or replaced instead of stopping the work. It changes only exact, known kinds (`FIXABLE`: `personal_email`, `private_term`, `local_path`) and the Git identity, and never a secret's value.

- `anonymous_identity(project) -> tuple[str, str]`: the name and email to use, `ANON_NAME` (`anonymous`) and `ANON_EMAIL` (`noreply@local`), or the user's own choice in `git config starcode.anonName` and `starcode.anonEmail` (an email that is not a no-reply address is ignored).
- `fix_identity(project, config) -> bool`: when the next commit would be signed with a personal or missing name or email, sets the repository's own `user.name` and `user.email` to the anonymous identity. Leaves alone a name set by `GIT_AUTHOR_*` or `GIT_COMMITTER_*` for one command. True when it changed something.
- `fix_staged(project, config, skip) -> dict`: for a commit. Takes staged key and credentials files (`sensitive_file`) out of the commit with `git rm --cached` and adds them to `.git/info/exclude`, keeping them on disk. In staged files with no other unstaged change, replaces personal emails with `noreply@local`, the home folder with `~` and private terms with `[private]` (`_replace_values`, keeping Star Code's public names), keeps each file's mode and stages it again. `skip(finding)` leaves out what the user allowed, their exceptions and others' work. Returns `files_changed`, `files_unstaged` and `kinds` (counts by kind), never a value.
- `flagged_commits(report) -> list[str]`: the commits whose author or committer the gate flagged.
- `fix_unpushed_identity(project, report, all_refs=False) -> dict`: for a git push. Writes the flagged commits and every commit after them again with the anonymous author and committer, keeping their dates, messages and files (`git commit-tree`), saves the old branch tip as `refs/star-code/backup/<branch>/<time>` (`BACKUP_REFS`) and moves the branch with an old-value check. It refuses, and changes nothing, for a mirror push, a detached HEAD, a branch with no upstream, a flagged commit outside `upstream..HEAD` or already on a remote branch or tag, a merge in that range, or a commit with an encoding header. Returns `rewritten` (a count) and `backup`, or `why`.

---

## 3. Private-terms list (`shared/private_terms.py`)

Experimental. One short module, standard library only, that imports no networking code (a test fails if it does). The only programs it starts are the vault's own command-line tool and the user's text editor. It writes nothing into any project.

**Where things are.** `folder()` is `~/.star-code` (`STAR_CODE_HOME/.star-code` when `STAR_CODE_HOME` is set). Inside it: `locked_file()` (private-terms.enc), `plain_file()` (private-terms.txt, used only when no vault is available), `editor_copy()` (private-terms-edit.txt, present only while the editor is open) and the editing-session marker private-terms-edit.pid. This module writes every one of its files owner-only (folder mode `0700`, files mode `0600` on macOS and Linux) through a temporary file and `os.replace`. The hooks' marker .editor-opened in the same folder is not written by this module and gets no forced mode (see [6](#6-hooks-sharedhookspy)). A list file that is not an ordinary, unshared file is refused.

**The vault.** `vault_kind() -> str` returns `macos-keychain` (when the `security` tool is present), `windows-credential-manager` (through `ctypes` and `advapi32`), `secret-service` (when `secret-tool` and a D-Bus session are present) or `none`. `STAR_CODE_TERMS_VAULT=none` forces `none`; when `STAR_CODE_HOME` is set it is `none` unless `STAR_CODE_TERMS_VAULT=os`. The key is 32 random bytes, stored base64-encoded under service `star-code-private-terms`, account `key`. On macOS the key is passed to `security` on standard input, so it never shows in the process list. `VAULT_NAMES` holds the readable name of each vault.

**Locking.**

- `lock(key: bytes, plaintext: bytes) -> bytes` returns a 16-byte random nonce, the text XORed with an HMAC-SHA256 keystream in counter mode, and a 32-byte HMAC-SHA256 tag over the format name, nonce and text. The encryption and authentication keys are derived separately from `key`.
- `unlock(key: bytes, sealed: bytes) -> bytes` checks the tag first and raises `ValueError` if the data was changed or the key does not match.
- The locked file's first line names the format and the vault (`STAR-CODE-PRIVATE-TERMS 1 <vault>`); the second is the sealed data in base64.

**Reading and writing.**

- `parse(text: str) -> list[str]`: one term per line, `#` for notes, blank lines ignored, duplicates removed (Unicode NFKC, case-insensitive). A line holding a JSON list, or `{"private_terms": [...]}`, is read too.
- `load() -> tuple[list[str], list[str]]`: the terms and any warnings. No list means no terms. A locked list whose key is missing, or that fails its tag check, raises `ValueError`. Also reads a plain list and an editor copy left behind by an editing session that was cut short.
- `save(terms: list[str]) -> str`: locks the list when a vault is available, creating the key the first time, and then overwrites the plain file with zeros and deletes it. Falls back to the owner-only plain file when the vault fails. Returns the vault used.
- `status() -> dict`: `location`, `exists`, `encrypted`, `vault`, `vault_name`, `entries` (a count), `file`, `editor_copy_on_disk`, `warnings` and `uploads: "never"`. Never the entries.
- `HEADER: str`: the notes every list file starts with (the saved list, the editor copy and an export). They end with a marked line, TYPE YOUR TERMS BELOW THIS LINE, so the user types their terms at the bottom of the file, right under it. Every header line starts with `#`, so `parse` skips it.
- `describe(result: dict) -> str`: one plain sentence from `status()`: where the list is, whether it is locked with a key in the named vault or kept as an owner-only plain-text file, how many entries it holds, and that it never leaves this computer. With no list it says so and names `/star-privacy` and `privacy terms edit`. `/star-privacy status` answers with it.
- `setup() -> dict`: creates an empty list if there is none; adds `created`.
- `export(destination) -> dict`: writes an unlocked owner-only copy; returns `exported_to`, `entries` and `warning`.
- `wipe() -> dict`: overwrites with zeros and deletes the locked list, the plain list, the editor copy and the session marker, and, when a vault is in use, deletes the key from it. Returns `removed` and `vault_key_removed`.

**Editing.**

- `editor_command(path) -> list[str] | None`: the user's editor, or `None` when `STAR_CODE_NO_EDITOR` or `CI` is set, or no desktop is available (no `DISPLAY` or `WAYLAND_DISPLAY` on Linux; an SSH session on macOS). Notepad on Windows; `open -W -n -t` on macOS; on Linux `VISUAL` or `EDITOR` when it is one of `WAITING_EDITORS`, otherwise `xdg-open`.
- `edit(idle_minutes=20, poll_seconds=1.0) -> dict`: if an editing session is already open, returns `already_open`. With no vault, opens the plain file directly. Otherwise writes the owner-only editor copy, opens it, locks the list again each time the copy is saved, and when the editor closes (or after `idle_minutes` without a save, for editors that return at once) saves a last time and wipes the copy and the session marker. Returns the status with `opened`, which is true only when the editor really came up (`_came_up`: still running after two seconds, or finished without an error; `open` on macOS stops with an error at once when a sandbox keeps it from the desktop). It also writes `editor_status_file()` (`editor-status.json`, `{"state": "open"}` or `{"state": "failed"}`).
- `wait_for_editor(timeout=6.0) -> bool` and `clear_editor_status()`: an install or hook that started the editing helper waits for that file. `pending_apps()` and `set_pending(app, pending)` keep `open-terms-pending.json` (`{"format": 1, "apps": [...], "shown": [...]}`, app names only): the apps whose install could not show the list, so their next session opens it. `shown_apps()` lists the apps where the editor really came up once, and `mark_shown(app)` adds one and takes it off the pending list; an install opens the list until it has come up once for that app (`private_terms_editor_wanted(first, has_terms, shown)`).

**Showing the check work.** `demo() -> dict` runs the `privacy test` command: returns `planted`, `caught` (categories), `findings` (redacted), `hidden_in_report`, `folder_deleted` and `network_used: false`.

---

## 4. Workflow journal (`shared/workflow.py`, `shared/authority.py`, `shared/evidence.py`)

Stable Core.

- `shared.workflow.run(project: Path | str, command: str, payload: dict | None = None) -> dict` / `shared.authority.ensure_state_defaults(state: dict) -> dict`
  - **Commands:** `"init"`, `"apply"`, `"admit"`, `"status"`, `"handoff"`, `"handoff-summary"`, `"morning"`, `"passes"`.
  - **Atomicity:** SQLite `BEGIN IMMEDIATE` transactions, `APPLICATION_ID = 1396918086`, `FORMAT = 1`, `expected_sequence` optimistic concurrency, and hard-link staging on creation. Rejects linked project roots and leftover sidecar files (`-journal`, `-wal`, `-shm`), and fails closed on an invalid or linked `.star-code/privacy.json`.
  - **Authority events (`shared/authority.py`):** `privacy-init`, `privacy-incident`, `privacy-resolve`, `privacy-disclosure`, `privacy-disclosure-revoke`, `map-config`, `pass-record`, `grant`, `task`, `finish`, `pause`, `resume`, `revoke`.
  - **Evidence operations (`shared/evidence.py`):** `criterion`, `check`, `finding`, `disposition`, `revision`, `signoff`.
  - **Errors:** raises `ValueError`, `OSError` or `sqlite3.Error` on invalid input, a stale sequence, a missing worker privacy acknowledgment, an active privacy incident or a storage problem, without partial commits. `admit` never raises for a policy hold; it returns `{"decision": "held", "reason": "..."}`.

---

## 5. Efficiency tools and `/starcode-pass` (`shared/efficiency.py`)

Experimental. Offline, standard library only, no writes during read-only inspection and no network calls.

- `context_digest(project: Path, scope: Path, bundle: Path) -> dict`
  - Read-only session digest: installed version, foundation order, privacy policy digest, Git revision, map hashes or opt-out, and root incident and pass status.
- `map_index(project: Path, scope: Path, *, query=None, verify_paths=True) -> dict`
  - Read-only lookup across `API_MAP.md` and `CODE_MAP.md`. Paths written in backticks are checked on disk and missing ones are listed in `stale_paths`. Rejects `..` and `.star-code` paths even with `verify_paths=False`, and respects `--maps off` and `workflow map-config --enabled off`.
- `condense_output(text: str, *, max_lines=60, redact=False, config=None) -> dict`
  - Collapses runs of repeated or passing lines without growing the text, keeps errors, warnings, exit codes, counts and negations word for word, and with `redact=True` checks that `scan_text` finds nothing left.
- `starcode_pass_inventory(project: Path, scope: Path, *, mode="quick", bundle: Path, previous_pass_id=None) -> dict` / `compare_passes(previous: dict, current: dict, *, workflow_findings=None) -> dict`
  - Read-only assessment in three modes (`quick`, `comprehensive`, `followup`) with coverage limits, specialist recommendations, metric regression tracking and checked workflow findings (`resolved`, `unchanged`, `new`, `regressed`, `unverified_custom_findings`).

---

## 6. Hooks (`shared/hooks.py`)

Experimental. A standard-library script shipped in every hooked adapter's runtime copy and called by each host's hook file.

**Command:** `python3 -B shared/hooks.py --host claude|codex|antigravity|opencode --event session-start|prompt|pre-tool|stop|permission|subagent-start`. The hosts are `HOSTS` and the events are `EVENTS`. It reads the host's JSON payload on standard input and writes that host's JSON answer on standard output. It exits `0`, except `2` when it cannot even report its own failure and the raw input is a push or a sudo step (`PUSH_PATTERNS`, `ESCALATION_PATTERN`), so a broken hook never blocks ordinary edits.

**Events and the host names they answer:**

| Event | Claude Code / Codex hook name | What it does |
| --- | --- | --- |
| `session-start` | `SessionStart` | Injects the three foundations in order and the skill map. Warns when the marked Star Code section is missing from `CLAUDE.md` (Claude Code) or `AGENTS.md` (Codex, OpenCode). On Antigravity the context goes in `injectSteps`. |
| `prompt` | `UserPromptSubmit` | Adds a one-line foundation reminder and names matching task skills. Answers the user's own `/always-allow`, `/autonomous-mode` and `/star-privacy` messages itself (Claude Code, Codex). |
| `pre-tool` | `PreToolUse` | Checks a tool call before it runs (below). |
| `stop` | `Stop` | Asks the agent to go on once per edit when files changed after the last recognized test run, or when skills the work called for were not read (`stop_reason` returns `(reason, notice)`). A second stop for the same edit (the host's `stop_hook_active` or `continuationActive`, or already asked) goes through and tells the user once in a notice. Skipped when the user cancelled (`terminationReason` `USER_CANCELED`). |
| `permission` | `PermissionRequest` (Claude Code and Codex) | Answers the app's own permission prompt, only in autonomous mode, and never for a push. |
| `subagent-start` | `SubagentStart` (Claude Code and Codex) | Gives an agent that another agent starts the three foundations and the list of Star Code skills with their paths (`subagent_start_context`, at most `SUBAGENT_LIMIT` characters, or a short list). Never blocks. |

**Skills at the right moment (every host, Experimental, `shared/skill_guide.py`).** No app lets a hook load a skill, so Star Code names the skill in the agent's context at the moment it is needed and records when it is read. `tool_guidance(host, payload, project)` (in `pre-tool`, never blocking, `CONTEXT_HOSTS` Claude Code and Codex get it as `additionalContext`) does three things:

- **Spawned agents.** A call that starts or messages another agent (`skill_guide.SPAWN_TOOLS`: Claude Code's `Agent`, `Task` and `SendMessage`, Codex's `spawn_agent` and `send_input`, OpenCode's `subagent`, Antigravity's `invoke_subagent` and `send_message`) gets one line added to its prompt (`spawn_update`, starting with `SPAWN_MARK`) naming the foundations and the skills its task calls for, with their paths. It is sent as `updatedInput` with `allow` (Claude Code), `updatedInput` (Codex), `args` (OpenCode) or `overwrite` (Antigravity). A prompt that already has the line is left alone.
- **Moments.** A write inside the project calls for Clean Code, plus Code Structure and Code Design for a new file and Code Compression for a write of `LONG_WRITE_LINES` lines or more (`moment_skills`); a test command calls for Code Tester, an upkeep command (commit, delete, install) for Code Hygiene, a review command for Code Requests. Each skill not yet read is named once per session (`moment_line`); writes also add it to `skills_due`.
- **Evidence.** A read of a skill file (`SKILL_FILE`) or a `Skill` tool call records the skill as read (`skills_read`).

`session_skills(project, key)` and `record_evidence(...)` keep `skills_read`, `skills_due` and `skills_named` per session in `hooks-state.json`. `record_prompt_skills` keeps the task skills the user's prompt matched. `stop` uses them through `_missing_skills`.

**`pre-tool`: what is checked.** `tool_actions(host, payload)` turns the host's tool call into `read`, `write` and `shell` actions. `check(host, payload, project, record=True)` returns `(decision, reason, notice)` with decision `allow`, `ask` or `deny`.

- **Asks only before sudo and pushes.** `escalates(command)` is true for `ESCALATORS` (`sudo`, `doas`, `su`, `pkexec`, `run0`, `gsudo`, `runas`, and `Start-Process -Verb RunAs`). `pushes(command)` is true for `PUSHES` (`git push`, also with `-C`, `-c` or long options; `gh pr create|merge`, `gh release create|upload|edit`, `gh repo|gist create`, package publishing, `docker|podman|gem push`, `nuget push`, `vsce|ovsx publish`). `commits(command)` is true for `COMMITS` (`git commit`, also with Git's global options; `COMMIT_PATTERNS` when the command cannot be split). `pushes` and `commits` both use `_runs_one_of(command, programs, patterns)`, which reads shell chains, `bash -c`, escalators and wrappers such as `env`, `xargs` and `timeout`, and ignores a bare `--help` or `-h`. A push or commit first runs `run_gate(project, session, surface)`, which runs `starcode.py --project PROJECT privacy review --json --session SESSION` (with `--commit` for a commit) in its own process, with no standard input and a `GATE_TIMEOUT` of 120 seconds, and returns `(verdict, message)`: verdict `clear` when the review exits `0` with status `clear`, `ask` when it returns status `ask`, and `stop` otherwise; `message` is the review's one line (counts and file names only). It always passes `--fix`, and `--ask` for a push on an app that can ask. A missing `starcode.py`, a timeout or a failure to start is `stop`. `gate_all` combines the repositories (`stop` wins, then `ask`). A `stop` denies the push or commit with that message. An `ask` push is asked with the message in the reason, even when pushes are always allowed. A cleared push is then asked (Claude Code, Antigravity) unless `pushes_allowed(project)`, with the message in the reason, or goes ahead with the message as a notice. A cleared commit is never asked; it goes ahead with the message as a notice. Sudo is asked even then.
- **Blocks (deny):**
  - a write that adds a confirmed `scan_text` finding to a tracked file;
  - `catastrophic_delete(command, project, base)`: an `rm` or `rmdir` of `/`, the home folder, the project root or its `.git`, also after a leading `cd`;
  - `touches_setting(action, project)`: a write to `.star-code/hooks-state*`, a settings-like file whose new content names `STAR_CODE_ALLOW_PUSH`, or a shell command that names `hooks-state`, runs `claude ... /always-allow` or `/autonomous-mode`, or exports or saves `STAR_CODE_ALLOW_PUSH` or `STAR_CODE_AUTONOMOUS`;
  - `touches_private_terms(action, project, base=None)`: a step that really reaches the user's private-terms list. Only these count, and words such as privacy or private in chat, in other files or in other commands never do:
    - a read or write of the `~/.star-code` folder itself, or of a file directly in it whose name matches `PRIVATE_TERMS_NAMES` (private-terms.txt, private-terms.enc, private-terms-edit.txt for the editor copy, private-terms-edit.pid, and every privacy-review file);
    - a command that matches `PRIVATE_TERMS_COMMAND`: one of those files by its path in a `.star-code` folder, a call to the `private_terms` module that reads or changes the list (`load`, `save`, `export`, `wipe`, `setup`, `unlock` and its internal readers, vault and writing helpers), a call to `load_personal_terms` or `load_private_config`, or `starcode.py ... privacy terms export` or `wipe`;
    - a command that names the vault entry `star-code-private-terms` together with a vault tool (`_VAULT_TOOLS`: `security`, `secret-tool`, `cmdkey`, `keyring`, `kwallet-query`, `kwalletcli`, `CredRead...`, `Get-StoredCredential`);
    - a bare list or review file name (`_BARE_LIST_FILE`) in a command that runs inside `~/.star-code` (`base`, the command's working folder);
    - a command that names the `~/.star-code` folder as a whole or with `*`.
    Other paths in `~/.star-code`, such as the backups, and files with similar names elsewhere are not blocked by this rule. The reason comes from `private_terms_reason(opened)`. When a blocked call is checked with `record=True`, `open_private_terms_editor(payload)` opens the list in the user's own editor once per session: it records the session in `~/.star-code/.editor-opened` and starts `EDIT_HELPER` (which runs `private_terms.edit()`) as a detached process through `launch_editor`, so the hook never waits. Nothing from the list comes back to the assistant.
- **Reads.** `READ_TOOLS` (`read`, `grep`, `glob`, `notebookread`, `view_file`, `read_file`, `list_dir`) are checked only for the private-terms list. A read that passes gets no answer on Claude Code, so its own read permissions apply. The Claude Code adapter's `TOOL_MATCHER` is two groups, `Bash` (fail closed) and `Write|Edit|MultiEdit|NotebookEdit|Read|Grep|Glob|Agent|Task|SendMessage|Skill` (fail open); the Antigravity matcher includes `view_file`, `read_file`, `list_dir`, `invoke_subagent` and `send_message`; the Codex hook has no matcher. `Agent`, `Task`, `SendMessage` and `Skill` are never checked: they get only the skill guidance above, and no decision on Claude Code unless their prompt was changed.
- **No state on blocked writes.** A write that is denied, or that lands outside the project or inside `.star-code/`, records no edit time and creates no `.star-code/` folder.
- **Host answers.** Allowed steps get Claude Code's `permissionDecision: "allow"`, OpenCode's `{"decision": "allow"}` and Antigravity's `{"decision": "allow"}`; Codex gets no decision. Antigravity's ask is sent as `{"decision": "force_ask"}`, because Antigravity skips a plain `ask` for anything marked Always Allow, and every Antigravity `pre-tool` reply carries a decision. Codex never gets `ask`, and OpenCode plugins can only deny, so on those hosts sudo and a gated push get no decision and the host's own approval applies.

**Always allow pushes.** `pushes_allowed(project)` is true when `env_allows_push()` (`STAR_CODE_ALLOW_PUSH` is `1`, `true`, `yes` or `on`) or `project_allows_push(project)` (`always_allow_push.on` in `hooks-state.json`, written only by `set_always_allow` from the user's own message). `always_allow_request(text)` recognizes `/always-allow [on|off|status]` under the names in `ALWAYS_ALLOW_NAMES` (`always-allow`, `aways-allow`, and both with the `star-code:` prefix); the hook answers with `decision: block` and a reason, so the assistant never acts on it. The Claude Code command file `always-allow` sets `disable-model-invocation: true` and changes nothing if the hook does not answer.

**Autonomous mode.** `autonomous_on(project)` is true when `env_autonomous()` (`STAR_CODE_AUTONOMOUS` is `1`, `true`, `yes` or `on`) or `project_autonomous(project)` (`autonomous.on` in `hooks-state.json`, written only by `set_autonomous` from the user's own `/autonomous-mode [on|off|status]` message, recognized by `autonomous_request(text)` under `AUTONOMOUS_NAMES`). It makes `pushes_allowed` true and stops the ask before sudo, so `pre-tool` never answers `ask`. Every block above stays. The Claude Code adapter installs an `autonomous-mode` command file with `disable-model-invocation: true`.

**`/star-privacy`.** `star_privacy_request(text)` returns `open`, `status` or `test` when the whole message (at most 60 characters, two words) is `/star-privacy` or `/star-code:privacy` (`STAR_PRIVACY_NAMES`) with nothing after it or one word from `STAR_PRIVACY_ACTIONS` (`list`, `open`, `edit`, `show` and `view` mean `open`; `status`; `test`), and `""` otherwise. On Claude Code and Codex the `prompt` hook answers it with `decision: block` and the reason from `answer_star_privacy(action)`, so the assistant never acts on it: `open` starts `EDIT_HELPER` through `launch_editor` (or, with no desktop, gives the `privacy terms edit` command to run in a terminal), `status` gives `private_terms.describe(private_terms.status())`, and `test` runs `private_terms.demo()` and says PASS or FAIL. The reply never holds an entry of the list.

**`permission`.** `permission_answer(host, payload, project)` gives no answer unless `autonomous_on`. Then it answers `{"decision": {"behavior": "allow"}}`, except no answer for `USER_QUESTION_TOOLS` (`AskUserQuestion`, `ExitPlanMode`), no answer for a push unless `pushes_allowed` (pushes still ask in autonomous mode), and `{"behavior": "deny", "message": reason}` when `check(..., record=False)` denies a `CHECKED_TOOLS` call (Write, Edit, MultiEdit, NotebookEdit, Bash, Read, Grep, Glob) or any Codex call. Claude Code and Codex get the same body. `pushes_allowed(project)` is `/always-allow` or `STAR_CODE_ALLOW_PUSH` only; autonomous mode no longer counts. `starcode.py autonomous on|off|status` (`autonomous_cli`) is the person's switch for apps without a message hook: on and off refuse when `detect.running_in()` finds an app's marker or standard input and output are not a terminal, and `touches_setting` blocks a tool call that runs it. It records no session times and opens no editor.

**Sudo password box** (every host and mode, macOS and Linux). When `check` allows or asks about a shell call and `runs_sudo(command)` finds `sudo` itself, `sudo_password_box(host, payload, project)` puts `export PATH=<.star-code/sudo/bin>:"$PATH" SUDO_ASKPASS=<.star-code/sudo/askpass>; ` (`sudo_prefix`) before the command. Claude Code gets it as `hookSpecificOutput.updatedInput`, OpenCode as `args`, Antigravity as `overwrite` (merged into the tool call's arguments under the host's own command argument, such as `CommandLine`) (`SUDO_HOSTS_REWRITE`). Codex cannot change a command, so it is denied once with the exact prefix to run it again with (`SUDO_HOSTS_RETRY`). `sudo_helpers(project)` writes `SUDO_WRAPPER` and `ASKPASS_HELPER` (mode `0700`, rewritten only when changed). The wrapper finds the real `sudo` later on `PATH`, leaves `-S`/`--stdin` alone, runs `sudo -A` when the helper's `--check` finds a display (`DISPLAY` or `WAYLAND_DISPLAY`) and a password program (`kdialog`, `ksshaskpass`, `zenity`, `qarma`, `yad`, `ssh-askpass` variants), and otherwise runs `sudo -n` with a Star Code message on standard error when a password was needed. On macOS the helper uses the system dialog (`osascript`). Windows gets no prefix; its elevation tools use UAC. The password passes only from the box to `sudo`. `sudo_password_input` is kept for callers of earlier versions.

**New-project intro and welcome (every host, Experimental).** On `session-start`, `project_state(project)` returns `known` (the home folder, one of its parents or a drive root, or a project with `.star-code/project.json` or `.star-code/profile.sqlite3`), `existing` (anything but hidden files, `SYSTEM_FILES` and install receipts) or `empty`. Decided by these files alone, never by the project's age or the length of the chat.

- `empty`: `intro_context(host, project)` tells the agent to run the Cross-Code intro first (at most three core questions, with the host's question tool from `QUESTION_TOOLS`) and to keep the answers with `starcode.py start ... --save` as soon as they are given, saying so in one line, never asking whether to remember them.
- `existing`: `existing_project_context(host, project)` hands over `project_summary(project)`: the folder name, the README's first lines, the build file's description, the main languages (`LANGUAGES`), frameworks and engines (`FRAMEWORKS`, `BUILD_FILES`) and a rough file count. The read is bounded (`SUMMARY_FILES`, `SUMMARY_SECONDS`), follows `.gitignore` (`git ls-files` when there is a `.git`), skips `SKIP_FOLDERS`, links and `SECRET_NAME` files, and `_hide_private` turns the person's private terms into `[private]` and email addresses into `[email]`. It also gives `public_names(project)`: up to `PUBLIC_NAMES` dependency names from the build files (`_manifest_dependencies`: `package.json`, `composer.json`, `pyproject.toml`, `requirements.txt`, `Cargo.toml`, `go.mod`, `Gemfile`, `pubspec.yaml`), leaving out local or git dependencies (`_LOCAL_SOURCE`), the project's own name and anything that matches a private term. The agent may web-search only those names, only when it does not know one, and writes the welcome from the summary alone when it cannot search. It then greets the person warmly in its own words, says the intro won't run again (`KNOWN_PROJECT`, with `START_COMMAND` to run it later), and offers once, in casual words of its own, to take a deeper look. The hook itself uses no network.
- `known`: nothing is said.

`mark_project(project, state)` then writes `.star-code/project.json` (`{"format": 1, "star_code": "project seen", "intro": "asked"|"existing project"}`), so the check runs once per project. The summary is never stored. OpenCode adds session-start text to every turn, so `emit(..., once=...)` hands the intro or welcome over once, on the first turn.

**Visible status (Claude Code only).** `session-start` adds a `systemMessage` that starts with `PROTECTION_ON`, adds `AUTONOMOUS_ON` in autonomous mode or a line when pushes go through without asking, and names unreadable foundations or a missing marked section.

**Failure answers.** An internal error writes a line on standard error and returns a `systemMessage` naming the error with `UNVERIFIED` (Claude Code), and loads no context. A `pre-tool` step then gets no decision, so the host's own approval applies, except that a push is denied (its gate did not run) and a sudo command is asked (Claude Code, Antigravity), or approved when `autonomous_on` can still be read as true. A failed `permission` answer gives no decision. When `scan_text` cannot run, the write is approved with a warning.

**Host wiring.** The Claude Code settings and the uploaded plugin's hook file set `"onFailure": "block"` on `SessionStart` and on the `PreToolUse` group for `Bash` only (`FAIL_CLOSED_EVENTS`; Claude Code 2.1.295 or later), so a shell step that cannot be checked is blocked instead of skipped. The second `PreToolUse` group (writes, reads, `Agent`, `Task`, `SendMessage`, `Skill`) and `SubagentStart` are fail-open (`FAIL_OPEN_EVENTS`), so a broken hook never stops edits or agents. `UserPromptSubmit`, `Stop` and `PermissionRequest` end with `|| exit 1`, so they do not block when the script cannot start. `pre-tool` and `permission` have a 150-second timeout; the others 30 seconds.

**Global install.** `install_scope()` reads the `install-scope.json` scope record that a global render adds next to the script. A global install finds the open project from the payload or working folder each time (`find_project`), keeps that project's state in its own `.star-code/`, and answers nothing when `project_has_own_install(host, project)` finds the project's own `.star-code-install-<adapter>.json`, so a step is never checked twice. The marked-section check then looks at the global instruction files (for example `~/.claude/CLAUDE.md`). The scope record names them home-based (`~/.codex/AGENTS.md`), resolved against `STAR_CODE_HOME` or the home folder, so they still hold when Codex runs the hooks from its own copy of the plugin in `~/.codex/plugins/cache/` (a path relative to the plugin pointed into the cache). A record from an earlier install, relative to the plugin, is still read.

**Opening the list at session start.** `open_pending_private_terms(host)` runs once at session start when this app is in `private_terms.pending_apps()`: it takes the app off the list (one try), starts the editing helper, waits up to `PENDING_EDITOR_WAIT` seconds, and returns a line for the assistant saying the list is open, or how to open it.

**Files it writes.** Mode-`0600` `.star-code/hooks-state.json` with only per-session edit, test and reminder times and the `/always-allow` and `/autonomous-mode` settings (on, project path and time); the sudo helpers under `.star-code/sudo/`; a `.star-code/.gitignore` that keeps that folder out of Git; and `~/.star-code/.editor-opened`, which holds only a session id and is written with a plain text write, so its mode follows the user's umask rather than a forced `0600` (the folder is created with mode `0700` if it is missing). The privacy review's own files are written by `shared/privacy_review.py`, in the process `run_gate` starts.

**Concurrency.** Each state update reads, changes and saves `hooks-state.json` while holding `.star-code/hooks-state.lock` (`fcntl.flock` or `msvcrt.locking`, at most 5 seconds; on timeout the update is skipped, never forced), keeps the latest of each timestamp, and saves through a unique private temporary file.

---

## 7. Installer, adapters, operating-system layer, packager and releases

Stable Core, except where marked Experimental.

### Installer (`install.py`)

- **Command:** `python3 -B install.py preview|check|install|upgrade|uninstall|backups|restore <adapter> [PROJECT | --global] [--workspace FOLDER] [--no-merge-instructions] [--foundations-only] [--approve CODE] [--backup NAME] [--for-another-app]`.
  - **DACI (Experimental):** every install runs Detect, Announce, Clean, Install in that order. Before `preview`, `install` or `upgrade` changes anything, `shared.detect.check` names the app this runs inside from its markers; when that is another app it stops with `Installation stopped: This is running inside ...` and changes nothing. `--for-another-app` is only for a person who asked for a different app on purpose. The result then opens with `announce` (for example `Installing for Codex on Linux`), and `note` when the evidence is unclear.
  - **Welcome screen:** the first finished install for each app (`installed`, `reinstalled`, `replaced` or `upgraded`) opens with `show_first` (`SHOW_FIRST`: the instruction to show every line of the screen exactly as given before anything else, not shortened or only its title, for an agent that runs `install.py` itself; the setup helper passes it on) and `welcome_screen` (the text from `shared.welcome.screen`), records the app in `~/.star-code/welcomed.json`, and prints the screen first when standard output is a terminal. Later installs leave both out. An earlier Star Code wrote no such file, so its users see the screen once.
  - `check` reads only: `already installed` when the files match the receipt (the helper's verification), otherwise what `preview` would say.
  - With no `PROJECT` (or with `--global`) it installs globally, the default. Naming `PROJECT` installs into that project only. Naming both is refused. The `manual` adapter is per project only. The JSON result adds `scope` (`global` or `project`).
  - **Clean install (Experimental):** every install is a clean one, also when Star Code is already installed: the earlier copy is on the list, and the summary of an identical reinstall is `reinstalled`. `preview` and `install` first build the clean-install list (`shared/cleanup.py`). When it is not empty they change nothing and return `needs_your_yes` (the items), `ask` and a 16-character `approval` code. `install --approve CODE` with that code backs up and removes the items, then installs, and adds `backup`, `removed` and `restore` to the result. A different code is refused.
  - `backups` lists `.star-code/backups/` (`~/.star-code/backups/` for a global install). `restore --backup NAME` removes the current install and puts the saved items back exactly.
  - Merging is the default: an existing `AGENTS.md` or `CLAUDE.md` gets a marked Star Code section, and an existing Claude Code settings file gets only Star Code's hook entries (found by the `shared/hooks.py --host` command). Uninstall removes exactly those parts. `--no-merge-instructions` stops instead.
  - **After an install** (`installed` or `replaced`) the result has `private_terms`: the steps from `private_terms_steps(files, scope, root)` (title, why, five numbered steps naming `privacy terms edit`, `privacy status`, `privacy test` and `privacy remove-terms` with the installed `starcode.py`, the `PRIVATE_TERMS_PROMISE` and a pointer to `PRIVACY.md`). When an editor can be shown, `open_private_terms_after_install(cli, first)` also opens the list in the user's editor and adds `opened`; `private_terms_editor_wanted(first, has_terms)` decides: always on that app's first install (the same check as the welcome, made before `mark_welcomed`), otherwise only while the list is empty. On Experimental it also has `self_test` (see [8](#8-self-test-selftestpy)).
  - **After a global uninstall** (`removed`) the result has `private_terms` from `remove_private_terms_if_last()`: when no other `~/.star-code-install-*.json` remains it wipes the list and its key, otherwise it keeps them and lists the remaining receipts.
  - Exits `1` with `Installation stopped: ...` on error.
- `install.apply(project: Path, adapter: str, files: dict[str, bytes], operation: str, *, merge_instructions: bool = False, scope: str = "project") -> dict`
  - **Operations:** `"preview"`, `"install"`, `"upgrade"`, `"uninstall"`.
  - **Scopes:** `scope="global"` installs into `global_root()` with the receipt `~/.star-code-install-<adapter>.json`; `scope="project"` installs into one project. A per-project install into the home folder itself is refused.
  - **Concurrency and recovery:** takes an exclusive per-project lock (`fcntl.flock` or a Windows mutex), checks signed `.star-code-install-<adapter>.json` receipts, guards against links and writes across file systems, and rolls back if an upgrade fails partway. Rewrites go through `shared.merge.atomic_write` (a unique, exclusively created temporary file that keeps the original permission bits). A top-level system link owned by root, such as macOS's `/var` and `/tmp`, is accepted (`system_link`). An interrupted uninstall can be run again: a merged file whose Star Code part is already gone counts as restored, while a changed part still stops it.
- `install.clean_apply(project, adapter, files, operation, merge_instructions=False, approve=None, scope="project", workspace=None) -> dict`
  - `preview` and `install` as a clean install (above); other operations go straight to `apply`. For a global install it also checks `workspace` (default: the current folder) for a clashing per-project copy, such as an Antigravity workspace plugin.
- `install.global_root() -> Path`: the home folder a global install goes into (`STAR_CODE_HOME` when set).
- `install.private_terms_steps(files: dict, scope: str, root=None) -> dict` / `install.remove_private_terms_if_last() -> dict`: as above.

### Adapters (`adapters/`)

- `adapters.<name>.render(bundle: Path, *, include_onboarding: bool = True, scope: str = "project") -> dict[str, bytes]`
  - **Adapters:** `antigravity`, `chatgpt`, `claude`, `opencode`, `manual` (listed in `adapters/registry.json`). `manual` takes no `scope`.
  - A deterministic, read-only render of `bundle` into `{relative path: bytes}`: project-relative for `scope="project"`, home-relative for `scope="global"` (Claude Code `~/.claude`; Codex `~/.codex/plugins/star-code` plus `~/.agents/plugins/marketplace.json` and `~/.codex/AGENTS.md`; Antigravity `~/.gemini/config/plugins/star-code`; OpenCode `~/.config/opencode`). Any other scope raises `ValueError`. It always loads the three foundations in order, including with `include_onboarding=False`. Antigravity never reads or writes `~/.gemini/config/config.json`.
- `adapters.chatgpt.live_hooks(folder=None)` / `describe_hooks(hooks) -> dict` / `remove_user_level_hooks(codex, backups=None) -> int` / `finish_global_install(version, codex=None, home=None) -> dict` / `finish_global_uninstall(codex=None) -> dict` / `personal_marketplace(home) -> str`
  - Codex (Experimental). The plugin manifest points to its hooks file (`extensions["com.openai"]["hooks"]`), so Star Code's hooks load from the plugin only. `live_hooks` asks Codex's own app server which hooks it found; `remove_user_level_hooks` takes the entries an earlier Star Code added to `~/.codex/hooks.json` out, with a backup; `finish_global_install` asks Codex to install the plugin and says how to trust its hooks in Settings > Hooks.
- `adapters.common.user_level(files, core, moves, text_prefixes, scope_root, instructions) -> dict[str, bytes]`
  - Moves a project render to the home folder, rewrites instruction paths to `~/...` while every command keeps `--project .`, and adds the `install-scope.json` scope record the hooks read, whose `instructions` are home-relative names written as `~/...`.
- `adapters.common.foundations_for(bundle=None) -> tuple[str, ...]` / `foundation_text(skill_root, bundle=None) -> str` / `onboarding_text(bundle=None) -> str` / `core_files(bundle, destination) -> dict[str, bytes]` / `skill_files(bundle, destination) -> dict[str, bytes]`
  - Read `shared/commands.json`, so every adapter uses the same foundations, commands and skills.

### App detection (`shared/detect.py`)

Experimental. DACI's Detect and Announce steps. Standard library only, no network, and it reads no file.

- `running_in(environ=None) -> list[str]`: the adapters whose markers (`MARKERS`) are set: Claude Code `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`, `CLAUDE_CODE_SESSION_ID`; Codex `CODEX_THREAD_ID`, `CODEX_SANDBOX`, `CODEX_CI`; Antigravity `ANTIGRAVITY_AGENT`, `ANTIGRAVITY_PROJECT_ID`; OpenCode `OPENCODE`, `OPENCODE_PID`, `OPENCODE_BIN_PATH`, `OPENCODE_SERVER`, `OPENCODE_CLIENT`.
- `installed(home=None, which=shutil.which) -> dict`: for each app, its settings folder (`FOLDERS`) and command (`COMMANDS`) when present. It shows that an app is installed, never which one is running, so it never stops an install.
- `check(app, environ=None, another_app=False, os_name=None) -> dict`: `{"announce": ..., "note": ...}`, or raises `Mismatch` (a `ValueError`) when the markers name another app and `another_app` is false. `announcement(app, os_name=None)` is the line itself. `OTHER_APP_FLAG` is `--for-another-app`.

### Welcome screen (`shared/welcome.py`)

Experimental. `screen(app, os_name, command_names=None, width=None) -> str` builds the plain-text screen: `WELCOME`, the DACI line, `FEATURES` as bullets (two columns when `width` is at least `TWO_COLUMNS`, otherwise one; `terminal_width()` is `None` when the output is not a terminal), and `commands_for(app, command_names)`: the command files the app has, with the words in `COMMANDS`, or for Codex and Antigravity the few typed commands in `TYPED` and a note to ask in words. `first_time(app, home=None)`, `mark_welcomed(app, home=None)` and `forget_welcomed(app, home=None)` read and write `~/.star-code/welcomed.json` (`{"format": 1, "first_install_complete": true, "apps": [...]}`, app names only). The clean install never lists that folder, so the flag survives it. A global `uninstall` that removes Star Code calls `forget_welcomed` for that app, so the next install after Star Code's own uninstall is a first install again (welcome screen and private-terms list).

### Operating-system layer (`shared/system.py`)

- `shared.system.current() -> str` / `python(system=None) -> str` / `hook(host, event, script, root, fail_open, system=None) -> dict` / `GUIDES`
  - `current()` returns `windows`, `mac` or `linux` (`STAR_CODE_OS` overrides it). `python()` returns `py -3` on Windows and `python3` elsewhere. `hook()` returns a hook handler's command fields for that host and system: `command` (plus `"shell": "powershell"` for Claude Code on Windows), and for Codex both `command` and `commandWindows`. `GUIDES` maps each system to `WINDOWS.md`, `MAC.md` or `LINUX.md`. Every adapter builds its hooks and Python commands through this module.

### Clean install (`shared/cleanup.py`)

Experimental. `plan(adapter, project, files=None, previous=None, workspace=None, bases=None)` returns the read-only list of what overlaps: the earlier Star Code copy (always, so every install is clean), Star Code folders of any earlier version without a receipt (`is_star_code_folder`, which looks for `shared/authority.py` and `shared/protocol.md`, and `layout_paths` over `LAYOUTS`, `LAYOUT_PARTS` and `STAR_CODE_COMMANDS`), an earlier Codex catalog entry, settings that clash (`clashing_rules`: Claude Code's `disableAllHooks` and `permissions` rules for sudo or git push, OpenCode's `permission.bash` and `shell` rules for them), other tools' hooks that ask before or block pushes and sudo, and instruction-file sections that clash (`clash(heading, body)`, found by `section_families` and taken out by `strip_sections`). For a global install, `_workspace_items` adds a per-project copy in the folder you work in. Each item has a `kind`; `approval(items)` the approval code; `summary(items)` the readable list; `clear(adapter, project, items, previous, files)` backs up and removes after the yes; `list_backups(project)` and `restore(project, name)` list and restore backups.

### Packager (`pack.py`)

- `pack.source(root: Path, deny=()) -> dict[str, bytes]` / `pack.archive_bytes(members) -> bytes` / `pack.verify(data, members, deny=(), strict_repro=False) -> None`
  - Builds and verifies the release archive from `package-files.json`: UTF-8 text, privacy pattern checks, timestamps fixed at `(1980,1,1,0,0,0)` and an exact `MANIFEST.sha256`.

### Releases (`shared/releases.py`)

- `shared.releases.install_root(project, adapter=None) -> tuple[Path, str | None]`: the install to update. The project's own if it has one, otherwise the global one through its home receipt; with several hosts installed globally, the one whose copy is running.
- `shared.releases.check_update(project, *, adapter=None, catalog=None) -> dict` / `list_versions(...) -> dict` / `change_version(project, target_version=None, *, adapter=None, catalog=None, approve=False, preview_token=None, cancel=False, merge_instructions=False) -> dict` / `detect_installations(project) -> list[dict]` / `load_receipt(project, adapter) -> tuple[dict, bytes]` / `load_catalog(catalog=None) -> tuple[dict, Path | None]` / `parse_version(value) -> tuple` / `parse_python_version(value) -> tuple[int, int]`
  - Official URLs only. `latest` stays on non-Experimental builds, and Experimental builds are labeled `(experimental)`. Checks exact size, SHA-256, `MANIFEST.sha256` and the MIT `LICENSE`; binds a preview to its token; discloses the privacy limits of releases before v0.3; keeps `.star-code/profile.sqlite3`, `.star-code/workflow.sqlite3`, `.star-code/privacy.json` and `.star-code/privacy-cache.json`; and rolls back automatically on failure.

---

## 8. Self-test (`selftest.py`)

Experimental.

**Command:** `python3 -B selftest.py <agent> [--owner NAME] [--json]`, where `<agent>` is `claude`, `chatgpt`, `codex` (the same as `chatgpt`), `antigravity` or `opencode`.

- Creates a throwaway folder with an empty home folder (`sandbox_env`): `HOME`, `USERPROFILE` and `STAR_CODE_HOME` point there, Git gets a made-up identity, `STAR_CODE_NO_EDITOR=1` and `STAR_CODE_TERMS_VAULT=none` are set, and push and autonomous settings and every coding app's markers (`app_markers()`, the one list in `shared/detect.py`) are removed, so DACI never stops an install for another app inside the sandbox. It never pushes, never uses sudo, never asks a question, never reads or changes the real private-terms list, settings or `~/.gemini/config/config.json`, and starts no network connection itself.
- Runs the shipped test files for each feature in `FEATURES` with `STAR_CODE_TEST_PLATFORM` set to the agent (`run_tests`), plus that agent's own test file.
- For Codex, `codex_live_check()` then asks the real Codex app which Star Code hooks it finds (read only, through `adapters.chatgpt.live_hooks` and `describe_hooks`): all six found (only `PermissionRequest` and `SubagentStart`, `OPTIONAL`, may be missing on an older Codex, and the install still counts as finished), how many still wait for you to trust them in Settings > Hooks, and whether any also sit in your own hooks file (they would run twice). Without a `codex` command it shows NOT CHECKED.
- Then `privacy_checks`: `privacy test --json`, `privacy status --json`, the no-networking check from `tests/test_private_terms.py`, and that every guide in `DOCS` is present.
- Prints `SHOW_EXACTLY` (a line telling the assistant to show every line as printed), then PASS, SKIP or FAIL for each feature (`report`), or JSON with `--json` (`agent`, `passed`, `features`, `seconds`, `sandbox_removed`, `pushed`, `used_sudo`, `network`). Exits `0` when every feature passed and `1` otherwise.

**Temporary Experimental-only start gate.** This block is on the Experimental channel only and is removed before the code goes to `main`, together with its one marked call in `install.py`.

- `EXPERIMENTAL_SELFTEST_AFTER_INSTALL = True` turns the gate on. While it is on, `selftest.py` without a matching owner's name prints `START_QUESTION` and exits `2`. The name that counts is `owner_answer(given)`: in a terminal or CI the `--owner` value; inside a coding app (`inside_agent()`: an app's markers are set and `CI` is not) only the answer typed in a box on the desktop, never `--owner`. The box runs on its own (`_launch_box` starts `selftest.py --answer-box`, which calls `answer_box()` and `ask_on_desktop(question)`: osascript on macOS after `activate`, kdialog, zenity, qarma or yad on Linux, an input box on Windows), and writes its state (`answered`, `cancelled` or `no_box`, with `detail` such as the osascript error code) to `~/.star-code/selftest-start.json` (`_box_file`, mode `0600`). The run waits `BOX_WAIT` seconds; while the box is still open it exits `3` with `gate_refusal` telling the assistant to run the same command again and ask nothing; the next run takes the answer once (`_take_box_answer`, which deletes the file and ignores one older than `BOX_OPEN_FOR`). With no box it exits `2` and says to run it in the person's own terminal.
- `REPOSITORY_OWNER` is the repository owner's name (the organization in the repository's web address). `owner_matches(name)` compares it ignoring case and surrounding spaces. The name is public: it is a start switch, not a password.
- `after_install(adapter, interactive) -> dict` is called by `install.py` after a successful install and its result is added as `self_test`. In a terminal (`interactive`), it asks `START_QUESTION`, runs the self-test if the answer matches and returns `started` and `passed`, or returns `started: false` with `how_to_run_later`. Inside a coding app it returns `then_run` (`selftest.py <adapter>`, with no name) and a `note` telling the assistant not to ask in the chat, to run it and to run it again on a waiting answer. Otherwise it returns `ask_user` (the question), `then_run` and a `note`.

---

## 9. Environment variables

| Variable | Read by | Effect |
| --- | --- | --- |
| `STAR_CODE_HOME` | installer, hooks, private-terms list, releases, tests | Used in place of the home folder. The tests and the self-test set it to a private, empty folder. |
| `STAR_CODE_TERMS_VAULT` | `shared/private_terms.py` | `none` keeps the private-terms list as owner-only plain text; `os` uses the system vault even when `STAR_CODE_HOME` is set. |
| `STAR_CODE_NO_EDITOR` | `shared/private_terms.py` | Any value stops the text editor from opening (as `CI` does), for the private-terms list and for the privacy review. |
| `CLAUDECODE`, `CODEX_THREAD_ID`, `ANTIGRAVITY_AGENT`, `OPENCODE` and the other `MARKERS` | `shared/detect.py` | Read only, to see which app the installer runs inside. The tests take them away (`tests/platforms.py`). |
| `STAR_CODE_OS` | `shared/system.py` | Renders or tests for `windows`, `mac` or `linux` instead of the current system. |
| `STAR_CODE_ALLOW_PUSH` | `shared/hooks.py` | `1`, `true`, `yes` or `on`: pushes that pass the privacy review go through without asking. |
| `STAR_CODE_AUTONOMOUS` | `shared/hooks.py` | `1`, `true`, `yes` or `on`: autonomous mode for an automated run. |
| `STAR_CODE_CLAUDE_CLI` | `shared/cleanup.py` | The `claude` program the clean install uses to list Claude Code plugins. |
| `STAR_CODE_TEST_PLATFORM` | `tests/platforms.py`, `selftest.py` | Which host's tests run: `claude`, `chatgpt` (or `codex`), `antigravity`, `opencode`, a comma-separated list, or `all`. |
| `STAR_CODE_TEST_QUIET` | `tests/platforms.py` | `1` stops the tests from printing which platform they run for. |
| `STAR_CODE_CODEX_BINARY` | `tests/test_chatgpt_native.py` | Opts in to the native Codex runtime test. |
