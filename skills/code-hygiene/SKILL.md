---
name: code-hygiene
description: Inventory an authorized workspace, protect active work and evidence, verify recovery, and carry out covered reversible cleanup or safe git worktree stewardship at a phase boundary or on request.
metadata:
  version: "0.4"
  maturity: "beta"
---

# Code Hygiene

Start with what the owner wants to retain, what this task created, and which paths and actions the current grant covers. Inventory is read-only; phase changes or build grants add no cleanup, commit, history-rewrite or backup authority. Honor an active grant for routine verified cleanup without repeating consent.

1. **Scoped inventory:** List approved paths with project-relative names, exact sizes, ownership and active consumers. Check active processes, git submodules versus linked worktrees, symlinks and concurrent edits. Hold anything unsafe to inspect.
2. **Verify it is no longer needed:** Remove only what you can show the current version no longer needs: rebuildable output with a known rebuild command, or a file no code, config, test, doc or build step references any more (search for its name and import paths, then build or test without it). Classify each candidate as **protected**, **active**, **reproducible**, **ambiguous**, or **verified unneeded**. Untracked user edits, uncommitted changes, `.star-code/`, hidden configs, deployed pages, user-authored maps and verification artifacts are protected unless the owner clears them by name—a folder name or ignore rule proves nothing. If you are not sure, leave the item and report it with what would settle it.
3. **Recoverable removal:** Move verified items with `starcode.py --project . trash move PATH... --reason "why it is unneeded"` (preview with `--dry-run`). It never deletes, keeps a reviewable manifest in `.star-code/trash/`, holds anything with uncommitted work, and `trash restore BATCH` undoes it. Run the checks again afterwards and restore on any failure. Never turn cleanup into `git reset --hard`, `git clean`, `git checkout -- .`, a broad or wildcard `rm`, a branch or stash drop, or any discard of uncommitted work unless the owner asked for that exact step. Follow [the recovery checklist](references/recovery.md) for worktrees and backups, and never silently rewrite Git history for a privacy finding—follow Code Privacy's owner-directed remediation path.
4. **Confirm & report:** Report each item moved (with its trash batch), each item left in place and why, workspace bytes moved separately from volume bytes freed, and any open decisions. When asked to draft a commit message, return concise Conventional Commit text read-only without running `git commit`. For user-controlled `/update`, `/upgrade` or `/versions` requests, follow [version management](references/version-management.md).

Honor Code Privacy, Code Bounds and Plain English in standalone or coordinated use. Coordinate with Code Tester and Code Requests before retiring evidence, and hand footprint optimization to Code Compression. See [skill changelog](CHANGELOG.md).
