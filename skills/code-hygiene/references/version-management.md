# Version management: user-controlled updates, upgrades and rollback

Use this reference when handling `/update`, `/upgrade`, `/versions` or plain-text requests to check, upgrade or switch the installed Star Code version in a project. Never silently auto-update, never run unverified packages, and never alter unrelated plugins, user instructions or project data.

## 1. Three commands, clear boundaries

| Command | Plain-text fallback | Effect |
| --- | --- | --- |
| `/update` | `starcode.py --project . update` | **Read-only.** Shows installed version, latest compatible official release and a short plain-English changelog. Never modifies files. |
| `/upgrade` | `starcode.py --project . upgrade` | **Preview first.** Shows exact file additions/updates/removals, preserved data, restart note and a `preview_token`. Installs only after explicit owner approval (`--apply --preview-token TOKEN`). |
| `/versions` | `starcode.py --project . versions --form` | **Selectable picker.** Lists compatible official versions (including older releases where safe). Uses the host's native picker control (`ask_question`, `AskUserQuestion`, `request_user_input`, `question`) when available, or numbered plain-text choices otherwise. Previews before applying (`--select VERSION --apply --preview-token TOKEN`). |

Version commands operate on the whole Star Code installation. If access is limited to a subdirectory of that installation, the commands stop without inspecting or changing the parent installation. `upgrade` never selects an older version; use `versions --select VERSION` to explicitly preview a downgrade.

## 2. Integrity, compatibility and rollback rules

1. **Official sources only:** Fetch releases strictly from the official Star Code release catalog and official GitHub release downloads over HTTPS. Verify exact byte length, SHA-256 digest, `MANIFEST.sha256` membership, MIT `LICENSE` (for `0.1.0-beta.3+`) and matching `plugin.json` version before unpacking or running any release renderer.
2. **Preserve user state:** Never overwrite modified managed files, unrelated plugins, global configs, user project files, `.star-code/profile.sqlite3`, `.star-code/workflow.sqlite3` or `.star-code/privacy.json`. When `AGENTS.md` uses a delimited Star Code block (`<!-- star-code:start/end -->`), update only that block while preserving surrounding user text byte-for-byte.
3. **Downgrade safety:** Before switching to an older release, disclose known limitations (explicitly noting that releases prior to v0.3 do not include the mandatory Code Privacy foundation, local privacy scanner, or project-wide privacy incident pause) and check schema compatibility. If existing project profile or workflow data is incompatible—or if rollback recovery cannot be verified—hold the downgrade and report why plainly.
4. **Verified rollback on failure:** Snapshot all currently managed files, merged instruction files and the installation receipt before writing. After writing, verify every file hash, version metadata, unchanged `.star-code/*` databases and live `starcode.py --project . profile` execution. If any step fails, automatically restore the exact prior version and report whether rollback verified cleanly.
5. **Clear edge-case reporting:** Distinguish `up-to-date` / `already-current` / `no-newer-release`, `preview-stale`, `canceled`, `offline`, `unavailable`, `incompatible`, `conflict`, `invalid-archive`, `not-installed`, `upgraded`/`downgraded` and `rolled-back`. Always note when a fresh project chat is needed so the host loads updated instructions; installing files on disk alone does not prove host activation.
