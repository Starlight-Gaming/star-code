# Recovery before cleanup

## Inventory and classify every candidate

For each proposed change, record the relative path, content identity or inventory, current owner or producer, active consumers, byte count, permitted action and restoration method. Recheck that the entry still points inside the approved root. A recursive move or removal affects everything under a directory, including hidden and newly added files.

| Candidate | Evidence to obtain | Disposition |
| --- | --- | --- |
| Generated fixture or spare build | Exact source and configuration, tool versions, rebuild procedure and confirmation that inputs are available | Stage a reversible change only if the current grant covers it and no active job or retained check needs it |
| User edit, worktree, private configuration or deployed content | Current use, ownership and retention instructions | Protect the item and all required inputs |
| Failure log or reference capture | Which finding, revision and check depend on it | Retain until an authorized evidence owner confirms an adequate retained copy |
| Uncertain file or mixed directory | What is known and what is missing | Preserve it, continue with independent covered items, and describe the single decision needed |

## Worktree and workspace isolation stewardship

- **Submodule vs. worktree guard:** Inspect git metadata read-only (`git rev-parse --git-dir`, `--git-common-dir`, `--show-superproject-working-tree`) so a git submodule is never misclassified as a disposable worktree.
- **Native-tool-first isolation:** When the owner requests an isolated workspace, prefer the host's native worktree/workspace tool before creating manual git worktrees. Never silently edit or commit `.gitignore` or run network package installs (`npm install`, `pip install`, `cargo build`) without explicit authorization.
- **Provenance-checked removal:** Remove only worktrees explicitly created for the current authorized task; never remove host-managed or pre-existing user worktrees.
- **Zero `--force` on dirty trees:** If `git worktree remove` or branch cleanup reports untracked or modified files, STOP—show `git status --porcelain -uall` and ask the owner how to preserve or dispose of them. Never pass `--force` to bypass dirty-tree protection.
- **Irreversible discard confirmation:** Exclude destructive discard from routine menus; if the owner explicitly requests discarding uncommitted work or an unmerged branch, summarize exact lost files/commits and require explicit typed confirmation (`discard`) before proceeding.

## Recovery verification and backup rules

Prefer `starcode.py --project . trash move PATH... --reason TEXT` for every removal: it moves items into a dated `.star-code/trash/` batch with a manifest instead of deleting them, refuses `.git`, `.star-code`, the project root and anything outside the project, holds items with uncommitted work unless the owner names them, and `trash restore BATCH` puts them back without overwriting anything new. Emptying the trash is the owner's call.

A reproducible artifact needs a credible rebuild path. When recovery is consequential, demonstrate it in an authorized isolated location and compare outputs against the contract that matters. If backup was explicitly requested, use its approved destination, exclude credentials/private diagnostics, read back the stored revision or digest to confirm restoration, and retain the source on any mismatch.

Report bytes moved out of the workspace separately from bytes freed on the volume. Record units, time and any competing activity affecting measurements.

## Read-only commit message drafting

When asked to draft a commit message, inspect the staged diff read-only and return a concise Conventional Commits message (`<type>(<scope>): <imperative summary>`, body explaining non-obvious why, breaking changes or migration notes). Never stage files, amend history or run `git commit` unless explicitly authorized.
