# Star Code Privacy Transparency (`v0.4-experimental` / `0.4.0-experimental.1`)

This document explains exactly how Star Code's **Code Privacy** foundation and local privacy scanner work on `v0.4-experimental`, what data they inspect or store, what they never transmit, what limits remain, and how anyone can reproduce the checks offline.

## Plain-English Summary

- **First-loaded foundation:** Introduced in v0.3 and carried forward in `v0.4-experimental`, **Code Privacy** is the eleventh canonical skill and the **first** mandatory foundation loaded on every supported host (Google Antigravity, Claude local and desktop upload, ChatGPT/Codex, OpenCode, and Manual import), including `--foundations-only` mode—before Code Bounds and Plain English.
- **Zero telemetry or external scanning:** Star Code collects no telemetry, sends no analytics, uploads no code or findings, uses no third-party packages, and runs every privacy check strictly locally with Python 3.9+'s standard library.
- **Anonymous publication by default:** Autonomous work defaults to an owner-verified pseudonym or organization name with a privacy-safe noreply address. Permission to commit, push, or publish never grants permission to disclose personal identity.
- **Fail-closed publication gate:** Before outward actions, `starcode.py --project . privacy gate` checks files, filenames, staged changes, Git author **and** committer metadata, commit messages, co-author trailers, branch/tag refs, reachable Git history (including merge commits), draft PR/issue/release text, and ZIP archives. It never trusts incremental caches; if a required check fails or cannot run, publication is held.
- **Project-wide incident pause:** Ambiguous matches are surfaced as `suspected` for local review without panicking. A **confirmed** leak pauses the entire affected project in `.star-code/workflow.sqlite3`—halting supervisors, swarm workers, late-joining workers, and automations while preserving unfinished work and evidence until explicit owner direction, verified remediation, and an explicit resume decision.

---

## Exact Data Handling Inventory

| Dimension | Behavior |
| --- | --- |
| **Inputs read** | Project-relative UTF-8 text files and filenames inside the approved scope; staged Git diffs/names (`git -c core.quotepath=false diff --cached`); local Git config (`user.name`, `user.email`), ambient `GIT_AUTHOR_*`/`GIT_COMMITTER_*` overrides, branch/tag names, annotated tagger metadata/messages, and reachable commit headers/messages/trailers plus bounded added commit diffs (`git diff-tree -m`); optional user-supplied draft text (`--file` / stdin); optional log input for `condense` (refusing `.star-code/*`, `.env*`, and sensitive credential/key filenames); optional ZIP archive members (stream-capped against ZIP bombs) and comments; optional local `.star-code/privacy.json` or `--private-terms-stdin`. |
| **Processing** | Pure local deterministic matching in [`shared/privacy.py`](shared/privacy.py) separating `confirmed` findings (configured private terms, private keys, high-confidence tokens, local user paths, private document URLs, non-noreply emails outside license attribution, unsafe/missing Git identities, sensitive filenames, labeled phone/street values), `suspected` matches (unlabeled phone/street/secret-assignment heuristics), and `benign` entries (recognized license/copyright attribution, safe provider noreply addresses, RFC 2606 synthetic example domains). When `condense --redact` runs, `scrub_text_for_condenser` scrubs full multi-line PEM/OpenSSH key blocks, credentials, suspected secrets, phone/address patterns, local paths, private URLs, personal emails, and Unicode NFKC/NFD `private_terms`, and verifies zero residual `scan_text` hits before returning. |
| **Local storage** | Read-only by default. Optional `.star-code/privacy.json` (mode `0600`, created only on explicit `privacy init-config`, kept out of Git and never packaged). Optional `.star-code/privacy-cache.json` (mode `0600`, created only on explicit `privacy scan --incremental`, keyed by SHA-256 of project-relative paths alongside `policy_digest`, `config_digest`, and `scanner_digest`, storing only clean file hashes, sizes, mtimes, and `benign_count`—zero raw paths, dirty files, or private terms—written atomically via `O_EXCL` temp files and never trusted by `privacy gate`). Project workflow state in `.star-code/workflow.sqlite3` (including `/starcode-pass` `pass-record` entries) fails closed on invalid `.star-code/privacy.json` and rejects raw emails, credentials, suspected secrets, keys, local paths, private URLs, labeled/unlabeled phones and addresses, and configured local private terms across authority/privacy/grant/map/pass fields (holding all authority and evidence writes including `revision` and `signoff` while any privacy incident is active). |
| **Retention & deletion** | All local files (`.star-code/profile.sqlite3`, `.star-code/workflow.sqlite3`, `.star-code/privacy.json`, `.star-code/privacy-cache.json`) remain strictly inside the user's project `.star-code/` folder and are hash-verified and preserved during Star Code upgrades/rollbacks. Removing them is entirely under the project owner's control. |
| **Outputs** | Redacted reports by default (`[REDACTED:<category>:<hash8>]`) listing affected repository, path/ref/commit, category, `current` vs `historical` exposure, evidence, coverage (`scanned`, `skipped`, `unavailable`), limitations, and next steps. Raw values appear only when the verified owner explicitly passes `--reveal` in a private session. |
| **Network behavior** | `shared/privacy.py` and `shared/efficiency.py` make **zero** network calls and import no networking modules. Only explicit user-invoked release commands (`update`/`upgrade`/`versions` in `shared/releases.py`) contact official Star Code GitHub Pages/Releases URLs. |
| **Third-party dependencies** | **None.** Python 3.9+ standard library only. |

---

## Local Scanner vs Host AI Provider Data Handling

Star Code's local scanner runs entirely on your computer and never transmits scanned files, private terms, or findings anywhere. However, any text you paste into—or allow your coding assistant to read inside—an AI host session (Google Antigravity, Claude, ChatGPT/Codex, OpenCode, or another model provider) is still subject to **that host AI provider's own privacy policy, data retention, and network transport**. Star Code cannot alter or audit your host provider's cloud handling.

---

## Honest Limitations & Host Enforcement Boundaries

1. **No automatic host or Git hooks:** Star Code installs no automatic Git hooks, background monitors, or OS sandboxes. Foundation instructions are model-honored guidance backed by deterministic CLI checks (`privacy gate`) and coordinator journal records (`workflow.sqlite3`). Third-party tools run outside Star Code are not automatically blocked unless you explicitly wire your own local Git hook or remote repository check.
2. **Unknown personal strings:** Pattern matching cannot know an unconfigured personal name or handle unless you add it privately to `.star-code/privacy.json` or pass it via `--private-terms-stdin`.
3. **Skipped surfaces:** Binary files, images, screenshots, non-UTF-8 blobs, symlinks, excluded cache/dependency folders (`node_modules`, `__pycache__`, `.venv`, `venv`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`), and files exceeding 1 MiB are not text-parsed and are explicitly listed under `coverage.skipped`. Historical commit diff scans cap cumulative diff size at 16 MiB and ZIP archive scans cap cumulative uncompressed reads at 32 MiB / 4,096 members, failing closed (`coverage.unavailable`) if exceeded.
4. **Hosting account identity:** Using a pseudonymous Git author/committer name and provider noreply email protects Git metadata, **not** the underlying ownership or billing identity of a public hosting account.
5. **Historical & remote exposure:** Deleting a file in a current commit does not erase prior Git commits, published PR refs, forks, or remote caches. Always check reachable history (`privacy git`) and verify remote refs separately after authorized remediation.

---

## Independently Reproducible Verification (Offline, Synthetic Data Only)

Anyone can verify Star Code's privacy implementation locally without installing it or enabling network access:

```sh
# 1. Run the privacy and experimental efficiency acceptance suites (synthetic fixtures only)
python3 -B -m unittest tests/test_privacy.py tests/test_efficiency.py -v

# 2. Run the full offline test suite and deterministic benchmark harness
python3 -B -m unittest discover -s tests -v
python3 -B tests/synthetic_bench.py --mode deterministic

# 3. Verify reproducible bundle integrity and public website/archive parity
python3 -B pack.py verify --strict-repro docs/star-code-beta.zip
python3 -B tools/check_public.py .

# 4. Run Star Code's own local privacy gate against this repository, history, and archive
python3 -B starcode.py --project . privacy gate --archive docs/star-code-beta.zip --json
```

---

## Independent Privacy Review History

- **v0.3 Independent Gemini Privacy Review (`PASS FOR OWNER RELEASE REVIEW`):** Read-only audit by an independent Gemini privacy reviewer scoped strictly to the sanitized Star Code v0.3 repository and synthetic fixtures, covering `shared/privacy.py`, `shared/authority.py`, `shared/workflow.py`, `shared/evidence.py`, `shared/releases.py`, `starcode.py`, `install.py`, `pack.py`, all 5 adapters, all 11 skills, `tests/test_privacy.py`, and public documentation/site files. All 10 material and 6 hardening findings from Round 1 (historical commit diff scanning, incident evidence lock, Unicode `_sanitize_label`, exact-fingerprint disclosures, multi-incident pause tracking, `incident_assessment` bounds, ZIP-bomb caps, quotepath-safe diff parsing, dynamic synthetic test fixtures, and `source_selection` root config checks) were remediated and re-verified fixed in Round 2.
- **v0.4-experimental Adversarial Hardening:** Experimental features (`condense`, `starcode-pass`, `map-index`, `privacy scan --incremental`, `workflow pass-record`, and `handoff-summary`) remain on the `Experimental` channel pending formal independent release sign-off, with local regression coverage in `tests/test_efficiency.py` and `tests/test_privacy.py`.
