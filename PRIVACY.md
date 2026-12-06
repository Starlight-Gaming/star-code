# Star Code Privacy Transparency (`v0.3` / `0.3.0`)

This document explains exactly how Star Code's **Code Privacy** foundation and local privacy scanner work, what data they inspect or store, what they never transmit, what limits remain, and how anyone can reproduce the checks offline.

## Plain-English Summary

- **First-loaded foundation:** In v0.3, **Code Privacy** is the eleventh canonical skill and the **first** mandatory foundation loaded on every supported host (Google Antigravity, Claude local and desktop upload, ChatGPT/Codex, OpenCode, and Manual import), including `--foundations-only` mode—before Code Bounds and Plain English.
- **Zero telemetry or external scanning:** Star Code collects no telemetry, sends no analytics, uploads no code or findings, uses no third-party packages, and runs every privacy check strictly locally with Python 3.9+'s standard library.
- **Anonymous publication by default:** Autonomous work defaults to an owner-verified pseudonym or organization name with a privacy-safe noreply address. Permission to commit, push, or publish never grants permission to disclose personal identity.
- **Fail-closed publication gate:** Before outward actions, `starcode.py --project . privacy gate` checks files, filenames, staged changes, Git author **and** committer metadata, commit messages, co-author trailers, branch/tag refs, reachable Git history, draft PR/issue/release text, and ZIP archives. If a required check fails or cannot run, publication is held.
- **Project-wide incident pause:** Ambiguous matches are surfaced as `suspected` for local review without panicking. A **confirmed** leak pauses the entire affected project in `.star-code/workflow.sqlite3`—halting supervisors, swarm workers, late-joining workers, and automations while preserving unfinished work and evidence until explicit owner direction, verified remediation, and an explicit resume decision.

---

## Exact Data Handling Inventory

| Dimension | Behavior |
| --- | --- |
| **Inputs read** | Project-relative UTF-8 text files and filenames inside the approved scope; staged Git diffs/names (`git -c core.quotepath=false diff --cached`); local Git config (`user.name`, `user.email`), ambient `GIT_AUTHOR_*`/`GIT_COMMITTER_*` overrides, branch/tag names, annotated tagger metadata/messages, and reachable commit headers/messages/trailers plus bounded added commit diffs including merge commits (`git diff-tree -m`); optional user-supplied draft text (`--file` / stdin); optional ZIP archive members (stream-capped against ZIP bombs) and comments; optional local `.star-code/privacy.json` or `--private-terms-stdin`. |
| **Processing** | Pure local deterministic matching in [`shared/privacy.py`](shared/privacy.py) separating `confirmed` findings (configured private terms, private keys, high-confidence tokens, local user paths, private document URLs, non-noreply emails outside recognized license files/attribution, unsafe/missing Git identities, sensitive filenames including symlinked sensitive filenames, labeled phone/street values), `suspected` matches (unlabeled phone/street/generic secret heuristics), and `benign` entries (recognized license/copyright attribution, safe provider noreply addresses, configured `allowed_emails` / `allowed_domains`, RFC 2606 synthetic example domains). |
| **Local storage** | Read-only by default. Optional `.star-code/privacy.json` (mode `0600`, created only on explicit `privacy init-config`, kept out of Git and never packaged). Project workflow state in `.star-code/workflow.sqlite3` fails closed if `.star-code/privacy.json` is linked, shared, or malformed, and rejects raw emails, credentials, suspected secrets, keys, local paths, private URLs, labeled or suspected phones/addresses, and configured local private terms across checked authority, privacy, grant (`decision`, `instruction`, `conditions`), and `map-config` text fields (while `task` IDs and `evidence` records enforce structural/pause rules and hold all authority and evidence writes including `revision` and `signoff` whenever any privacy incident is active). |
| **Retention & deletion** | All local files remain strictly inside the user's project `.star-code/` folder and are preserved during Star Code upgrades/rollbacks. Removing them is entirely under the project owner's control. |
| **Outputs** | Redacted reports by default (`[REDACTED:<category>:<hash8>]`) listing affected repository, path/ref/commit, category, `current` vs `historical` exposure, evidence, coverage (`scanned`, `skipped`, `unavailable`), limitations, and next steps. Raw values appear only when the verified owner explicitly passes `--reveal` in a private session. |
| **Network behavior** | `shared/privacy.py` makes **zero** network calls and imports no networking modules. Only explicit user-invoked release commands (`update`/`upgrade`/`versions` in `shared/releases.py`) contact official Star Code GitHub Pages/Releases URLs. |
| **Third-party dependencies** | **None.** Python 3.9+ standard library only. |

---

## Local Scanner vs Host AI Provider Data Handling

Star Code's local scanner runs entirely on your computer and never transmits scanned files, private terms, or findings anywhere. However, any text you paste into—or allow your coding assistant to read inside—an AI host session (Google Antigravity, Claude, ChatGPT/Codex, OpenCode, or another model provider) is still subject to **that host AI provider's own privacy policy, data retention, and network transport**. Star Code cannot alter or audit your host provider's cloud handling.

---

## Honest Limitations & Host Enforcement Boundaries

1. **No automatic host or Git hooks:** Star Code installs no automatic Git hooks, background monitors, or OS sandboxes. Foundation instructions are model-honored guidance backed by deterministic CLI checks (`privacy gate`) and coordinator journal records (`workflow.sqlite3`). Third-party tools run outside Star Code are not automatically blocked unless you explicitly wire your own local Git hook or remote repository check.
2. **Unknown personal strings:** Pattern matching cannot know an unconfigured personal name or handle unless you add it privately to `.star-code/privacy.json` or pass it via `--private-terms-stdin`.
3. **Skipped surfaces:** Binary files, images, screenshots, non-UTF-8 blobs, symlinks (after checking the symlink's own filename for sensitive filename patterns without following the link target), excluded cache/dependency folders (`node_modules`, `__pycache__`, `.venv`, `venv`, `.mypy_cache`, `.pytest_cache`, `.ruff_cache`), and files exceeding 1 MiB are not text-parsed and are explicitly listed under `coverage.skipped`. Historical commit diff scans cap cumulative diff size at 16 MiB, and ZIP archive scans isolate encrypted or corrupt members with sanitized `coverage.unavailable` entries while continuing to scan remaining archive members up to 32 MiB cumulative / 4,096 members, failing closed (`coverage.unavailable`) if exceeded.
4. **Hosting account identity:** Using a pseudonymous Git author/committer name and provider noreply email protects Git metadata, **not** the underlying ownership or billing identity of a public hosting account.
5. **Historical & remote exposure:** Deleting a file in a current commit does not erase prior Git commits, published PR refs, forks, or remote caches. Always check reachable history (`privacy git`) and verify remote refs separately after authorized remediation.

---

## Independently Reproducible Verification (Offline, Synthetic Data Only)

Anyone can verify Star Code's privacy implementation locally without installing it or enabling network access:

```sh
# 1. Run the privacy acceptance suite (synthetic identities and fixtures only)
python3 -B -m unittest tests/test_privacy.py -v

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

## Independent Gemini Privacy Review

- **Methodology:** Read-only audit by an independent Gemini privacy reviewer scoped strictly to the sanitized Star Code v0.3 repository and synthetic fixtures (zero private history, zero personal configs, zero unrelated projects), covering `shared/privacy.py`, `shared/authority.py`, `shared/workflow.py`, `shared/evidence.py`, `shared/releases.py`, `starcode.py`, `install.py`, `pack.py`, all 5 adapters, all 11 skills, `tests/test_privacy.py`, and public documentation/site files.
- **Round 1 findings (HOLD RELEASE — 10 material, 6 hardening — all remediated before re-audit):**
  1. Added bounded historical commit diff/filename scanning (`git diff-tree`) to `scan_git` so deleted secrets/files in reachable Git history are detected with `exposure: "historical"`.
  2. Blocked all `shared/evidence.py` mutations (including `revision` and `signoff`) in `shared/workflow.py` whenever a Code Privacy incident is active.
  3. Hardened `_sanitize_label` to scrub built-in sensitive patterns and Unicode NFKC/NFD private terms across `location`, `ref`, `coverage.scanned`, `coverage.skipped`, and `repository`, and replaced raw `OSError` strings with path-free `exc.strerror`.
  4. Bound `privacy-disclosure` approvals to exact redacted fingerprints (`[REDACTED:<category>:<hash8>]`) and optional exact `location`, plus added `privacy-disclosure-revoke`.
  5. Replaced single-slot incident storage with `state["privacy"]["incidents"]` so a second confirmed incident never overwrites an earlier active incident, holding resume until all active incidents are resolved.
  6. Enforced `supervised=True`, post-incident `generation`, granted `roots`, non-revoked grant status, and explicit `.star-code/privacy.json` denial on `admit(..., incident_assessment=True)`.
  7. Added streaming per-member (`1 MiB`), cumulative uncompressed (`32 MiB`), and member-count (`4,096`) ZIP-bomb protections in `scan_archive` failing closed on budget overflow.
  8. Passed `-c core.quotepath=false -c diff.noprefix=false -c diff.mnemonicPrefix=false --no-ext-diff` in `scan_staged` and commit diff parsing so non-ASCII filenames staged after `LICENSE` cannot suppress email detection.
  9. Constructed all synthetic phone/address test fixtures dynamically in `tests/test_privacy.py` and synchronized all v0.3 release/site pins so Star Code's own `privacy gate --archive docs/star-code-beta.zip` exits `0`.
  10. Fixed `source_selection` (`explain` / `learn`) to load `.star-code/privacy.json` from the project root even under `--scope SUBDIR`, delegate sensitive filename checks to `shared/privacy.py`, and refuse `suspected` matches as well as `confirmed` matches.
  11. Hardening fixes: expanded `contains_raw_sensitive` (including project `private_terms`, labeled phones/addresses, PGP keys, Stripe/STS tokens, case-insensitive local paths) across authority/privacy/grant/map fields; audited emails in `user.name`, annotated taggers, ambient `GIT_*` env overrides, unborn-HEAD repos, and rejected option-like refs starting with `-`; validated JSON list types in `load_private_config` and logged skipped directories; blocked downgrades to `< 0.3.0` while a privacy incident is active and refreshed data digests inside `_project_lock`; aligned Claude/OpenCode adapter and `CODE_MAP.md` wording.
- **Round 2 independent re-audit verdict (`PASS FOR OWNER RELEASE REVIEW`):** The independent Gemini reviewer directly re-verified **10/10 material findings** and **6/6 hardening findings** as `VERIFIED FIXED` (0 blocking findings remaining), confirming clean exit `0` across `pack.py verify --strict-repro`, `tools/check_public.py .`, and `starcode.py --project . privacy gate --archive docs/star-code-beta.zip --json`, and zero outbound networking imports outside official release commands. Three additional minor Round 2 polish notes were also resolved and covered by regression tests before final packaging: root `LICENSE` basename detection inside prefixed archive/history locations (`git:commit:<sha>:LICENSE`, `<zip>!LICENSE`), historical 0-byte/binary sensitive filename detection via `git diff-tree --name-only -z`, and encrypted ZIP `RuntimeError` fail-closed handling plus pre-skip cumulative byte accounting in `scan_archive`.
- **Round 3 adversarial Testing-branch hardening (`fix/v03-hardening`):** Added `-m` multi-parent merge-commit diff and filename scanning to `git diff-tree`; isolated per-member encrypted/corrupt ZIP errors with sanitized labels while continuing remaining archive members; checked symlink filenames before skipping symlink traversal; preserved non-email trailer text during commit message scanning while restricting license-filename attribution exemptions to actual file/archive/history paths (never Git refs, messages, or config); honored `allowed_domains` on Git identity emails; failed closed in `shared/workflow.py` when `.star-code/privacy.json` is linked, shared, or malformed; extended `contains_raw_sensitive` and `grant` (`instruction`, `conditions`) validation; enforced active non-revoked, non-expired read grants and conditions on `admit(..., incident_assessment=True)`; resolved project-root disclosures under `--scope` in `privacy gate`; and excluded `experimental` channel entries from default `update`/`upgrade` and `latest` tags in `shared/releases.py`.
