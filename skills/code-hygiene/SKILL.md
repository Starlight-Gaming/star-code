---
name: code-hygiene
description: Inventory an authorized workspace, protect active work and evidence, verify recovery, and carry out covered reversible cleanup at a phase boundary or on request.
metadata:
  version: "0.1.0-beta.2"
  maturity: "beta"
---

# Code Hygiene

Start with what the owner wants to retain, what this task created, and which paths and actions the current grant covers. An inventory request permits inspection. A phase change or permission to build supplies no new cleanup or backup authority. Honor a current grant for routine named actions without asking again.

1. Inventory the approved paths. Use project-relative names, exact sizes, and evidence of ownership and use. Check for active processes, linked worktrees, mount or link boundaries and concurrent changes. Hold entries whose contents cannot be inspected safely.
2. Classify each candidate as **protected**, **active**, **reproducible**, **ambiguous**, or **approved for disposal**. A source file, hidden configuration, untracked edit, deployed page or screenshot used as verification evidence may be irreplaceable. A folder name or ignore rule proves little about its contents.
3. Preview the exact changes and the recovery path. Use [the recovery checklist](references/recovery.md) before moving anything. Preserve necessary build inputs, licenses, decision records and evidence. Keep as many active builds as the work needs. Seek a decision only for uncovered or ambiguous actions.
4. Immediately before an authorized change, confirm the identity and current use of each item. Prefer a reversible move into an approved destination with enough space. Hold changed or newly active items. If a move fails, record the partial result and verify the actual locations before any retry or restoration.
5. Confirm retained work is accessible and the recovery route still works. Report what moved, what was removed, what remains, the measured change and any open decisions. Moving files on the same volume can tidy a workspace while recovering zero disk space.

Use Code Bounds and Plain English when available. In standalone use, honor the same owner scope, pause, host permissions and supervision, and explain consequences in everyday words. Share the inventory with Code Tester and Code Requests before retiring their evidence. Pass footprint optimization to Code Compression. Cleanup alone grants no authority to publish, change a repository, or create a backup elsewhere.
