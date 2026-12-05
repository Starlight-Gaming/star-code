---
name: code-hygiene
description: Inventory an authorized workspace, protect active work and evidence, verify recovery, and carry out covered reversible cleanup or safe git worktree stewardship at a phase boundary or on request.
metadata:
  version: "0.4.0-experimental.1"
  maturity: "beta"
---

# Code Hygiene

Start with what the owner wants to retain, what this task created, and which paths and actions the current grant covers. Inventory is read-only; phase changes or build grants add no cleanup, commit, history-rewrite or backup authority. Honor an active grant for named routine cleanup without repeating consent.

1. **Scoped inventory:** List approved paths with project-relative names, exact sizes, ownership and active consumers. Check active processes, git submodules versus linked worktrees, symlinks and concurrent edits. Hold anything unsafe to inspect.
2. **Protect before disposing:** Classify each candidate as **protected**, **active**, **reproducible**, **ambiguous**, or **approved for disposal**. Treat untracked user edits, `.star-code/privacy.json`, hidden configs, deployed pages, user-authored maps and verification artifacts as protected unless explicitly cleared—a folder name or ignore rule proves nothing.
3. **Verify recovery & worktree safety:** Preview exact changes and recovery routes using [the recovery checklist](references/recovery.md). When isolated worktrees are requested, prefer host-native worktree controls, never auto-edit/commit `.gitignore` or install packages silently, verify worktree provenance before removal, never use `--force` on dirty trees, and require explicit typed confirmation (`discard`) before any irreversible discard. Never silently rewrite Git history for a privacy finding—follow Code Privacy's owner-directed remediation path.
4. **Reversible execution:** Reconfirm item identity immediately before authorized moves/deletions. Prefer reversible staging into an approved destination with sufficient space; hold changed or newly active items and record partial failures accurately.
5. **Confirm & report:** Verify retained work and recovery paths still work. Report moved/removed/retained items, workspace bytes moved separately from volume bytes freed, and any open decisions. When asked to draft a commit message, return concise Conventional Commit text read-only without running `git commit`. For user-controlled `/update`, `/upgrade` or `/versions` requests, follow [version management](references/version-management.md).

Honor Code Privacy, Code Bounds and Plain English in standalone or coordinated use. Coordinate with Code Tester and Code Requests before retiring evidence, and hand footprint optimization to Code Compression. See [skill changelog](CHANGELOG.md).
