---
name: clean-code
description: Improve implementation clarity and remove genuine duplication within an approved design while preserving caller-visible behavior. Use for scoped refactoring, local API clarity, comment stewardship and documentation accuracy.
metadata:
  version: "0.4.0-experimental.1"
  maturity: "beta"
---

# Clean Code

Help the next maintainer understand what the code guarantees and where to change it, using the smallest complete transformation that preserves behavior.

1. **Scope & baseline:** Apply Code Privacy, Code Bounds and Plain English. Confirm approved paths, exclusions, working state and ownership; preserve other edits. Inspect callers and reuse the Code Tester baseline (or run a focused safe baseline check) before editing. Cleanup grants no authority to redesign architecture, add dependencies, alter public contracts or silently rewrite Git history.
2. **Surgical diff discipline:** Every changed hunk must trace directly to the authorized task or an unavoidable supporting caller update. Use consistent project-native naming and conventions; do not reformat untouched lines or churn formatting. Clean up only orphans created by your change—report pre-existing unrelated dead code without deleting it unless authorized. Flag privacy findings privately rather than silently editing protected files.
3. **Caller-aware clarity & reuse:** Before extracting a helper or patching shared logic, search every caller so shared defects are fixed once and distinct caller policies stay intact. Favor focused functions where complexity warrants and concise *why* rationale for non-obvious invariants—without arbitrary line-count targets or speculative abstractions. Preserve legitimate authorship and license notices. Record intentional simplifications with `shortcut: <limit>, <when to upgrade>` (inspect read-only with `starcode.py --project . audit shortcuts`). See [the refactoring playbook](references/refactoring.md).
4. **Preserve contracts & incremental maps:** Route behavior defects to Code Tester and cross-module ownership changes to Code Structure. Keep intermediate states buildable, preserve assertions, and—unless maps are opted out—incrementally update affected symbols/paths in `API_MAP.md` and `CODE_MAP.md` as part of authorized diffs (preserving user-authored map sections). For public headers, ownership, stability tiers, strict diagnostics, hot-path hygiene or invariant provenance, load [API and systems clarity](references/api-and-systems.md).
5. **Verified handoff:** Hand the diff and preserved-contract inventory to Code Tester using the [post-cleanup handoff](references/handoff.md) (or label scoped self-checks clearly when standalone). Never claim a clean diff proves behavioral equivalence.

Use project-relative paths, redact sensitive data, and separate maintainability improvements, optional preferences and behavioral repairs. See [skill changelog](CHANGELOG.md).
