# Star Code Public API Map (`v0.4-experimental` / `0.4.0-experimental.1`)

Quick orientation for callers, integrators, and host environments using Star Code's portable CLI and Python modules on the **Experimental** channel. For internal implementation layout, file ownership, and verification matrices, see [`CODE_MAP.md`](CODE_MAP.md). For privacy data handling and enforcement boundaries, see [`PRIVACY.md`](PRIVACY.md).

## Stability Tiers

- **Stable Core:** Portable CLI commands, adapter render contracts, installer lifecycle, local privacy scanner, workflow journal `FORMAT = 1` events, and release verification APIs (carried over from verified `v0.3`).
- **Experimental (Active Development — Not Formally Tested or Audited):** `/starcode-pass` coordinated read-only assessment (`starcode-pass` CLI + `workflow pass-record` / `passes`), `context-digest`, `map-index`, local reversible `condense`, `privacy scan --incremental` non-sensitive file-hash cache, `workflow handoff-summary`, and experimental channel release guards in `shared/releases.py`.
- **Internal-Only:** Private helper functions prefixed with `_` across `shared/`, `adapters/`, `install.py`, and `starcode.py`; not intended for external callers.

---

## 1. Portable CLI (`starcode.py`) — Stable Core

Run with Python 3.9+ standard library only (`python3 -B starcode.py --project PROJECT ...`). Never executes target project code.

| Command | Mode | Inputs / Flags | Output & Exit Codes |
| --- | --- | --- | --- |
| `ask [request]` | Read-only | `--intent new-project\|ongoing`, `--scope`, `--revision`, `--mode`, `--constraint`, `--output` | Prints active foundation order (`code-privacy`, `code-bounds`, `plain-english`) and routing guidance. Exits `0` (or `2` on invalid input). |
| `start [goal]` | Read-only (or writes `.star-code/profile.sqlite3` with `--save`) | `--form`, `--platform`, `--experience`, `--language`, `--detail`, `--maps on\|off`, `--save` | Collects at most 3 core onboarding choices (no compulsory privacy or map questions); `--form` returns JSON. Exits `0` or `2`. |
| `profile` | Read-only | `--project`, `--scope` | Prints saved JSON choices from `.star-code/profile.sqlite3` (or `{}`). Exits `0` or `2`. |
| `privacy [subcommand]` | Read-only (except `init-config` and opt-in `scan --incremental`) | `scan [--incremental]`, `staged`, `git`, `text`, `archive PATH`, `gate`, `init-config`; optional `--json`, `--reveal`, `--private-terms-stdin`, `--staged`, `--destination`, `--text-file`, `--archive`, `--base-ref`, `--target-ref`, `--no-history`, `--require-git` | Runs local deterministic privacy checks with redacted reports by default; `gate` always runs a full live scan before publication. Exits `0` clean, `3` held/blocked, `2` error. |
| `starcode-pass` | Strictly read-only (`writes_performed: 0`) | `--mode quick\|comprehensive\|followup`, `--previous-pass PASS_ID`, `--json` | Coordinated read-only project inventory, coverage limits, specialist recommendations, optional previous-pass diff (`resolved`, `unchanged`, `new`, `regressed`), and roadmap offer. Exits `0` or `2`. |
| `context-digest` | Read-only | `--project`, `--scope`, `--json` | Compact verified session digest (version, foundation order, privacy policy digest, revision, map hashes/opt-out, incident status). Exits `0` or `2`. |
| `map-index` | Read-only | `--query TERM`, `--no-verify`, `--json` | Searches `API_MAP.md` and `CODE_MAP.md` while checking live disk paths (`verified_paths` vs `stale_paths`) and honoring `--maps off`. Exits `0` or `2`. |
| `condense` | Local reversible read-only | `--file PATH` (or stdin), `--max-lines N`, `--redact`, `--json` | Collapses repeated passing/progress log noise while preserving errors, warnings, exit codes, counts, and negations verbatim. Exits `0` or `2`. |
| `explain FILE FIRST LAST` | Read-only | `--explanation` | Prints exact lines (refusing files/selections containing keys, credentials, local paths, private URLs, personal emails, or configured private terms) + explanation prompt. Exits `0` or `2`. |
| `learn [FILE]` | Read-only | `--first`, `--last`, `--form`, `--guess`, `--skip` | Optional ungraded snippet challenge on safe project source. Exits `0` or `2`. |
| `workflow <action>` | Read-only (`status`, `morning`, `admit`, `handoff`, `handoff-summary`, `passes`) or atomic SQLite write | `init`, `privacy-init`, `privacy-incident`, `privacy-resolve`, `privacy-disclosure`, `privacy-disclosure-revoke`, `map-config`, `pass-record`, `passes`, `handoff-summary`, `grant`, `task`, `admit`, `finish`, `pause`, `resume`, `revoke`, `criterion`, `check`, `finding`, `disposition`, `revision`, `signoff`, `handoff`, `morning`, `status` | JSON snapshot or decision. `admit` exits `0` allowed, `3` held; errors exit `2`. |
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
- `scan_files(project, *, scope=".", config=None, reveal=False, incremental=False, bundle=None) -> dict`
  - **Contract:** Full live scan by default; `incremental=True` reuses mode-`0600` `.star-code/privacy-cache.json` storing only non-sensitive file hashes and policy/config digests (never dirty entries or private values) for ordinary local checks.
- `scrub_text_for_condenser(text, *, config=None) -> str`
  - **Contract:** Locally replaces matched credentials, keys, local paths, private URLs, personal emails, and configured private terms with `[REDACTED:...]` markers.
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
  - **Commands:** `"init"`, `"apply"`, `"admit"`, `"status"`, `"handoff"`, `"handoff-summary"`, `"morning"`, `"passes"`.
  - **Ownership & Atomicity:** Uses SQLite `BEGIN IMMEDIATE` transactions, `APPLICATION_ID = 1396918086`, `FORMAT = 1`, `expected_sequence` optimistic concurrency control, and hard-link staging on creation. Rejects symlinked project roots and pre-existing sidecars (`-journal`, `-wal`, `-shm`).
  - **Authority Events (`shared/authority.py`):** `privacy-init`, `privacy-incident`, `privacy-resolve`, `privacy-disclosure`, `privacy-disclosure-revoke`, `map-config`, `pass-record`, `grant`, `task`, `finish`, `pause`, `resume`, `revoke`.

---

## 3B. Local Efficiency & `/starcode-pass` (`shared/efficiency.py`) — Experimental

Strictly offline, standard-library-only utilities with zero writes during read-only inspection and zero network calls:

- `context_digest(project: Path, scope: Path, bundle: Path) -> dict`
  - **Contract:** Read-only session digest over installed version, foundation order, privacy policy digest, Git revision, map hashes/opt-out state, and incident status.
- `map_index(project: Path, scope: Path, *, query=None, verify_paths=True) -> dict`
  - **Contract:** Read-only lookup across `API_MAP.md` and `CODE_MAP.md` verifying referenced paths exist on disk (`stale_paths` reported loudly) and respecting `--maps off`.
- `condense_output(text: str, *, max_lines=60, redact=False, config=None) -> dict`
  - **Contract:** Reversibly collapses consecutive repeated/passing-noise lines while retaining errors, warnings, exit codes, summary counts, and negations verbatim.
- `starcode_pass_inventory(project: Path, scope: Path, *, mode="quick", bundle: Path, previous_pass_id=None) -> dict` / `compare_passes(previous: dict, current: dict) -> dict`
  - **Contract:** Read-only project assessment across three selectable modes (`quick`, `comprehensive`, `followup`) with explicit coverage limits, specialist recommendations, and previous-pass diffing (`resolved`, `unchanged`, `new`, `regressed`).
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
