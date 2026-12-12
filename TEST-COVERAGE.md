# Test coverage

## What this is

This page lists every Star Code 0.4 feature, the automated test that covers it, and where that test runs. It ends with a short hands-on checklist for each coding agent on macOS and on Linux with KDE, for the parts no automated test can reach. Keep it up to date in the same change as each new feature, together with `API_MAP.md` and `CODE_MAP.md`.

## Contents

- [How to read the table](#how-to-read-the-table)
- [Install, DACI and updates](#install-daci-and-updates)
- [Hooks, sudo and autonomous mode](#hooks-sudo-and-autonomous-mode)
- [Privacy](#privacy)
- [Skills, commands, maps and the rest](#skills-commands-maps-and-the-rest)
- [What no automated test reaches](#what-no-automated-test-reaches)
- [Hands-on checklists](#hands-on-checklists)

## How to read the table

- **Test:** the test file under `tests/` (run one with `python3 -B -m unittest tests/FILE -v`).
- **Apps:** C is Claude Code, X is Codex, A is Google Antigravity, O is OpenCode. A dash means the app doesn't have that feature, with the reason in the note.
- **Where it runs:**
  - **Sandbox:** made-up inputs in throwaway folders. GitHub Actions runs every app's tests on Windows, macOS and Linux (`tests/run.py APP`), and the self-test runs the same tests from the built zip.
  - **App env:** the self-test in CI also runs with that app's own markers set, as they are inside the app, so DACI and the start gate see the app.
  - **Live:** the test talks to the real app. Only the Codex hook check does that today (read only, and only where a `codex` command exists).

## Install, DACI and updates

| Feature | Test | Apps | Where it runs |
|---|---|---|---|
| Global install by default, per-project install as an option | `test_global_install.py`, `test_install.py` | C X A O | Sandbox, app env |
| Clean install: lists overlaps, asks once, backs up, restores | `test_clean_install.py` | C X A O | Sandbox, app env |
| Clean install every time: older Star Code, clashing rules, settings and hooks removed | `test_clean_every_time.py` | C X A O | Sandbox, app env |
| DACI: Detect, Announce, Clean, Install; refuses a mismatched app | `test_daci.py` | C X A O | Sandbox, app env |
| Welcome to Star Code screen on each app's first install, again after Star Code's own uninstall | `test_daci.py` | C X A O | Sandbox, app env |
| `show_first` and `welcome_screen` lead the install result | `test_daci.py` | C X A O | Sandbox |
| The always-loaded rules tell the assistant to show SHOW EXACTLY text word for word | `test_surface_gate.py` | C X A O | Sandbox |
| Setup helper: checksum, build id, preview, yes code, verified files | `tools/test_stage_testing_site.py` | C X A O | Sandbox |
| Codex finds the plugin's six hooks, removes copies in your own hooks file, older Codex without `PermissionRequest` or `SubagentStart` | `test_codex_hooks.py`, `test_chatgpt_native.py` | X | Sandbox (stand-in Codex), live check in the self-test |
| Codex finds `AGENTS.md` from its plugin cache copy | `test_codex_hooks.py` | X | Sandbox |
| Each app's own files: plugin, rules, hook files, commands | `test_claude.py`, `test_chatgpt.py`, `test_antigravity.py`, `test_opencode.py` | C X A O | Sandbox, app env |
| Windows, macOS and Linux layer and per-system guides | `test_os.py` | C X A O | Sandbox on all three systems |
| Release channels, `/update`, `/upgrade`, `/star-versions` | `test_package.py`, `test_v02.py`, `test_overhaul.py` | C X A O | Sandbox |
| Release zip builds the same bytes every time, no personal terms | `test_package.py`, `pack.py --strict-repro verify` | C X A O | Sandbox |
| First-session welcome in a project Star Code has not seen; new-project intro | `test_intro.py` | C X A O | Sandbox |
| The new-project answers (idea, platform, experience, language, explanation style) are kept for the project without asking, and `.star-code/` stays out of Git | `test_intro.py`, `test_install.py`, each app's own test file | C X A O | Sandbox |
| Experimental start gate: desktop box only inside an app, waits, refuses with no box | `test_private_terms.py` | C X A O | Sandbox |

## Hooks, sudo and autonomous mode

| Feature | Test | Apps | Where it runs |
|---|---|---|---|
| Session start loads the three foundations; protection line | `test_hooks.py` | C X A O | Sandbox |
| Message hook: skill routing, `/always-allow`, `/autonomous-mode`, `/star-privacy` | `test_hooks.py` | C X (A, O have no message hook) | Sandbox |
| Asks only before sudo and pushes; every block (unsafe deletes, secrets, settings changes) | `test_hooks.py` | C X A O | Sandbox |
| Antigravity asks with `force_ask`, its own hook format | `test_hooks.py`, `test_antigravity.py` | A | Sandbox |
| Sudo password box: command rewritten (C, A, O) or retried with the prefix (X); `-n` with no desktop; UAC on Windows | `test_hooks.py`, `test_os.py` | C X A O | Sandbox (no real sudo, no real dialog) |
| Autonomous mode: sudo and commits go through, pushes still ask, blocks stay | `test_hooks.py` (`AutonomousModeTests`, and `AutonomousModeInEveryAppTests` in each app's own tool-call shape) | C X A O (O can't ask before a push) | Sandbox |
| Autonomous mode answers the app's own prompts (`PermissionRequest`), never a push | `test_hooks.py` | C X | Sandbox |
| `starcode.py autonomous on\|off\|status`: only in your own terminal; a tool call that runs it is blocked | `test_hooks.py` | C X A O | Sandbox |
| End of turn: test and map reminders, and skills the work called for but never read; asks once, then lets the turn end and tells you once; a cancelled turn is left alone | `test_hooks.py`, `test_skill_enforcement.py` | C X A (O has no end-of-turn hook) | Sandbox |
| An agent another agent starts gets the foundations and its task's skills (its prompt in every app, plus `SubagentStart` in C and X) | `test_skill_enforcement.py` | C X A O | Sandbox |
| The skill a moment calls for (new file, long file, tests, commit or delete, review) is named once a session, and reading a skill is recorded; never a block | `test_skill_enforcement.py` | C X (A, O record only) | Sandbox |
| Only the shell check fails closed; edits, reads, agents and skills never stop because a hook broke | `test_hooks.py`, `test_skill_enforcement.py` | C X A O | Sandbox |
| The OpenCode plugin builds and reads OpenCode's current fields | `test_skill_enforcement.py` (with `bun`) | O | Sandbox |
| A crashed hook: warning, push blocked, sudo asks | `test_hooks.py` | C X A O | Sandbox |

## Privacy

| Feature | Test | Apps | Where it runs |
|---|---|---|---|
| Privacy scanner, redaction, the check before every push; passwords and keys with prefixed names or in JSON key and value pairs | `test_privacy.py` | C X A O | Sandbox |
| Private-terms list: vault lock, plain-file fallback, editor session, export, wipe | `test_private_terms.py` | C X A O | Sandbox (the vault is tested with a stand-in) |
| The list opens on each app's installs until it has really come up once | `test_daci.py`, `test_private_terms.py` | C X A O | Sandbox |
| Hooks keep the assistant away from the list | `test_private_terms.py` | C X A O | Sandbox |
| No false alarms on public names; the review at commit and push; `/star-privacy` | `test_privacy_review.py` | C X A O | Sandbox |
| A missing or personal Git name is replaced with an anonymous one, not blocked; `gh repo create` without `--push` runs no check; messages name each kind and count | `test_privacy_review.py` (`AMissingGitNameIsNotASecret`, run with each app's own tool-call shape) | C X A O | Sandbox |
| Private details are cleaned instead of stopping the work: staged values replaced, key files taken out of a commit, unpushed personal commits written again with a backup; a push asks with kinds and counts (C, A) or opens the review (X, O); secrets still stop | `test_skill_enforcement.py`, `test_privacy_review.py` | C X A O | Sandbox |
| No false alarms in a big project: files Git ignores, images like `icon@2x` PNG files, service addresses such as GitHub's and bots', long history read commit by commit, one commit too big to read named with a clear hold; real leaks next to each are still caught | `test_privacy.py` (`FalseAlarmsFromABigProjectTests`) | C X A O | Sandbox |
| The privacy code imports no networking | `test_private_terms.py` | C X A O | Sandbox, self-test |

## Skills, commands, maps and the rest

| Feature | Test | Apps | Where it runs |
|---|---|---|---|
| The eleven skills ship, with their front matter and references | `test_experience.py`, each app's own test file | C X A O | Sandbox |
| Commands each app has (Claude Code and OpenCode slash commands; in Codex and Antigravity, `Star Code <command>` routed through the Star Code skill) | each app's own test file, `test_surface_gate.py` | C X A O | Sandbox |
| `/starcode-pass`, workflow journal, hand-offs | `test_workflow.py` | C X A O | Sandbox |
| Code Hygiene trash you can restore | `test_hygiene.py` | C X A O | Sandbox |
| `API_MAP.md` and `CODE_MAP.md` name every module; startup size budgets | `test_map_coverage.py`, `test_efficiency.py`, `test_surface_gate.py` | C X A O | Sandbox |
| No agent notes left in code comments | `test_code_comments.py` | C X A O | Sandbox |
| `context-digest`, `map-index`, `condense`, incremental scan | `test_efficiency.py` | C X A O | Sandbox |

## What no automated test reaches

These need a person, and the checklists below cover them:

- The real desktop boxes: the macOS `osascript` dialog and KDE's `kdialog` for sudo and for the Experimental start gate.
- Whether each real app loads Star Code's hooks and shows what they return: the protection line, the welcome screen whole, the self-test lines whole.
- The real Codex `PermissionRequest` answer in autonomous mode (the wire format follows Claude Code's and is not yet confirmed in Codex).
- Antigravity's and OpenCode's hooks in a live session.
- Your system's own vault (macOS Keychain, KDE Wallet or the Secret Service) holding the list's key.

## Hands-on checklists

Do each in a test project you don't mind changing. Each step says what you should see.

In every app, also open an empty folder and describe something to make. After you answer the new-project questions, the assistant says in one line that it kept your answers for this project and does not ask whether to remember them.

### Claude Code

**macOS**
1. Install with the setup helper. You see the whole Welcome to Star Code screen, every line, and the private-terms list opens in your editor.
2. Start a new session. You see "Star Code protection is on for this session".
3. Run the self-test from the chat. A macOS box asks for the owner's name; the chat asks nothing. Every PASS line shows.
4. Ask for a command with `sudo`. Claude Code asks first, then the macOS password box opens.
5. Type `/autonomous-mode`. A commit goes through without a prompt; a push still asks. Type `/autonomous-mode off`.
6. Ask Claude to start a helper agent to write tests. The helper's prompt ends with a line naming Code Tester, and nothing asks you.
7. Ask for a small change and let Claude finish without running tests. It goes back once to run them; if it stops again, you see one line saying the tests were not run.
8. Stage a file that holds a made-up personal email address and ask for a commit. The commit goes ahead with `noreply@local` in its place, and the chat says what was cleaned.
9. Uninstall with `install.py uninstall claude`, then install again. The welcome screen and the list show again.

**Linux with KDE**
1. to 9. as on macOS; the boxes are KDE's own `kdialog` windows.

### Codex

**macOS**
1. Install. The welcome screen shows whole and the list opens.
2. Quit Codex, open it again, and trust the six Star Code hooks in Settings > Hooks.
3. Run the self-test from the chat. A macOS box asks for the owner's name. If the command ends first, Codex runs it again by itself and the tests start; it never asks you in the chat. Every PASS line shows, including "The Codex app itself finds Star Code's six hooks".
4. Ask for a `sudo` command. The first try stops with the prefix, the second opens the password box.
5. Type `/autonomous-mode`. Codex's own approval prompts stop for commands and edits; a push still asks.

**Linux with KDE**
1. to 5. as on macOS, with `kdialog` boxes.

### Google Antigravity

**macOS**
1. Install. The whole welcome screen shows (not only its title), and the list opens or the install says it opens at the next session.
2. Run the self-test from the chat. A macOS box asks for the owner's name; the chat asks nothing. If no box shows, the self-test says why, with an error code, and asks you to run it in your own terminal. Every PASS line shows.
3. Ask for a `sudo` command. Antigravity asks, then the password box opens.
4. In your own terminal, run `python3 -B ~/.gemini/config/plugins/star-code/starcode.py --project . autonomous on`. With Antigravity's review set to Auto, a commit goes through and a push still asks. Run it again with `off`.

**Linux with KDE**
1. to 4. as on macOS, with `kdialog` boxes.

### OpenCode

**macOS**
1. Install and restart OpenCode. The whole welcome screen shows.
2. Run the self-test from the chat. A macOS box asks for the owner's name. Every PASS line shows.
3. Ask for a `sudo` command. The password box opens. (OpenCode asks nothing before it, by its own default.)
4. Ask Star Code to write a made-up API key into a tracked file. It is blocked.

**Linux with KDE**
1. to 4. as on macOS, with `kdialog` boxes.
