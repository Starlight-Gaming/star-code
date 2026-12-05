# Code Hygiene changes

## 0.3.0

- Protected `.star-code/privacy.json` during upgrades/rollbacks, disclosed pre-v0.3 versions lack Code Privacy, and prohibited silent Git history rewrites on privacy findings.

- `0.2.0` — Integrated user-controlled `/update`, `/upgrade`, and `/versions` lifecycle stewardship (`references/version-management.md`) with verified release integrity, compatibility checks, and automatic rollback.

## 0.1.0-beta.3

- Added git submodule vs worktree guard, native-tool-first isolation, provenance-checked removal, zero --force dirty-tree protection, typed discard confirmation and read-only commit drafting.

## 0.1.0-beta.1

Introduces an owner-scoped inventory, evidence retention, recovery checks and reversible cleanup. Records workspace size changes separately from physical space recovered.
