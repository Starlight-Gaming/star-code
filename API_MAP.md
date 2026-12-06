# Star Code Public API Map (`v0.3` / `0.3.0`)

Quick orientation for callers, integrators, and host environments using Star Code's portable CLI and Python modules. For internal implementation layout, file ownership, and verification matrices, see [`CODE_MAP.md`](CODE_MAP.md). For privacy data handling and enforcement boundaries, see [`PRIVACY.md`](PRIVACY.md).

## Stability Tiers

- **Stable Core:** Portable CLI commands, adapter render contracts, installer lifecycle, local privacy scanner, workflow journal `FORMAT = 1` events, and release verification APIs.
- **Experimental / Lab:** Optional `--maps` preference persistence and `--require-recheck` opt-in workflow sign-off gate.
- **Internal-Only:** Private helper functions prefixed with `_` (and module-internal helpers not listed in Sections 1–4 below) across `shared/`, `adapters/`, `install.py`, and `starcode.py`; not intended for external callers.

---

## 1. Portable CLI (`starcode.py`) — Stable Core

Run with Python 3.9+ standard library only (`python3 -B starcode.py --project PROJECT ...`). Never executes target project code.

| Command | Mode | Inputs / Flags | Output & Exit Codes |
| --- | --- | --- | --- |
| `ask [request]` | Read-only | `--intent new-project\|ongoing`, `--scope`, `--revision`, `--mode`, `--constraint`, `--output` | Prints active foundation order (`code-privacy`, `code-bounds`, `plain-english`) and routing guidance. Exits `0` (or `2` on invalid input). |
| `start [goal]` | Read-only (or writes `.star-code/profile.sqlite3` with `--save`) | `--form`, `--platform`, `--experience`, `--language`, `--detail`, `--maps on\|off`, `--save` | Collects at most 3 core onboarding choices (no compulsory privacy or map questions); `--form` returns JSON. Exits `0` or `2`. |
| `profile` | Read-only | `--project`, `--scope` | Prints saved JSON choices from `.star-code/profile.sqlite3` (or `{}`). Exits `0` or `2`. |
| `privacy [subcommand]` | Read-only (except `init-config`) | `scan`, `staged`, `git`, `text`, `archive PATH`, `gate`, `init-config`; optional `--json`, `--reveal`, `--private-terms-stdin`, `--staged`, `--destination`, `--text-file`, `--archive`, `--base-ref`, `--target-ref`, `--no-history`, `--require-git` | Runs local deterministic privacy checks with redacted reports by default; bare `privacy` routes `skills/code-privacy/SKILL.md`. Exits `0` clean, `3` held/blocked, `2` error. |
| `explain FILE FIRST LAST` | Read-only | `--explanation` | Prints exact lines (refusing files/selections containing keys, credentials, local paths, private URLs, personal emails, or configured private terms) + explanation prompt. Exits `0` or `2`. |
| `learn [FILE]` | Read-only | `--first`, `--last`, `--form`, `--guess`, `--skip` | Optional ungraded snippet challenge on safe project source. Exits `0` or `2`. |
| `workflow <action>` | Read-only (`status`, `morning`, `admit`, `handoff`) or atomic SQLite write | `init`, `privacy-init`, `privacy-incident`, `privacy-resolve`, `privacy-disclosure`, `privacy-disclosure-revoke`, `map-config`, `grant`, `task`, `admit`, `finish`, `pause`, `resume`, `revoke`, `criterion`, `check`, `finding`, `disposition`, `revision`, `signoff`, `handoff`, `morning`, `status` | JSON snapshot or decision. `admit` exits `0` allowed, `3` held; errors exit `2`. |
| `audit instructions\|shortcuts` | Read-only | `--project`, `--scope` | JSON inventory of instruction files/duplicates/broken links or `shortcut:` debt markers. Exits `0` or `2`. |
| `status` | Read-only | `--project`, `--scope` | Prints workflow JSON snapshot or plain message if uninitialized. Exits `0` or `2`. |
| `update` / `upgrade` / `versions` | `update` & `versions` read-only; `upgrade`/`versions --select --apply` writes managed files | `--adapter`, `--catalog`, `--select`, `--apply`, `--preview-token`, `--cancel`, `--merge-instructions`, `--form`, `--json` | Official HTTPS/catalog check, preview-bound transition, and verified automatic rollback. Exits `0` success, `1` failure/blocked, `2` invalid scope. |
| `<skill-command>` | Read-only | `design`, `structure`, `clean`, `test`, `review`, `bounds`, `hygiene`, `compression`, `quality` | Prints active 3 foundations + target skill instructions. Exits `0` or `2`. |

**Minimal verified CLI examples (synthetic data):**

```sh
python3 -B starcode.py --project examples explain count.py 1 2
python3 -B starcode.py --project . privacy gate --json
python3 -B starcode.py --project . audit instructions
```

---

## 2. Local Privacy Scanner (`shared/privacy.py`) — Stable Core

All functions operate locally with zero network calls and zero telemetry. Matched values are redacted (`[REDACTED:<category>:<hash8>]`) unless `reveal=True` is explicitly passed.

- `policy_digest(bundle: Path | None = None) -> str`
  - **Contract:** Returns SHA-256 hex digest of canonical `skills/code-privacy/SKILL.md`. Raises `ValueError` if missing or symlinked.
- `load_private_config(project: Path, extra_terms=()) -> dict`
  - **Contract:** Read-only loader for optional `.star-code/privacy.json` (`format: 1`). Rejects symlinks and hard-linked files (`st_nlink != 1`); warns on broad POSIX permissions.
- `init_local_config(project: Path) -> dict`
  - **Contract:** Creates `.star-code/privacy.json` with mode `0600` using `O_CREAT | O_EXCL` only when absent; preserves any existing file untouched.
- `redact_value(value: str, category: str) -> str` / `contains_raw_sensitive(text: str, private_terms=()) -> bool` / `check_sensitive_filename(rel_path, config, ...) -> list[dict]`
  - **Contract:** Deterministic redaction tagger and raw-sensitive guard used by the workflow journal to reject unredacted personal data or tokens.
- `is_safe_noreply_email(email: str, allowed_emails=None) -> bool` / `is_synthetic_email(email: str) -> bool`
  - **Contract:** Classifies `noreply@local`, recognized provider noreply domains, explicit local allowlists, and RFC 2606 synthetic placeholder domains.
- `scan_text(text, *, label="text", surface="publication-text", exposure="current", config=None, reveal=False) -> dict`
- `scan_files(project, *, scope=".", config=None, reveal=False) -> dict`
- `scan_staged(project, *, config=None, reveal=False) -> dict`
- `scan_git(project, *, config=None, reveal=False, base_ref=None, target_ref="HEAD", check_history=True) -> dict`
- `scan_archive(archive_path, *, config=None, reveal=False) -> dict`
- `gate_publication(project, *, scope=".", revision=None, destination=None, check_files=True, check_staged=False, check_git=True, check_history=True, require_git=False, base_ref=None, target_ref="HEAD", text_inputs=(), archive_paths=(), extra_terms=(), reveal=False, disclosures=()) -> dict`
  - **Contract:** Fail-closed publication gate. Returns `decision` in `{"allowed", "held", "held-review", "blocked-incident"}`, `ok: bool`, `incident_required: bool`, `confirmed`, `suspected`, `coverage` (`scanned`, `skipped`, `unavailable`), `limitations`, `host_data_note`, and `recommended_next_steps`.
  - **Ownership & Thread Safety:** Stateless read-only queries (except `init_local_config`, which uses exclusive `O_EXCL` creation); safe for concurrent read-only calls.

**Minimal verified Python example:**

```python
from pathlib import Path
from shared.privacy import scan_text

report = scan_text("Author: Star Code <noreply@local>", label="sample")
assert report["confirmed"] == []
assert report["benign_count"] == 0  # noreply@local has no TLD dot
```

---

## 3. Workflow & Privacy Incident Journal (`shared/workflow.py`, `shared/authority.py`, `shared/evidence.py`) — Stable Core

- `shared.workflow.run(project: Path | str, command: str, payload: dict | None = None) -> dict`
  - **Commands:** `"init"`, `"apply"`, `"admit"`, `"status"`, `"handoff"`, `"morning"`.
  - **Ownership & Atomicity:** Uses SQLite `BEGIN IMMEDIATE` transactions, `APPLICATION_ID = 1396918086`, `FORMAT = 1`, `expected_sequence` optimistic concurrency control, and hard-link staging on creation. Rejects symlinked project roots and pre-existing sidecars (`-journal`, `-wal`, `-shm`).
  - **Authority Events (`shared/authority.py`):** `privacy-init`, `privacy-incident`, `privacy-resolve`, `privacy-disclosure`, `privacy-disclosure-revoke`, `map-config`, `grant`, `task`, `finish`, `pause`, `resume`, `revoke`.
  - **Evidence Operations (`shared/evidence.py`):** `criterion`, `check`, `finding`, `disposition`, `revision`, `signoff`.
  - **Error Contract:** Raises `ValueError`, `OSError`, or `sqlite3.Error` on invalid input, stale sequence, missing worker privacy ack, active privacy incident, or storage violation without partial commits. `admit` never raises for policy holds—it returns `{"decision": "held", "reason": "..."}`.

---

## 4. Installer, Adapters, Packager & Release Lifecycle — Stable Core

- `install.apply(project: Path, adapter: str, files: dict[str, bytes], operation: str, *, merge_instructions: bool = False) -> dict`
  - **Operations:** `"preview"`, `"install"`, `"upgrade"`, `"uninstall"`.
  - **Concurrency & Recovery:** Acquires an exclusive per-project lock (`fcntl.flock` / Windows mutex), validates signed `.star-code-install-<adapter>.json` receipts, guards against symlinks/cross-filesystem writes, and rolls back automatically if an upgrade fails mid-write.
  - **CLI:** `python3 -B install.py preview|install|upgrade|uninstall <adapter> PROJECT [--merge-instructions] [--foundations-only]`.
- `adapters.<name>.render(bundle: Path, *, include_onboarding: bool = True) -> dict[str, bytes]`
  - **Adapters:** `antigravity`, `chatgpt`, `claude`, `opencode`, `manual` (listed in `adapters/registry.json`).
  - **Contract:** Pure deterministic read-only render of `bundle` into `{project_relative_path: bytes}`. Always loads all three foundations in canonical order (`code-privacy`, `code-bounds`, `plain-english`), including when `include_onboarding=False`.
- `adapters.common.foundations_for(bundle=None) -> tuple[str, ...]` / `foundation_text(skill_root, bundle=None) -> str` / `core_files(bundle, destination) -> dict[str, bytes]` / `skill_files(bundle, destination) -> dict[str, bytes]`
  - **Contract:** Single canonical source of truth reading `shared/commands.json`.
- `pack.source(root: Path, deny=()) -> dict[str, bytes]` / `pack.archive_bytes(members) -> bytes` / `pack.verify(data, members, deny=(), strict_repro=False) -> None`
  - **Contract:** Deterministic archive builder/verifier reading `package-files.json`, enforcing UTF-8 text, privacy pattern checks, normalized timestamps `(1980,1,1,0,0,0)`, and exact `MANIFEST.sha256`.
- `shared.releases.check_update(project, *, adapter=None, catalog=None) -> dict` / `list_versions(...) -> dict` / `change_version(project, target_version=None, *, adapter=None, catalog=None, approve=False, preview_token=None, cancel=False, merge_instructions=False) -> dict`
  - **Contract:** Official-URL-only release checks, exact size + SHA-256 + `MANIFEST.sha256` + MIT `LICENSE` verification, preview-token binding, pre-v0.3 privacy limitation disclosures, preservation of `.star-code/profile.sqlite3`, `.star-code/workflow.sqlite3`, and `.star-code/privacy.json`, and verified automatic rollback on failure.
