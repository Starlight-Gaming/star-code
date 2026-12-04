# Change history

## 0.1.0-beta.3 · 2026-12-04

- **Foundation fixes & packaging:** Separated cross-platform logical package verification (`pack.py verify`) from same-runtime compressor byte checks (`--strict-repro`); allowed owner-acknowledged `deferred` findings during `signoff` while surfacing `signoff.deferred_findings` transparently and reopening on new observations; broadened stack manifest detection (`CMakeLists.txt`, `meson.build`, `Makefile`, `pom.xml`, `build.gradle`, `requirements.txt`, `setup.py`, `Gemfile`, `composer.json`, `*.csproj`/`*.sln`); hardened `/explain` against private credential files and inline API token patterns; included the MIT `LICENSE` file and metadata in the package manifest and all adapter renders.
- **Installer & CLI ergonomics:** Added `install.py upgrade`, receipt-verified cross-bundle `uninstall`, and opt-in `--merge-instructions` delimited `AGENTS.md` preservation; added ergonomic `starcode.py workflow ...` subcommands with automatic sequence handling and read-only `starcode.py audit instructions|shortcuts` helpers.
- **Startup footprint & all ten modules strengthened:** Cut always-on startup rule size by 38–43% across all four desktop adapters (`4.9–6.0 KB`) while preserving both foundations and native onboarding intact. Strengthened all ten canonical skills with proportional trivial-task ceremony, detail modes (`beginner-friendly`/`concise`/`detailed`) + verbatim floor, 5-step reuse ladder + Never-Cut safety floor, `Interfaces`/`Global Constraints`/`Review Focus` design templates, `Expand → Migrate → Verify → Contract` reversible migrations, surgical-diff + `shortcut:` debt ledger, 4-phase debugging + 3-failed-fixes circuit breaker + real-test checks + stop-on-pass gate, critical review-feedback reception + `Not inspected` section, worktree/submodule safety + zero `--force` dirty-tree protection, and read-only instruction-footprint auditing.
- **Verification gates:** Added build-time surface/license/footprint gate tests (`tests/test_surface_gate.py`), overhaul unit tests (`tests/test_overhaul.py`), and the 14-scenario disposable synthetic validation harness (`tests/synthetic_bench.py`).

## 0.1.0-beta.2 · 2026-12-03

A first project idea now opens onboarding without a command. The welcome reuses known choices, asks only for missing ones, and offers help choosing a language. Confirmed project preferences carry into later chats where a project profile can be saved. Direct explanations and maintenance requests keep their original flow.

## 0.1.0-beta.1 · 2026-12-03

The first beta includes ten standalone skills, a shared workflow record, twelve logical commands, project-scoped installation and removal, and a portable manual import. Onboarding can remember project choices. Explain uses a real selection from the project. Review and test evidence stay tied to the source that was inspected. The integration guides describe the checks performed on each surface and the gaps that remain.
