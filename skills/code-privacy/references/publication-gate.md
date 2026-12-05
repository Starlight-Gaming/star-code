# Code Privacy publication gate and local scanner

Use this playbook whenever checking a repository, preparing commits, pushes, pull requests, issues, release notes, archives, website builds or other outward outputs, or configuring optional local private terms.

## What Code Privacy protects

- Personal email addresses, legal names, phone numbers, street addresses, personal account identifiers, private usernames and local filesystem paths.
- Credentials, API tokens, private keys, environment secrets, private document or internal links, screenshots/logs containing private details, and hidden archive or Git metadata.
- Never copy real personal values into prompts, sample data, tests, reports, fixtures, commit messages or public configurations. Use clearly synthetic placeholders instead.

## Anonymous publication by default

- Autonomous work defaults to an owner-verified pseudonym or organization name together with a privacy-safe provider noreply address (such as `noreply@local` for local-only commits or the owner's configured provider noreply address for remote hosting).
- A general instruction to commit, push, upload, release or work autonomously is **not** permission to publish the owner's real name, personal email or identifying details.
- Disclosing any real personal detail requires explicit, informed owner approval naming that exact detail and that exact destination (recorded with `starcode.py --project . workflow privacy-disclosure` when using the workflow store).
- If a privacy-safe identity is missing or misconfigured, hold only the affected outward publication and ask the owner which safe identity to use without interrupting unrelated safe local work.
- Preserve legitimate contributor attribution, copyright lines and third-party license notices. Never invent attribution or silently erase required credits.
- Be honest about anonymity limits: pseudonymous Git author/committer metadata does **not** make a public hosting account, billing profile or repository ownership anonymous.

## Deterministic local scanner surfaces

Run `python3 -B starcode.py --project . privacy <subcommand>` (using the installed path to `starcode.py`):

- `privacy scan` — scans project files, generated output, docs/site files and filenames inside the approved project boundary (skipping `.git` and `.star-code` internals by default).
- `privacy staged` — scans staged Git filenames and staged diff additions before committing.
- `privacy git` — checks effective Git `user.name` and `user.email`, pending commits, author **and** committer fields, commit messages, co-author trailers, branch/tag names and reachable Git history (distinguishing `current` working-tree/config exposure from `historical` commit exposure).
- `privacy text` — scans PR titles/descriptions, issue text, review comments or release notes from a file or stdin before posting.
- `privacy archive PATH` — scans ZIP archive filenames, member contents and ZIP comments before uploading a bundle or release asset.
- `privacy gate` — runs the combined fail-closed publication gate bound to the exact target revision (and optional `--archive`, `--text-file`, `--base-ref` / `--target-ref`), exiting `0` only when every requested check ran and passed, `3` when held or blocked on a confirmed leak, and `2` on input/runtime error.

## Optional project-private local terms

- Owners who want the local scanner to catch specific private names, handles or identifiers can store them locally in `.star-code/privacy.json` (mode `0600`, inside the project, kept out of Git via `.gitignore` and never included in packages or adapters), or pass them via `--private-terms-stdin`.
- Never place real personal values inside Star Code source files, skill prompts, shared rules, logs or public tests.
- Reports redact matched values by default (`[REDACTED:<category>:<hash8>]`). Only pass `--reveal` in a private session when the verified owner explicitly asks to inspect the exact affected value.

## Findings classification and coverage honesty

Every report separates:

1. **Confirmed findings** — verified private-term matches, high-confidence credentials/private keys, unsafe non-noreply Git commit identities (author or committer), or private local paths/URLs. Confirmed leaks trigger the project-wide incident pause.
2. **Suspected matches** — ambiguous patterns (such as unlabeled phone-like numbers or unrecognized email-like strings in prose) that require human review without triggering a false-positive project-wide breach pause.
3. **Benign context** — explicitly recognized license/copyright headers, safe provider noreply addresses and clearly synthetic placeholder domains so legitimate open-source attribution is not blocked.
4. **Coverage & limitations** — exact surfaces scanned, skipped files (for example binaries or oversized blobs), unavailable tools (for example missing `git`), and explicit limitations. Never claim clean history from current files alone.

## Zero telemetry and host enforcement limits

- Star Code's local scanner runs entirely offline with Python's standard library only: zero telemetry, zero analytics, zero hidden uploads, zero external scanning APIs and zero third-party dependencies.
- Local scanner privacy is separate from the host AI provider's own prompt/session data handling; explain that distinction plainly whenever asked.
- Star Code installs **no** Git hooks or host hooks automatically and never silently overwrites existing hooks. If the owner explicitly wants local Git-side defense in depth, they may wire `starcode.py --project . privacy gate --staged` into their own `pre-commit` or `pre-push` hook; even then, third-party tools outside Star Code's control and already-published remote refs cannot be guaranteed blocked retroactively.
