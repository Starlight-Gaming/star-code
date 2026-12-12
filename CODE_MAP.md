# Star Code Code Map (`0.4`)

## What this is

This map is for people who work on Star Code itself. It lists every file and module, says what each one is responsible for, shows where data is stored and what never leaves the computer, and names the test that checks each part. It describes the **Experimental** channel of version `0.4`.

For the commands and functions that callers use, see [`API_MAP.md`](API_MAP.md). For how privacy is handled, see [`PRIVACY.md`](PRIVACY.md). For which test covers each feature, see [`TEST-COVERAGE.md`](TEST-COVERAGE.md). Both maps are kept up to date with every change: a change that adds or removes a command, module, file or hook event updates these two files in the same change, and `tests/test_map_coverage.py` fails when something is missing.

## Contents

- [Terms used in this map](#terms-used-in-this-map)
- [Layers](#layers)
- [Files](#files)
  - [Root files](#root-files)
  - [Shared runtime](#shared-runtime-shared)
  - [Adapters](#adapters-adapters)
  - [Skills](#skills-skills)
  - [Tests](#tests-tests)
  - [Public site and release tools](#public-site-and-release-tools-docs-tools-github)
- [How the main parts work together](#how-the-main-parts-work-together)
- [Data, storage and network boundaries](#data-storage-and-network-boundaries)
- [Temporary Experimental-only parts](#temporary-experimental-only-parts)
- [Verification matrix](#verification-matrix)

---

## Terms used in this map

| Term | Meaning |
| --- | --- |
| Host | The coding agent Star Code runs inside: Claude Code, Codex (with the ChatGPT desktop app), Google Antigravity or OpenCode. |
| Adapter | A Python module in `adapters/` that turns the Star Code files into the layout one host expects. |
| Bundle | The Star Code source folder (this repository, or an unpacked release) that adapters read from. |
| Global install | One install in a host's own folders in the home folder, used in every project. This is the default. |
| Per-project install | An install into one project folder only. Optional. |
| Receipt | The `.star-code-install-<adapter>.json` file an install writes. It lists every file the install owns, so upgrade and uninstall change only those files. |
| Hook | A command the host runs at a set moment (session start, each message, before a tool call, at the end of a turn, at a permission prompt). Star Code's hooks all run `shared/hooks.py`. |
| Foundations | The three skills loaded on every request, in this order: `code-privacy`, `code-bounds`, `plain-english`. |
| Private-terms list | The user's own list of names, email addresses and other details that must never be published. It lives in the home folder, outside every project. |
| System vault | The operating system's password store: the macOS Keychain, Windows Credential Manager, or the Secret Service keyring on Linux (GNOME Keyring or KWallet). |
| Fail closed | When a check cannot run, the step it guards is stopped rather than let through. |

---

## Layers

Star Code uses only the Python 3.9+ standard library. It has no third-party runtime dependencies. It has seven layers:

1. **Skills (`skills/<skill-id>/`):** eleven Markdown playbooks, each with a `CHANGELOG.md` and optional `references/`. Three foundations are always loaded; eight specialists are loaded when a task needs them.
2. **Shared runtime (`shared/`):** the command and foundation list (`shared/commands.json`), the privacy scanner (`shared/privacy.py`), the private-terms list (`shared/private_terms.py`), the privacy review before a commit or push (`shared/privacy_review.py`) and its exact fixes (`shared/privacy_fix.py`), the hook engine (`shared/hooks.py`) and its skill guidance (`shared/skill_guide.py`), the workflow journal (`shared/workflow.py`, `shared/authority.py`, `shared/evidence.py`), the efficiency tools (`shared/efficiency.py`), recoverable removal (`shared/hygiene.py`), the clean install (`shared/cleanup.py`), the operating-system layer (`shared/system.py`), file merging (`shared/merge.py`), release handling (`shared/releases.py`) and JSON schemas.
3. **Command line, installer, packager and self-test (`starcode.py`, `install.py`, `pack.py`, `selftest.py`):** the project command line, the receipt-based installer (global by default, per project as an option), the release ZIP builder and verifier, and the per-host self-test.
4. **Adapters (`adapters/`):** read-only renderers for Google Antigravity, Claude Code (and the Claude desktop upload), Codex and the ChatGPT desktop app, OpenCode, and a manual Markdown import.
5. **Operating systems:** `shared/system.py` holds everything that differs between Windows, macOS and Linux. Each system has its own guide (`WINDOWS.md`, `MAC.md`, `LINUX.md`).
6. **Public site and release tools (`docs/`, `tools/`, `.github/`):** the static GitHub Pages site, the in-browser source reader, the release catalog, the setup helper, the three-channel site staging tool, the public audit and the offline kit builder.
7. **Tests (`tests/`):** offline tests that use temporary folders and made-up data only, grouped so one host's tests can run on their own (`tests/run.py`, `tests/platforms.py`).

---

## Files

### Root files

| File | Responsibility | Main symbols |
| --- | --- | --- |
| `starcode.py` | The project command line: onboarding, profile, the person's own `autonomous on\|off\|status` switch, `/starcode-pass`, `context-digest`, `map-index`, `condense`, `trash`, explain, learn, privacy checks, the privacy review before a commit or push (`privacy review`) and the private-terms list, the workflow wrapper, audits, and release commands. | `FOUNDATIONS`, `main`, `parser_for`, `command_registry`, `onboarding`, `source_selection`, `explain`, `learn_challenge`, `run_privacy_cli`, `run_trash_cli`, `run_workflow_cli`, `run_release_cli`, `audit_instructions`, `audit_shortcuts` |
| `install.py` | The installer. Global by default (`global_root`, `--global`), or into one project. Runs the clean install with its one yes-or-no question (`clean_apply`), checks a workspace for a clashing copy (`--workspace`), upgrades with rollback, uninstalls, lists and restores backups, and guards against links (accepting the system's own top-level links, `system_link`). After an install it returns the steps to set up the private-terms list (`private_terms_steps`); after the last global uninstall it deletes that list (`remove_private_terms_if_last`). | `clean_apply`, `global_root`, `system_link`, `apply`, `inspect_plan`, `prepare_record`, `install_files`, `upgrade_files`, `remove_files`, `private_terms_steps`, `open_private_terms_after_install`, `private_terms_editor_wanted`, `remove_private_terms_if_last`, `PRIVATE_TERMS_PROMISE`, `SHOW_FIRST`, `main` |
| `pack.py` | Builds and verifies the release ZIP: a fixed file list, normalized timestamps, a manifest digest and a privacy check at build time. | `source`, `archive_bytes`, `verify`, `inspect_text`, `digest`, `main` |
| `selftest.py` | Per-host self-test. Runs the shipped tests grouped by feature in a throwaway home folder with fake data, then the privacy test, privacy status, the no-networking check and a check that the guides are present, and prints PASS or FAIL for each feature. Holds the temporary Experimental-only start gate (see [Temporary Experimental-only parts](#temporary-experimental-only-parts)). | `FEATURES`, `DOCS`, `sandbox_env`, `app_markers`, `run_tests`, `privacy_checks`, `selftest`, `report`, `main`; gate: `EXPERIMENTAL_SELFTEST_AFTER_INSTALL`, `REPOSITORY_OWNER`, `START_QUESTION`, `owner_matches`, `inside_agent`, `ask_on_desktop`, `owner_answer`, `after_install` |
| `plugin.json` | Package manifest (`name`, `version: "0.4"`, `license: "MIT"`). | — |
| `package-files.json` | Sorted list of the exact files packaged into `docs/star-code-beta.zip`. | — |
| `LICENSE` | MIT License, shipped in the bundle and in every adapter's output. | — |
| `README.md` | Overview and first steps. | — |
| `CHANGELOG.md` | Release history. | — |
| `CLAUDE-INSTALL.md`, `CHATGPT-INSTALL.md`, `ANTIGRAVITY-INSTALL.md`, `OPENCODE-INSTALL.md` | Install guides, one per host. | — |
| `AGENT-NOTES.md` | Research notes on how each coding app loads settings, instructions, skills, plugins and hooks, the markers the installer uses to tell the apps apart, what the clean install does with each, and open questions, each with its source. | — |
| `WINDOWS.md`, `MAC.md`, `LINUX.md` | Guides for each operating system (named in `shared/system.py` as `GUIDES`). | — |
| `HOOKS.md` | What each hook does on each host and how to turn hooks on. | — |
| `PRIVACY.md` | How Star Code handles private data, including the private-terms list. | — |
| `TEST-COVERAGE.md` | Every Star Code feature with the test that covers it, the apps it covers and where that test runs (sandbox, app markers or the live app), what no automated test reaches, and hands-on checklists for each app on macOS and on Linux with KDE. Updated in the same change as each feature, with the two maps. | — |
| `API_MAP.md`, `CODE_MAP.md` | The caller-facing API map and this code map. | — |
| `CODE_COMMENTS.md` | A record of notes that AI coding agents had left in source comments, moved out of the code. `tests/test_code_comments.py` fails if such notes appear in source comments again. | — |

### Shared runtime (`shared/`)

| File | Responsibility | Main symbols |
| --- | --- | --- |
| `shared/commands.json` | The version (`0.4`), the ordered `foundations` (`code-privacy`, `code-bounds`, `plain-english`) and 17 command routes (including `starcode-pass`; there are still 11 skills). Every adapter and the command line read it. | — |
| `shared/privacy.py` | Offline privacy scanner and redaction (its secret-assignment pattern accepts prefixed names such as `MYAPP_API_KEY` and quoted JSON/YAML keys), the optional incremental cache (`scan_files(..., incremental=True)`), Git identity, history, ref and trailer checks, archive and text scans, the fail-closed publication gate (which leaves out files Git ignores, reads history one commit at a time in pieces, and treats image names like `icon@2x` PNG files and service addresses as harmless), replacing private terms in project files with `[private]`, and the link to the private-terms list. Star Code's own public names (`PUBLIC_IDENTIFIERS`) are never flagged, and they outrank private terms: a list entry that matches part of one (for example inside the repository or site address) is not reported there and is never replaced there. The list itself is in `shared/private_terms.py`; the three functions below hand over to it. | `policy_digest`, `load_private_config`, `init_local_config`, `redact_value`, `scrub_text_for_condenser`, `contains_raw_sensitive`, `check_sensitive_filename`, `is_safe_noreply_email`, `is_service_email`, `is_synthetic_email`, `scan_text`, `scan_files`, `scan_staged`, `check_git_identity`, `scan_git`, `scan_archive`, `gate_publication`, `remove_terms_from_files`, `load_personal_terms`, `personal_terms_status`, `setup_personal_terms`; public names: `PUBLIC_IDENTIFIERS`, `_PUBLIC_RE`, `_mask_public`, `_term_in`, `_protect_public`, `_restore_public` |
| `shared/private_terms.py` | The user's private-terms list in `~/.star-code`, in one short module. Locks the list with a key kept in the system vault (macOS Keychain through the `security` tool, Windows Credential Manager through `ctypes`, Linux Secret Service through `secret-tool`), or keeps an owner-only plain-text file when no vault is available and says so. Locking uses only `hashlib` and `hmac`: an HMAC-SHA256 stream cipher for the text and a separate HMAC-SHA256 tag that is checked before anything is unlocked. Reads one term per line or a pasted JSON list; lines starting with `#` are skipped. Every file it writes starts with `HEADER`, notes that end in a marked line (TYPE YOUR TERMS BELOW THIS LINE), so the terms sit at the bottom of the file, right under it. Opens the list in the user's own text editor; the editor copy is locked again on each save and wiped when the editor closes or after an idle timeout. The same list holds the user's exceptions, lines starting `except path:` or `except term:` that the privacy review never flags (`split` separates them, `load` returns the terms only, `load_entries` both). Reports where the list is, whether it is locked and how many entries and exceptions it has, never the entries (`describe` turns that into one plain sentence, used by `/star-privacy status`). Imports no networking code. | `folder`, `locked_file`, `plain_file`, `editor_copy`, `vault_kind`, `lock`, `unlock`, `parse`, `load`, `load_entries`, `split`, `exceptions`, `add_exceptions`, `exception_line`, `EXCEPTION_LINE`, `save`, `status`, `describe`, `setup`, `export`, `wipe`, `edit`, `editor_command`, `wait_for_editor`, `clear_editor_status`, `editor_status_file`, `pending_apps`, `set_pending`, `pending_file`, `demo`, `HEADER`, `VAULT_SERVICE`, `VAULT_NAMES`, `WAITING_EDITORS` |
| `shared/privacy_review.py` | The privacy review at the two moments something leaves the user's hands: a commit (the staged changes) and a push (everything the push would publish; for a git push whose repository the hooks worked out, `git_push=True`, only the commits the remote lacks, never files that were not committed), never on chat text. Runs the publication gate, skips content that is not the user's own work (dependency and vendor folders in `DEPENDENCY_FOLDERS`, lock files in `LOCK_FILES`, Git submodules and Git-ignored files), and says "Privacy check: nothing found." when nothing is left. Otherwise it writes one owner-only list into `~/.star-code` and opens it in the user's own text editor through a detached helper, where the user marks each item keep, allow (this session only) or never (keep it out and add it to the private-terms list). Secrets (`ALWAYS_KEPT_OUT`) are never put to the user and always block. Choices are kept per session as fingerprints only, so an item is never asked about twice. On a terminal with no desktop it asks the same questions there instead. It never flags what the user's exceptions name (`path_excepted`, `term_excepted`; an item marked `except`, or an `except path:` line typed in the list, adds one), and lets one commit or push go anyway with exactly the items the user saw, when they change `push anyway: no` to yes in the list or run `privacy override` in their own terminal (`set_override`, `override_last`); secrets block either way. The coding agent gets counts and file names only, never an item. Imports no networking code. | `run`, `collect`, `item_key`, `finding_path`, `not_your_own_work`, `path_excepted`, `term_excepted`, `load_exceptions`, `set_override`, `override_last`, `wants_anyway`, `path_lines`, `result_base`, `render`, `read_choices`, `apply`, `summary`, `watch`, `ask_in_terminal`, `load_state`, `save_state`, `review_open`, `review_file`, `folder`; constants: `KEEP`, `ALLOW`, `NEVER`, `EXCEPT`, `ANYWAY_LINE`, `PATH_LINE`, `ANYWAY_HINT`, `ALWAYS_KEPT_OUT`, `NOT_FOR_THE_LIST`, `DEPENDENCY_FOLDERS`, `LOCK_FILES`, `LABELS`, `HEADER`, `CHOICE_LINE`, `WATCH_HELPER` |
| `shared/privacy_fix.py` | What the privacy review fixes itself instead of stopping the work, with `--fix` (the hooks always pass it): sets an anonymous repository Git name and email when the next commit would carry a personal or missing one (`fix_identity`, unless `GIT_AUTHOR_*` or `GIT_COMMITTER_*` set one for the command; the user may choose it with `git config starcode.anonName` and `starcode.anonEmail`); before a commit, replaces personal emails, the home folder and private terms in staged files that have no other unstaged change and stages them again, and takes staged key files out of the commit into `.git/info/exclude` (`fix_staged`); before a git push, writes unpushed commits with a personal author or committer again with the anonymous identity, keeping dates, messages and files, after saving the old tip under `refs/star-code/backup/` (`fix_unpushed_identity`; it refuses anything already on a remote, merges, mirror pushes and branches with no upstream). Reports kinds and counts only. No network. | `anonymous_identity`, `fix_identity`, `fix_staged`, `flagged_commits`, `fix_unpushed_identity`; constants: `ANON_NAME`, `ANON_EMAIL`, `FIXABLE`, `IDENTITY`, `BACKUP_REFS` |
| `shared/skill_guide.py` | The skill guidance the hooks add, since no app lets a hook load a skill: which tool calls start or message another agent (`SPAWN_TOOLS`) and the one line added to their prompt (`spawn_update`, `spawn_line`, marked `SPAWN_MARK`) naming the foundations and task skills with their paths; which skills a moment calls for (`moment_skills`: a new file, a long write, a test, upkeep or review command) and the line that names them once (`moment_line`); which skills a tool call shows were read (`skills_read`, `SKILL_FILE`); and the context for a started agent (`subagent_context`). Never blocks anything. | `display_name`, `named_in`, `text_key`, `spawn_line`, `spawn_update`, `spawn_skills`, `skills_read`, `moment_skills`, `moment_line`, `subagent_context`; constants: `SPAWN_TOOLS`, `SKILL_TOOLS`, `NO_SUBAGENT_START`, `LONG_WRITE_LINES`, `SKILL_FILE`, `SPAWN_MARK`, `TEST_COMMAND`, `UPKEEP_COMMAND`, `REVIEW_COMMAND` |
| `shared/hooks.py` | The hook engine every hooked adapter calls. Reads each host's payload, injects the foundations at session start, adds the reminder and skill routing to each message, and checks tool calls before they run. It asks only before sudo and pushes, and blocks: a write that adds a secret to a tracked file, catastrophic deletes, changes to Star Code's own push and autonomous settings, and any step that really reaches the private-terms list (a read, write or command on the list's files, its editor copy or the privacy review files, its vault entry with a vault tool, the calls that load it, or the user's own push anyway (`privacy override`) and exceptions; the words privacy or private alone never count). It runs the privacy review (`privacy review`) before every commit and push, in the repository the command really runs on (`git_targets` follows `git -C`, `cd` and `--git-dir` with `--work-tree`, and `_push_remote` the remote; `gate_all` runs one review per repository, and the strict review of the open project for anything it can't work out or another kind of push), with `--fix`, so private details are cleaned rather than blocked, asks about what a push would still publish, and blocks only secrets, items the user kept out and checks that could not run before a push; it names the Star Code skill a moment calls for, once per session, adds the foundations and task skills to the prompt of every agent another agent starts (`tool_guidance`, `shared/skill_guide.py`) and gives a started agent its context (`subagent-start`), records which skills were read, answers the user's own `/always-allow`, `/autonomous-mode` and `/star-privacy` messages (Claude Code, Codex), answers Claude Code's permission prompt in autonomous mode, gives sudo a desktop password box, at the end of a turn asks once to run the tests after untested edits or read the skills the work called for, then lets the turn end and tells the user once, records nothing for a blocked write, and in a global install finds the open project and steps aside when that project has its own install. Antigravity gets `force_ask` for an ask and `overwrite` for the password box. | `handle`, `check`, `tool_actions`, `session_context`, `session_notice`, `prompt_context`, `escalates`, `pushes`, `commits`, `run_gate`, `gate_all`, `git_targets`, `_git_target`, `_push_remote`, `_git_out`, `windows_paths`, `same_destination`, `catastrophic_delete`, `touches_setting`, `touches_private_terms`, `open_private_terms_editor`, `open_pending_private_terms`, `star_privacy_request`, `answer_star_privacy`, `launch_editor`, `private_terms_reason`, `always_allow_request`, `set_always_allow`, `pushes_allowed`, `autonomous_request`, `set_autonomous`, `autonomous_on`, `permission_answer`, `runs_sudo`, `sudo_helpers`, `sudo_prefix`, `sudo_password_box`, `sudo_password_input`, `install_scope`, `project_has_own_install`, `find_project`, `stop_reason`, `stop_text`, `stop_notice`, `tool_call`, `tool_guidance`, `task_skills`, `skill_where`, `session_skills`, `record_evidence`, `record_prompt_skills`, `subagent_start_context`, `state_lock`, `record_session`, `update_state`, `emit`, `failure_output`, `main`; lists: `HOSTS`, `EVENTS`, `CONTEXT_HOSTS`, `SUBAGENT_LIMIT`, `CHECKED_TOOLS`, `READ_TOOLS`, `USER_QUESTION_TOOLS`, `PUSHES`, `COMMITS`, `COMMIT_PATTERNS`, `GIT_VALUE_OPTIONS`, `PUSH_VALUE_OPTIONS`, `SHELL_SPECIAL`, `GIT_LOCATION_ENV`, `PRIVATE_TERMS_NAMES`, `PRIVATE_TERMS_COMMAND`, `EDIT_HELPER`, `STAR_PRIVACY_NAMES`, `STAR_PRIVACY_ACTIONS` |
| `shared/system.py` | The operating-system layer: which system Star Code installs or runs on (`STAR_CODE_OS` overrides it), how Python starts there (`py -3` on Windows, `python3` elsewhere), each host's hook command for Windows, macOS or Linux, and each system's guide. | `current`, `python`, `hook`, `GUIDES`, `ADMIN_PROMPT` |
| `shared/cleanup.py` | The clean install. Lists, per system, the folders, settings and instruction files to check; builds a read-only removal plan (earlier Star Code, Karpathy, Superpowers, Ponytail, Caveman, Code Simplifier, the six Star Tools skills, their instruction-file sections and the old hooks they added in each host's settings and `hooks/` folders); covers Antigravity's global folders (`~/.gemini/config/plugins`, `~/.gemini/config/skills`, `~/.agents/skills`, `~/.gemini/config/hooks.json`, `~/.gemini/config/GEMINI.md`, but never `~/.gemini/config/config.json`) and its named-block hook format; finds a clashing per-project Antigravity copy in the workspace (`WORKSPACE_PLUGINS`); leaves the global install's own files alone during a per-project install; makes the approval code; backs up to `.star-code/backups/` (`~/.star-code/backups/` for a global install); removes; lists backups; restores exactly. | `plan`, `home`, `WORKSPACE_PLUGINS`, `approval`, `summary`, `strip_sections`, `family`, `Backup`, `clear`, `list_backups`, `restore` |
| `shared/detect.py` | DACI's first two steps. Reads which coding app the install runs inside from each app's own environment markers (`MARKERS`), which apps a home folder has (`FOLDERS`, `COMMANDS`), and builds the announce line ("Installing for Codex on Linux"). `check` refuses an install for another app than the one it runs inside unless `--for-another-app` was given, and changes nothing when it refuses. | `APPS`, `MARKERS`, `FOLDERS`, `COMMANDS`, `OTHER_APP_FLAG`, `Mismatch`, `running_in`, `installed`, `announcement`, `check` |
| `shared/welcome.py` | The "Welcome to Star Code" screen shown after the first finished install for each app: the welcome line, a short DACI line, a two-column feature list sized to the terminal (one column when it is narrow or not a terminal), the slash commands that app really has, then the usual summary. Records the first install in `~/.star-code/welcomed.json`, which holds only app names. | `WELCOME`, `APPS`, `FLAG`, `FEATURES`, `COMMANDS`, `TYPED`, `first_time`, `mark_welcomed`, `forget_welcomed`, `commands_for`, `terminal_width`, `screen` |
| `shared/merge.py` | Adds and removes Star Code's marked section in `AGENTS.md` and `CLAUDE.md`, its hook entries in the Claude settings file and its entry in the Codex plugin list; shared by `install.py` and `shared/releases.py`, with a permission-keeping atomic file replace. | `wrap_block`, `split_marked`, `block_digest`, `current_digest`, `new_record`, `merge_into`, `unmerge`, `atomic_write` |
| `shared/releases.py` | Finds the install to update (the project's own, otherwise the global one, `install_root`); checks the official HTTPS catalog and releases (Experimental builds are left out of the default `update`/`upgrade` and the `latest` tag); binds a preview to its token; discloses compatibility and downgrade privacy limits; keeps `.star-code/*` data; rolls back on failure. | `install_root`, `check_update`, `list_versions`, `change_version`, `detect_installations`, `load_receipt`, `load_catalog`, `parse_version`, `parse_python_version` |
| `shared/efficiency.py` | Experimental offline tools: the read-only `/starcode-pass` inventory and comparison, the session `context_digest`, the `map_index` lookup with stale-path checks, and the reversible `condense_output`. | `context_digest`, `map_index`, `condense_output`, `starcode_pass_inventory`, `compare_passes` |
| `shared/hygiene.py` | Code Hygiene's recoverable trash: Git-state classification, dated `.star-code/trash/` batches with manifests, listing and a restore that never overwrites. Never deletes. | `move_to_trash`, `classify`, `list_trash`, `restore` |
| `shared/workflow.py` | SQLite workflow journal (`FORMAT = 1`, `APPLICATION_ID = 1396918086`), including the read-only `handoff-summary` and `passes`. | `run`, `main`, `FOUNDATIONS`, `SKILLS` |
| `shared/authority.py` | Scope grants, task ownership, the worker privacy handshake, project-wide privacy incident pause and resolve, explicit disclosures, the map setting (on by default) and sanitized `pass-record` events. | `EVENTS`, `ensure_state_defaults`, `apply`, `admit` |
| `shared/evidence.py` | Acceptance criteria, checks, root-cause findings, dispositions, revision invalidation and sign-off (including the optional `require_recheck`). | `OPERATIONS`, `apply` |
| `shared/protocol.md` | The multi-skill workflow guide, a worked JSON sequence and the `/starcode-pass` protocol. | — |
| `shared/scope.schema.json`, `shared/evidence.schema.json`, `shared/handoff.schema.json` | JSON Schemas for scope, evidence and handoff records (`0.4`, 11 skills, 3 foundations). | — |

### Adapters (`adapters/`)

Every adapter's `render(bundle, *, include_onboarding=True, scope="project")` is read-only and returns `{relative path: bytes}`. With `scope="global"` the paths are relative to the home folder. `manual` has no global scope.

| File | Responsibility | Main symbols |
| --- | --- | --- |
| `adapters/common.py` | Loads the foundations, copies the runtime files (`core_files`, including `shared/private_terms.py`, `shared/privacy_review.py`, `shared/privacy_fix.py` and `shared/skill_guide.py`), writes the extra steps every host shares for each command (`command_steps`; for `privacy`, a request that is empty or only says list, open, edit or exceptions opens the private-terms list with `privacy terms edit`, and a blocked push is pointed to the user's own push anyway), selects skills and their references, writes the onboarding text, builds Claude-style hook groups, and moves a project render to the home folder for a global install (`user_level`: home-relative files, `~/` instruction paths and an `install-scope.json` scope record for the hooks). | `user_level`, `claude_style_hooks`, `hook_command`, `command_steps`, `foundations_for`, `foundation_text`, `onboarding_text`, `core_files`, `skill_files`, `marked_section`, `FAIL_OPEN_EVENTS`, `FAIL_CLOSED_EVENTS` |
| `adapters/claude.py` | Claude Code: globally into `~/.claude/` (hooks in `~/.claude/settings.json`, section in `~/.claude/CLAUDE.md`) or into a project's `.claude/` folder: 11 skills; 16 `star-*.md` commands plus `starcode-pass.md`, `always-allow.md` and `autonomous-mode.md`; the desktop upload archive (`star-code.zip`) and `project-instructions.txt`. The pre-tool hook matches `TOOL_MATCHER` (Write, Edit, MultiEdit, NotebookEdit, Bash, Read, Grep, Glob), so reads are checked for the private-terms list too. | `render`, `TOOL_MATCHER` |
| `adapters/chatgpt.py` | Codex and the ChatGPT desktop app: globally into `~/.codex/plugins/star-code/`, the personal plugin list `~/.agents/plugins/marketplace.json` and `~/.codex/AGENTS.md`, or into the project's plugin list, `plugins/star-code/` and root `AGENTS.md`. Its pre-tool hook has no matcher, so it sees every tool. | `render` |
| `adapters/antigravity.py` | Google Antigravity: globally into `~/.gemini/config/plugins/star-code/` or into the workspace's `.agents/plugins/star-code/`, with relative `hooks.json` commands, a startup `AGENTS.md` rule and a 17-route `/star-code` dispatcher. Its pre-tool matcher includes the read tools `view_file`, `read_file` and `list_dir`. It never reads or writes `~/.gemini/config/config.json`. | `render` |
| `adapters/opencode.py` | OpenCode: globally into `~/.config/opencode/` or into a project's `.opencode/` folder (skills, 16 `star-*.md` commands plus `starcode-pass.md`, the plugin that calls the hooks) and root `AGENTS.md`. | `render` |
| `adapters/manual.py` | A portable `star-code/` folder and a `START.md` copy-and-paste guide. Per project only. | `render` |
| `adapters/registry.json`, `adapters/README.md`, `adapters/CLAUDE.md`, `adapters/CHATGPT.md`, `adapters/ANTIGRAVITY.md`, `adapters/OPENCODE.md` | The list of allowed adapters, and each host's install and verification notes. | — |

### Skills (`skills/`)

- **Foundations**, loaded in this order on every request, including with `--foundations-only`:
  1. `skills/code-privacy/` (`skills/code-privacy/SKILL.md`, `skills/code-privacy/references/publication-gate.md`, `skills/code-privacy/references/incident-response.md`). Rule 6 of `skills/code-privacy/SKILL.md` keeps the agent away from the user's private-terms list and covers `/star-privacy`: to see, edit or add to the list, the agent runs `privacy terms edit` and passes on only its one line.
  2. `skills/code-bounds/` (`skills/code-bounds/SKILL.md`, `skills/code-bounds/references/authority.md`)
  3. `skills/plain-english/` (`skills/plain-english/SKILL.md`, `skills/plain-english/references/responses.md`)
- **Specialists**, loaded when a task needs them: `cross-code`, `code-design`, `code-structure`, `clean-code`, `code-tester`, `code-requests`, `code-hygiene`, `code-compression`.

### Tests (`tests/`)

All tests are offline, use temporary folders and made-up data, and get a private, empty home folder (`STAR_CODE_HOME`), so they never touch the real home folder.

| File | What it covers |
| --- | --- |
| `tests/run.py` | Runs the shared tests and one host's own tests (`claude`, `chatgpt` or `codex`, `antigravity`, `opencode`, or `all`). |
| `tests/platforms.py` | Picks which host's tests run (`STAR_CODE_TEST_PLATFORM`, or the host the tests run in), uses the real path of the temporary folder and sets the private home folder. Every test module ends with `load_tests = platforms.load_tests`. |
| `tests/test_global_install.py` | The global install on every host: where files land, the user's own files kept through install and uninstall, hooks finding the open project and stepping aside for a project's own install, the update lookup, and Antigravity's folders and replies. |
| `tests/test_clean_install.py` | The clean install: one yes, backup, removal, fresh install and restore. |
| `tests/test_clean_every_time.py` | Every install is a clean one on every app: installing twice asks once and ends the same, old per-project copies with or without a receipt are taken out and can come back, and each app's clashing settings, instruction sections and hooks are removed while the user's own entries stay. |
| `tests/test_intro.py` | The session-start intro: a new project gets the intro once, an existing project gets a personal welcome from a small local look, only public package names from build files may be searched, the welcome still comes with no network, and the offer to look deeper is natural and made once. |
| `tests/test_daci.py` | DACI and the welcome screen: the entry guide's steps and evidence match the code, the installer announces the app and system, refuses a mismatched app before cleaning anything, shows the welcome screen only on each app's first finished install, keeps the first-install flag through the clean step, and the flag holds no personal data. |
| `tests/test_codex_hooks.py` | Codex: the plugin manifest points to its hooks file, hooks an earlier Star Code added to the user's own hooks file are removed with a backup, and the live check reads what the real app reports. |
| `tests/test_install.py`, `tests/test_overhaul.py`, `tests/test_v02.py` | Install ownership and recovery, upgrade and merge, workflow command line, audits, the learning game and version management. |
| `tests/test_hooks.py` | The hook engine and its install wiring. |
| `tests/test_skill_enforcement.py` | Skills at the right moment and the self-fixing privacy check: the spawn line in each app's agent-start tool, each moment's skill named once, skill reads recorded, the stop asking once and then telling the user, a cancelled turn left alone, the `subagent-start` context and its size, the hook wiring (only the shell check fails closed, `SubagentStart`, Codex's six hooks, the Antigravity matcher), and `shared/privacy_fix.py`: the anonymous identity, staged values replaced, key files taken out of the commit, unpushed commits written again with a backup and every case it refuses. |
| `tests/test_os.py` | Every adapter rendered for Windows, macOS and Linux, and the operating-system layer. |
| `tests/test_privacy.py` | The privacy scanner, worker handshake, incident pause, default maps and the self-scan of this repository. |
| `tests/test_private_terms.py` | The private-terms list: the lock, the vault fallback, the editor session, export and wipe, every hook block, the no-networking check, privacy test and status, the self-test gate and the install steps. |
| `tests/test_privacy_review.py` | The privacy review and its fixes against false alarms: Star Code's public names are never flagged (`PublicNamesAreNeverFlagged`); the private-terms block fires only on steps that really reach the list (`TheListBlockFiresOnlyOnRealSteps`); dependencies, lock files and ignored files are skipped, each item is put to the user once per session, keep blocks, never adds to the list, secrets are always kept out, a commit checks only staged changes and the terminal review (`TheReview`); the hooks run the review before a commit or push and its module imports no networking code (`TheHooksUseTheReview`); exceptions for a folder (inside or outside the repository), a pattern or a value clear their items and never secrets, and push anyway covers exactly one push, in the review list or the user's own terminal, never by the agent (`ExceptionsAndPushAnyway`); a git push or commit is checked in the repository it really runs on, never the chat's own folder or uncommitted, ignored or stashed files, every commit it sends is still checked, a remote that lacks older commits gets them checked, and an unclear repository or another kind of push falls back to the strict check, and Windows paths with backslashes are followed (`PushesAreCheckedInTheirOwnRepository`); and `/star-privacy` opens the list outside the chat, with no entry ever reaching the agent (`StarPrivacyOpensTheListOutsideTheChat`). All share the `ReviewFixture` base class. |
| `tests/test_efficiency.py`, `tests/efficiency_bench.py` | `/starcode-pass`, the incremental privacy cache, `map-index` and `condense`. |
| `tests/test_surface_gate.py` | Documented commands exist, MIT licensing, startup size budgets. |
| `tests/test_map_coverage.py` | Fails when a command, `privacy` subcommand, `privacy terms` action, hook event, shared or adapter module, root Python file or root guide is missing from these two maps, or when a path written in them does not exist. |
| `tests/test_code_comments.py` | Fails if AI-agent notes appear in source comments. |
| `tests/test_workflow.py`, `tests/test_hygiene.py`, `tests/test_experience.py` | The workflow journal, recoverable trash, and onboarding and command behavior for first ideas and ongoing work. |
| `tests/test_claude.py`, `tests/test_chatgpt.py`, `tests/test_chatgpt_native.py`, `tests/test_antigravity.py`, `tests/test_opencode.py` | Each host's own files and hooks (`tests/test_chatgpt_native.py` is opt-in and uses a local coding runtime on macOS or Linux). |
| `tests/test_package.py` | The release archive rebuilds the same, the expected skills and references ship, and every adapter installs and removes only its own files. |
| `tests/synthetic_bench.py` | Deterministic benchmark scenarios. |

### Public site and release tools (`docs/`, `tools/`, `.github/`)

| File | Responsibility |
| --- | --- |
| `docs/index.html`, `docs/style.css` | The public landing page, with beginner examples, the privacy and map sections, and the install prompt. |
| `docs/code.html`, `docs/code.js` | The in-browser source viewer. It checks the SHA-256 of `docs/star-code-beta.zip` before it unpacks it. |
| `docs/install.js`, `docs/examples.js` | Tab, copy and drag controls, and the three-question onboarding demo. |
| `docs/install-star-code.py`, `docs/install.txt`, `docs/install-prompt.txt` | The pinned setup helper and the one-prompt install recipe. |
| `docs/releases.json` | The release catalog with SHA-256 pins (`v0.4`, `v0.3`, `v0.2.1`, `v0.2`, `0.1.0-beta.3`, `0.1.0-beta.2`). |
| `tools/stage_testing_site.py`, `tools/test_stage_testing_site.py` | Stages the three site channels (`/` Stable, `/testing/` Testing, `/experimental/` Experimental) and tests that offline over loopback. |
| `tools/check_public.py` | Audits the public checkout and archive: CSP and HTML allowlist, digest parity and privacy. |
| `tools/pack_manual.py` | Builds the offline kits for Antigravity, Claude Code, Codex and OpenCode. |
| `.github/workflows/pages.yml` | Publishes the `main`, `Testing` and `Experimental` channels to GitHub Pages. |
| `.github/workflows/tests.yml` | Runs each host's tests (`tests/run.py`) on Ubuntu, macOS and Windows, then builds the release zip, unpacks it and runs that host's self-test from the unpacked copy. |

---

## How the main parts work together

**Install.** `install.py` reads `adapters/registry.json`, calls the adapter's `render` (with `scope="global"` unless a project is named), then `clean_apply`. `clean_apply` asks `shared/cleanup.py` for the removal plan. If the plan is empty it installs. If not, it changes nothing and returns the list and an approval code; a second run with `--approve CODE` backs up, removes and installs. `apply` writes the files through a staged, receipt-checked transaction and merges into files the user already has through `shared/merge.py`. After a successful install the result carries the private-terms setup steps (`private_terms_steps`) and, on Experimental, the self-test start question (`selftest.after_install`).

**DACI (Detect, Announce, Clean, Install).** `docs/install.txt` is the single entry guide. The coding agent only detects which app and system it is in and picks the matching installer; `install.py` checks that choice with `shared/detect.py`, opens every preview and result with the announce line, and refuses an install for another app unless `--for-another-app` was given. The clean step is the one yes/no. After the first finished install for an app, the result opens with `welcome`, `welcome_screen` from `shared/welcome.py` and `show_first` (the instruction to show the screen first, for an agent that runs `install.py` itself), and the private-terms list opens in the editor even when another app already filled it; later installs show only the summary, and `starcode.py welcome` shows the screen again.

**Intro and welcome.** At session start `shared/hooks.py` checks `project_state`. A new project gets the intro once; a project that already has work gets `existing_project_context`: a few facts from a small local look (`project_summary`, with private terms hidden), the public package names from its build files (`public_names`), a warm greeting written by the agent, and one natural offer to look deeper. The agent may search the web for those package names only, and writes the welcome from the local facts when it cannot search. `mark_project` records the project in `.star-code/project.json` so the intro and welcome are not repeated; `/star-start` runs the intro again.

**Hooks.** Each host's hook file runs `shared/hooks.py --host <host> --event <event>`. `handle` finds the project, steps aside if a global install meets a project with its own install, and then runs the event. For `pre-tool`, `tool_actions` turns the host's payload into read, write and shell actions, `check` decides allow, ask or deny, and `tool_guidance` adds the skill a moment calls for or the line that gives a started agent its skills, without blocking anything. `subagent-start` gives a started agent the foundations and skill list, and `stop` checks the session's evidence (tests run, skills read) rather than the agent's word. `emit` writes the answer in that host's format.

**Privacy.** `starcode.py privacy ...` calls `shared/privacy.py`. `load_private_config` combines the optional project file `.star-code/privacy.json` with the user's private-terms list (through `load_personal_terms`, which calls `shared/private_terms.py`). Terms from the list are hidden in every report, even with `--reveal`. If the list exists but cannot be read, loading fails, so the publication gate fails closed. Star Code's own public names are masked before private terms are matched or replaced, so they are never flagged.

**Privacy review.** Before a shell command that commits (`commits`) or pushes (`pushes`), `check` calls `gate_all`, which works out the repository each git push or commit runs on (`git_targets`) and calls `run_gate` for each; `run_gate` runs `starcode.py privacy review --json` in its own process, with `--project` set to that repository (with `--commit` for a commit, and `--git-push --remote=<name>` for a git push). A command it can't work out for certain (a variable or `~user` in the path, a `cd` inside a subshell, pipe or other shell, `GIT_DIR` or `GIT_WORK_TREE`, a bare repository; on Windows, backslashes are first written as forward slashes by `windows_paths`, so a Windows path is followed rather than split apart) and every other kind of push also get the strict review of the open project. `shared/privacy_review.py` runs the publication gate (staged changes for a commit; for a git push, the Git identity and the commits from branches, tags and HEAD that the remote lacks, the whole history for a remote with none here or an unknown address, every ref for `--mirror`; files, Git identity and history for any other push), drops content that is not the user's own work, and drops items the user already decided in this session. The hooks always pass `--fix`, so `shared/privacy_fix.py` first cleans what it can exactly: an anonymous repository Git name and email, private values in staged files replaced and staged again, staged key files taken out of the commit, and personal names on unpushed commits written again (the old tip kept under `refs/star-code/backup/`). A commit then goes ahead with anything left that is not a secret, since it stays on this computer. A push on an app that can ask (Claude Code, Antigravity, `--ask`) puts what it would publish, by kind and count, into the push question itself; on Codex and OpenCode, which cannot ask, new items go to one owner-only list in the user's own editor, outside the chat, and the push is denied until the user has chosen and tries again. Items the user kept out, and secrets, keep the step denied. When everything is cleared the push goes on to the usual ask (unless pushes are always allowed) and the commit goes ahead, with the one-line summary as a notice. The hook and the agent see only the status, counts, file names and that one line.

**Private-terms list.** Only the user adds terms, in their own editor (`privacy terms edit`). The hooks block the assistant from reading, changing, exporting or wiping the list. When the assistant tries, the hook opens the editor for the user once per session. The user's own `/star-privacy` message (Claude Code, Codex) opens the list too, or with `status` or `test` answers with the list's status or the privacy test, and the hook answers it itself, so the assistant never acts on it. The scanner reads the list inside the hook or command and reports only counts and redacted findings.

**Self-test.** `selftest.py <host>` runs each feature's test files in a throwaway home folder and reports PASS or FAIL per feature.

---

## Data, storage and network boundaries

### Inside a project (`.star-code/`)

Everything here is project-private. The hooks and the clean install write a `.star-code/.gitignore` that keeps the whole folder out of Git. Upgrades and rollbacks keep the profile, the workflow journal, the privacy settings and the privacy cache.

- `.star-code/profile.sqlite3`: written by `start --save`, which Cross-Code runs on its own once the onboarding answers are in (the idea, platform, experience, language and explanation style). `start --save` also gives `.star-code/` a `.gitignore` if it has none.
- `.star-code/workflow.sqlite3`: written only by `workflow init` and `apply`. It also stores `/starcode-pass` records and rejects raw emails, credentials, suspected secrets, private keys, private URLs, local paths, phone numbers, street addresses and configured private terms.
- `.star-code/privacy.json`: optional project settings, created only by `privacy init-config` with mode `0600`. Never shipped in bundles or adapter output.
- `.star-code/privacy-cache.json`: optional mode-`0600` file-hash cache, created only by `privacy scan --incremental`. Keyed by SHA-256 of project-relative paths with `policy_digest`, `config_digest` and `scanner_digest`. It stores no raw paths, private terms or findings, and `privacy gate` never trusts it.
- `.star-code/trash/BATCH/`: items Code Hygiene moved instead of deleting, with a `manifest.json`. Emptied only by the user.
- `.star-code/hooks-state.json`: mode `0600`. Per-session edit, test and reminder times and the user's `/always-allow` and `/autonomous-mode` settings (on, project path and time each). Written by `shared/hooks.py` under the empty `.star-code/hooks-state.lock`. Nothing else.
- `.star-code/sudo/bin/sudo` and `.star-code/sudo/askpass`: mode-`0700` fixed scripts written by `shared/hooks.py` when a command runs `sudo`. They hold no paths, passwords or user data.
- `.star-code/backups/<time>-<adapter>/`: written by `install.py` through `shared/cleanup.py`, only after the user's yes. A `manifest.json` and the saved copies under `saved/`.
- `.star-code/project.json`: written by `shared/hooks.py` at the first session start. It records only whether the project was new or already had work and that the intro or welcome was shown.
- `.star-code-install-<adapter>.json` (in the project root): the receipt of a per-project install.

### In the home folder

- `~/.star-code-install-<adapter>.json`: the receipt of a global install.
- `~/.star-code/backups/`: the clean-install backups of a global install.
- `~/.star-code/welcomed.json`: written by `install.py` through `shared/welcome.py` after an app's first finished install. It holds only a format number, a done flag and the app names. The clean install keeps it; Star Code's own global uninstall takes that app's name out (and the file once no name is left).
- `~/.star-code/` also holds the private-terms list, outside every project, in an owner-only folder (created with mode `0700`). Its files are: private-terms.enc (the locked list), private-terms.txt (the owner-only plain-text list, used only when no vault is available), private-terms-edit.txt (the editor copy, present only while the editor is open), private-terms-edit.pid (marks an open editing session), editor-status.json (whether the editor really came up, `open` or `failed`, nothing else), open-terms-pending.json (the app names whose install could not show the list, so their next session opens it, and the apps where it has come up once), selftest-start.json (Experimental only: the self-test start box's state and answer, read once and deleted) and .editor-opened (records the session in which the hooks last opened the editor). Every file `shared/private_terms.py` writes goes through its owner-only writer (a temporary file, `os.replace`, then mode `0600` on macOS and Linux). The exception is .editor-opened: `shared/hooks.py` writes it with a plain text write, so its mode follows the user's umask rather than a forced `0600`. It holds only a session id.
- The privacy review keeps its files in the same folder, all written through the same owner-only writer: privacy-review.txt (the review list shown in the editor, holding the items' values, present only while the review is open), privacy-review-items.json (the open review's items for the helper, also present only while it is open), privacy-review.pid (marks an open review) and privacy-review.json (the session's choices: a fingerprint of each item from `item_key`, its choice and the counts, never a value or a path). The list, the items file and the marker are overwritten with zeros and deleted when the editor closes or after 30 minutes without a save. A choice of never adds the item's value to the private-terms list itself. `STAR_CODE_HOME` moves this folder (the tests use it). `STAR_CODE_TERMS_VAULT=none` keeps the list as plain text. `STAR_CODE_NO_EDITOR` stops the editor from opening.
- A global install writes only into each host's own folders in the home folder (listed under [Adapters](#adapters-adapters)), merges with the user's settings, instruction files and plugin list instead of replacing them, and never reads or changes Antigravity's `~/.gemini/config/config.json`.

### In the system vault

- One entry, service name `star-code-private-terms`, account `key`: the random 32-byte key that locks the private-terms list. `wipe` deletes it. A global uninstall deletes it too, together with the list, once no host still has Star Code installed.

### What never leaves the computer

- The private-terms list, its key, its editor copy, and the terms themselves. The list is never written into a project, uploaded, committed or shown: status reports only where it is, whether it is locked and how many entries it has.
- Privacy review items. The coding agent sees only the status, counts and file names, never an item; the values are shown only to the user, in the review list in their own editor or on their own terminal.
- Privacy findings. Reports show redacted values (`[REDACTED:<category>:<hash8>]`); list terms are hidden even with `--reveal`.
- Everything under `.star-code/` and the install receipts.
- The sudo password. It passes only from the desktop password box to `sudo`.

### Network

- `shared/privacy.py`, `shared/private_terms.py`, `shared/privacy_review.py`, `shared/privacy_fix.py`, `shared/skill_guide.py`, `shared/hooks.py`, `shared/hygiene.py`, `shared/efficiency.py`, `shared/workflow.py`, `shared/authority.py`, `shared/evidence.py`, `shared/cleanup.py`, `shared/system.py`, `shared/detect.py`, `shared/welcome.py`, `shared/merge.py`, `install.py`, `pack.py`, `selftest.py`, `adapters/*` and all skills make no network calls. To find an earlier Claude Code plugin, the clean install may run the local `claude plugin list --json` command (skipped when `STAR_CODE_HOME` is set and `STAR_CODE_CLAUDE_CLI` is not, as in the tests). A test fails if `shared/privacy.py`, `shared/private_terms.py` or `shared/privacy_review.py` imports networking code.
- The session-start welcome may let the coding agent itself search the web for public package names taken from the project's build files, and only those names, when it does not know one. The hook does no searching and the welcome never waits on the network. On Codex, the self-test's live check runs the local `codex` command and nothing else.
- Only the release commands the user runs (`update`, `upgrade` and `versions` in `shared/releases.py`, and `docs/install-star-code.py`) make HTTPS GET requests, and only to `https://starlight-gaming.github.io/star-code/` and `https://github.com/Starlight-Gaming/star-code/releases/download/` (redirects are limited to GitHub's release download host).

### Host boundary

`shared/hooks.py` is the only part that intercepts the host. The Claude Code, Codex, Antigravity and OpenCode adapters each write a hook file in that host's format that calls it (listed per host in `HOOKS.md`). `shared/merge.py` adds Star Code's marked section or hook entries to files the user already has and removes them on uninstall. Star Code installs no Git hooks and no background services. How far the host and operating system isolate a step is up to them.

---

## Temporary Experimental-only parts

The self-test start gate exists only on the Experimental channel. It is temporary and is removed before the code goes to `main`.

- In `selftest.py`, the block between the `EXPERIMENTAL-ONLY START GATE` markers: `EXPERIMENTAL_SELFTEST_AFTER_INSTALL`, `REPOSITORY_OWNER`, `START_QUESTION`, `owner_matches`, `inside_agent`, `ask_on_desktop`, the start box (`BOX_FILE`, `answer_box`, `_launch_box`, `_box_state`, `_take_box_answer`), `owner_answer`, `gate_refusal` and `after_install`, plus the `--answer-box` path, plus the marked line in `main` that requires the owner's name.
- In `install.py`, the one marked `EXPERIMENTAL-ONLY` call in `main`, which adds `self_test` to the result of a successful install.

The gate asks for the repository owner's name (the organization name in the repository's web address) before the self-test starts. That name is public. It is a deliberate start switch, not a password.

---

## Verification matrix

Run these from the repository root. Use `py -3` instead of `python3` on Windows.

| Part | Command |
| --- | --- |
| Self-test for one host (Experimental: needs the owner name) | `python3 -B selftest.py claude --owner NAME` (or `chatgpt`, `antigravity`, `opencode`) |
| One host's tests (also run by `.github/workflows/tests.yml` on Ubuntu, macOS and Windows) | `python3 -B tests/run.py claude` (or `chatgpt`, `antigravity`, `opencode`) |
| Every test, every host | `STAR_CODE_TEST_PLATFORM=all python3 -B -m unittest discover -s tests -v` |
| Global install on every host | `STAR_CODE_TEST_PLATFORM=all python3 -B -m unittest tests/test_global_install.py -v` |
| Clean install, overlap removal, backups and restore | `STAR_CODE_TEST_PLATFORM=all python3 -B -m unittest tests/test_clean_install.py -v` |
| Every install is clean, on every app | `STAR_CODE_TEST_PLATFORM=all python3 -B -m unittest tests/test_clean_every_time.py -v` |
| DACI, mismatch refusal and the first-install welcome screen | `STAR_CODE_TEST_PLATFORM=all python3 -B -m unittest tests/test_daci.py -v` |
| New-project intro, existing-project welcome, public-name search and offline fallback | `python3 -B -m unittest tests/test_intro.py -v` |
| Codex hooks path, old user-level hooks and the live check | `STAR_CODE_TEST_PLATFORM=all python3 -B -m unittest tests/test_codex_hooks.py -v` |
| Hooks: only sudo and pushes ask, `/always-allow`, `/autonomous-mode`, blocks, marked sections and settings merge | `python3 -B -m unittest tests/test_hooks.py -v` |
| Windows, macOS and Linux layer | `python3 -B -m unittest tests/test_os.py -v` |
| Privacy scanner, worker handshake, incident pause and default maps | `python3 -B -m unittest tests/test_privacy.py -v` |
| Private-terms list, vault lock, editor session, hook blocks, no networking, self-test gate | `python3 -B -m unittest tests/test_private_terms.py -v` |
| Privacy review before a commit or push, public names never flagged, narrow list block, `/star-privacy` | `python3 -B -m unittest tests/test_privacy_review.py -v` |
| These maps cover every command, event, module and guide | `python3 -B -m unittest tests/test_map_coverage.py -v` |
| No AI-agent notes in source comments (fails if AI-agent notes appear in source comments) | `python3 -B -m unittest tests/test_code_comments.py -v` |
| `/starcode-pass`, incremental cache, `map-index` and `condense` | `python3 -B -m unittest tests/test_efficiency.py -v && python3 -B tests/efficiency_bench.py` |
| Workflow journal, grants, evidence and concurrency | `python3 -B -m unittest tests/test_workflow.py -v` |
| All five adapters and `--foundations-only` | `python3 -B -m unittest tests/test_antigravity.py tests/test_chatgpt.py tests/test_claude.py tests/test_opencode.py tests/test_package.py -v` |
| Code Hygiene trash | `python3 -B -m unittest tests/test_hygiene.py -v` |
| Installer, rollback, learning game and release handling | `python3 -B -m unittest tests/test_install.py tests/test_overhaul.py tests/test_v02.py -v` |
| Documented commands, MIT license and startup budgets | `python3 -B -m unittest tests/test_surface_gate.py -v` |
| Benchmark scenarios | `python3 -B tests/synthetic_bench.py --mode deterministic` |
| Reproducible bundle and public site audit | `python3 -B pack.py verify --strict-repro docs/star-code-beta.zip && python3 -B tools/check_public.py .` |
| Privacy self-scan of this repository, its history and the release ZIP | `python3 -B starcode.py --project . privacy gate --archive docs/star-code-beta.zip --json` |
| Privacy check on fake data, and the list's status | `python3 -B starcode.py privacy test` and `python3 -B starcode.py privacy status` |
