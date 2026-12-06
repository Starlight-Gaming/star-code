# Star Code Internal Code Map (`v0.4-experimental` / `0.4.0-experimental.1`)

Contributor architecture map for navigating Star Code's **Experimental** branch modules, ownership boundaries, data/privacy boundaries, and verification targets. For caller-facing public contracts, see [`API_MAP.md`](API_MAP.md). For privacy design and independent review details, see [`PRIVACY.md`](PRIVACY.md).

## Orientation & Architecture Layers

Star Code has zero third-party runtime dependencies (Python 3.9+ standard library only) and is organized into six clean layers:

1. **Canonical Skills (`skills/<skill-id>/`):** Eleven Markdown playbooks plus on-demand `references/` and `CHANGELOG.md`. Three always-loaded foundations (`code-privacy` first, then `code-bounds` and `plain-english`) and eight on-demand specialists.
2. **Shared Runtime (`shared/`):** Single command/foundation registry (`shared/commands.json`), local privacy scanner (`shared/privacy.py`), local efficiency & `/starcode-pass` engine (`shared/efficiency.py`), transactional workflow journal (`shared/workflow.py`, `shared/authority.py`, `shared/evidence.py`), JSON schemas, and official release manager (`shared/releases.py`).
3. **Portable CLI & Installer (`starcode.py`, `install.py`, `pack.py`):** Project-scoped CLI facade, atomic receipt-backed project installer/upgrader/uninstaller, and deterministic release ZIP builder/verifier.
4. **Host Adapters (`adapters/`):** Pure read-only renderers projecting the canonical bundle onto Google Antigravity, Claude (local + desktop upload), ChatGPT/Codex, OpenCode, and Manual Markdown import.
5. **Public Site & Release Tools (`docs/`, `tools/`):** Static GitHub Pages site (`docs/index.html`, `docs/code.html`), SHA-256-verified in-browser ZIP source reader (`docs/code.js`), release catalog (`docs/releases.json`), setup helper (`docs/install-star-code.py`), three-channel Pages staging (`tools/stage_testing_site.py`, `.github/workflows/pages.yml`), strict public auditor (`tools/check_public.py`), and offline kit packager (`tools/pack_manual.py`).
6. **Verification Suite (`tests/`):** Isolated disposable unit, adapter, workflow, privacy, efficiency, upgrade/rollback, surface-gate, and deterministic benchmark tests using synthetic data only.

---

## Module & File Index

### Root Entry Points & Metadata

| File | Responsibility | Key Symbols |
| --- | --- | --- |
| `starcode.py` | Portable project CLI facade (onboarding, profile, `/starcode-pass`, `context-digest`, `map-index`, `condense`, explain, learn, privacy scanner, workflow wrapper, audits, release commands) | `FOUNDATIONS`, `main`, `parser_for`, `onboarding`, `source_selection`, `explain`, `learn_challenge`, `run_privacy_cli`, `run_workflow_cli`, `run_release_cli`, `audit_instructions`, `audit_shortcuts` |
| `install.py` | Atomic, hard-link-staged, receipt-verified project installer, upgrader (with rollback), and uninstaller | `apply`, `inspect_plan`, `prepare_record`, `install_files`, `upgrade_files`, `remove_files`, `main` |
| `pack.py` | Reproducible release ZIP builder and verifier with manifest digest and build-time privacy checks | `source`, `archive_bytes`, `verify`, `inspect_text`, `digest`, `main` |
| `plugin.json` | Canonical package manifest (`name`, `version: "0.4.0-experimental.1"`, `license: "MIT"`) | — |
| `package-files.json` | Sorted allowlist of exact files packaged into `docs/star-code-beta.zip` | — |
| `LICENSE` | MIT License shipped in bundle and every adapter output | — |
| `API_MAP.md` / `CODE_MAP.md` / `PRIVACY.md` | Public API map, internal code map, and Code Privacy transparency record | — |

### Shared Runtime (`shared/`)

| File | Responsibility | Key Symbols |
| --- | --- | --- |
| `shared/commands.json` | Single canonical source of truth for version (`0.4.0-experimental.1`), ordered `foundations` (`["code-privacy", "code-bounds", "plain-english"]`), and 17 command routes (including `starcode-pass`; still 11 canonical skills) | — |
| `shared/efficiency.py` | Experimental offline `/starcode-pass` read-only inventory/diff engine, verified session `context_digest`, sanitized `map_index` stale-path lookup, and local reversible zero-inflation `condense_output` | `context_digest`, `map_index`, `condense_output`, `starcode_pass_inventory`, `compare_passes` |
| `shared/privacy.py` | Offline local privacy scanner, redaction engine, opt-in SHA-256-keyed incremental cache (`scan_files(..., incremental=True)`), Git identity/history/ref/trailer auditor, archive/text scanner, and fail-closed full live publication gate | `policy_digest`, `load_private_config`, `init_local_config`, `redact_value`, `scrub_text_for_condenser`, `contains_raw_sensitive`, `check_sensitive_filename`, `is_safe_noreply_email`, `is_synthetic_email`, `scan_text`, `scan_files`, `scan_staged`, `scan_git`, `scan_archive`, `gate_publication` |
| `shared/workflow.py` | SQLite transactional workflow coordinator (`FORMAT = 1`, `APPLICATION_ID = 1396918086`), including read-only `handoff-summary` (with effective grant/incident status and exclusions) and `passes` | `run`, `main`, `FOUNDATIONS`, `SKILLS` |
| `shared/authority.py` | Scope grants, task ownership, worker privacy handshake, project-wide privacy incident pause/resolve, explicit disclosures, default-on map config, and sanitized `pass-record` events | `EVENTS`, `ensure_state_defaults`, `apply`, `admit` |
| `shared/evidence.py` | Acceptance criteria, checks, root-cause findings, dispositions, revision invalidation, and sign-off (including opt-in `require_recheck`) | `OPERATIONS`, `apply` |
| `shared/releases.py` | Official HTTPS catalog/release checks (excluding `experimental` builds from default `update`/`upgrade` and `latest` tags), preview-token binding, compatibility/downgrade privacy disclosures, `.star-code/*` preservation, and verified rollback | `check_update`, `list_versions`, `change_version`, `detect_installations`, `load_receipt`, `load_catalog`, `parse_version`, `parse_python_version` |
| `shared/protocol.md` | Shared multi-skill workflow guide, worked JSON sequence, and `/starcode-pass` read-only assessment protocol | — |
| `shared/*.schema.json` | JSON Schemas for `scope`, `evidence`, and `handoff` (`0.4.0-experimental.1`, 11 skills, 3 foundations) | — |

### Adapters (`adapters/`)

| File | Responsibility | Key Symbols |
| --- | --- | --- |
| `adapters/common.py` | Canonical foundation loader, runtime core copier, skill/reference selector, and onboarding text helper | `foundations_for`, `foundation_text`, `onboarding_text`, `core_files`, `skill_files` |
| `adapters/antigravity.py` | Workspace plugin renderer (`.agents/plugins/star-code/`, startup `AGENTS.md` rule, 17-route `/star-code` dispatcher) | `render` |
| `adapters/claude.py` | Local `.claude/` projection (11 skills, 16 `star-*.md` + `starcode-pass.md` commands) + desktop upload archive (`star-code.zip`) + `project-instructions.txt` | `render` |
| `adapters/chatgpt.py` | Codex/ChatGPT local marketplace (`marketplace.json`), `plugins/star-code/`, and root `AGENTS.md` | `render` |
| `adapters/opencode.py` | OpenCode v2 `.opencode/skills/`, `.opencode/commands/*.md` (16 `star-*.md` + `starcode-pass.md`), and root `AGENTS.md` | `render` |
| `adapters/manual.py` | Portable `star-code/` folder and `START.md` copy-paste guide | `render` |
| `adapters/registry.json` & `adapters/*.md` | Adapter allowlist and host-specific installation/verification guides | — |

### Canonical Skills (`skills/`)

- **Foundations (loaded in exact order on every request, including `--foundations-only`):**
  1. `skills/code-privacy/` (`skills/code-privacy/SKILL.md`, `skills/code-privacy/references/publication-gate.md`, `skills/code-privacy/references/incident-response.md`)
  2. `skills/code-bounds/` (`skills/code-bounds/SKILL.md`, `skills/code-bounds/references/authority.md`)
  3. `skills/plain-english/` (`skills/plain-english/SKILL.md`, `skills/plain-english/references/responses.md`)
- **Specialists (loaded on demand):** `cross-code`, `code-design`, `code-structure`, `clean-code`, `code-tester`, `code-requests`, `code-hygiene`, `code-compression`.

### Public Site & Release Tools (`docs/`, `tools/`, `.github/`)

| File | Responsibility |
| --- | --- |
| `docs/index.html`, `docs/style.css` | Public landing page with interactive beginner examples, prominent Code Privacy transparency & API/Code Map sections, and install prompt |
| `docs/code.html`, `docs/code.js` | Verified in-browser source viewer (checks exact SHA-256 of `docs/star-code-beta.zip` before unpacking) |
| `docs/install.js`, `docs/examples.js` | Interactive tab/copy/drag controls and 3-question onboarding demo |
| `docs/install-star-code.py`, `docs/install.txt`, `docs/install-prompt.txt` | Pinned isolated installer helper and one-prompt install recipe |
| `docs/releases.json` | Official SHA-256-pinned release catalog (`v0.4-experimental`, `v0.3`, `v0.2.1`, `v0.2`, `0.1.0-beta.3`, `0.1.0-beta.2`) |
| `tools/stage_testing_site.py` & `tools/test_stage_testing_site.py` | Unified three-channel GitHub Pages staging tool (`/` Stable, `/testing/` Testing, `/experimental/` Experimental) and offline loopback verification suite |
| `tools/check_public.py` | Strict public checkout, archive, CSP/HTML allowlist, digest parity, and privacy auditor (map drift audited in `tests/test_privacy.py`) |
| `tools/pack_manual.py` | Reproducible offline kit builder for Antigravity, Claude Code, Codex, and OpenCode |
| `.github/workflows/pages.yml` | Automated three-channel GitHub Pages workflow staging `main`, `Testing`, and `Experimental` |

---

## Data, Storage, Network & Privacy Boundaries

- **Local files read/written inside a target project:**
  - `.star-code/profile.sqlite3` (only created/updated when the owner runs `start --save`).
  - `.star-code/workflow.sqlite3` (only created/updated via `workflow init` / `apply`; stores `/starcode-pass` records in the same journal and rejects raw emails, credentials, suspected secrets, private keys, private URLs, local paths, phones/addresses, and configured private terms).
  - `.star-code/privacy.json` (optional user-local config created only by `privacy init-config` with mode `0600`; never shipped in bundles or adapters; protected during upgrades/rollbacks).
  - `.star-code/privacy-cache.json` (optional mode-`0600` non-sensitive file-hash cache created only by `privacy scan --incremental`, keyed by SHA-256 of project-relative paths alongside `policy_digest`, `config_digest`, and `scanner_digest`; stores zero raw paths, private terms, or findings, is preserved during upgrades/rollbacks, and is never trusted by `privacy gate`).
  - `.star-code-install-<adapter>.json` (signed installation receipt managed by `install.py` and `shared/releases.py`).
- **Outbound network access:**
  - `shared/privacy.py`, `shared/efficiency.py`, `shared/workflow.py`, `shared/authority.py`, `shared/evidence.py`, `install.py`, `pack.py`, `adapters/*`, and all skills perform **zero** network calls.
  - Only explicit user-invoked release commands (`update`, `upgrade`, `versions` in `shared/releases.py`, and `docs/install-star-code.py`) make HTTPS GET requests strictly to `https://starlight-gaming.github.io/star-code/` and `https://github.com/Starlight-Gaming/star-code/releases/download/` (with redirect restriction to GitHub's release CDN).
- **Host boundary:** Star Code installs no Git hooks, background daemons, or host interceptor plugins automatically. Technical isolation depends on the host environment and OS permissions.

---

## Subsystem-to-Verification Matrix

| Subsystem | Verification Command |
| --- | --- |
| Code Privacy scanner, worker handshake, incident pause & default maps | `python3 -B -m unittest tests/test_privacy.py -v` |
| Experimental `/starcode-pass`, incremental privacy cache, map-index & output condenser | `python3 -B -m unittest tests/test_efficiency.py -v && python3 -B tests/efficiency_bench.py` |
| Workflow journal, grants, evidence, concurrency & worked protocol | `python3 -B -m unittest tests/test_workflow.py -v` |
| All 5 adapters & `--foundations-only` parity | `python3 -B -m unittest tests/test_antigravity.py tests/test_chatgpt.py tests/test_claude.py tests/test_opencode.py tests/test_package.py -v` |
| Installer, rollback, learning game & release lifecycle | `python3 -B -m unittest tests/test_install.py tests/test_overhaul.py tests/test_v02.py -v` |
| Surface consistency, MIT license, startup budgets & doc commands | `python3 -B -m unittest tests/test_surface_gate.py -v` |
| Full offline unit suite | `python3 -B -m unittest discover -s tests -v` |
| Deterministic benchmark scenarios | `python3 -B tests/synthetic_bench.py --mode deterministic` |
| Reproducible bundle & public site/privacy audit | `python3 -B pack.py verify --strict-repro docs/star-code-beta.zip && python3 -B tools/check_public.py .` |
| Self-scan of Star Code's own repo, history & release ZIP | `python3 -B starcode.py --project . privacy gate --archive docs/star-code-beta.zip --json` |
