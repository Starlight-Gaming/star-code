# Code Privacy incident response and worker pause

Use this playbook when investigating a suspected exposure, handling a confirmed privacy breach, or coordinating multi-worker and automated runs through `.star-code/workflow.sqlite3`.

## Worker initialization handshake (before any work)

1. Before assigning project tasks or passing project data to a supervisor, coordinator, swarm worker, subagent, automation or resumed session, initialize the project's active privacy policy digest in the existing workflow journal:
   - `python3 -B starcode.py --project . workflow privacy-init --owner <worker-id>`
2. Every worker must acknowledge the current `policy_digest` matching `skills/code-privacy/SKILL.md`.
3. `workflow admit` and `workflow task` refuse work for any worker missing a verified privacy acknowledgment for the current policy digest (or when an older acknowledgment was invalidated by a policy update).
4. A worker that cannot load or verify Code Privacy must not receive project data, run edits or publish output.

## Ambiguous matches vs confirmed breaches

- **Clean inputs:** Normal authorized work proceeds with zero extra prompts.
- **Ambiguous / suspected match:** Inspect locally and privately to confirm or rule out exposure without declaring a project-wide incident. Hold only the specific outward publication until verified.
- **Unavailable / failed check:** Fail closed on the outward publication (`decision: held`), report the exact gap, and keep unrelated safe local work clear.
- **Confirmed breach or exposure:** Immediately trigger the **project-wide privacy incident pause**.

## Mandatory project-wide incident pause protocol

1. **Record the incident without storing raw secrets or PII:**
   - Run `python3 -B starcode.py --project . workflow privacy-incident --category <category> --scope <repo-or-path-or-ref> --exposure <current|historical|both> --summary "<redacted plain-English summary>"`.
   - The journal rejects raw email/token/key patterns in stored summaries so `.star-code/workflow.sqlite3` never becomes a second leak vector.
2. **Immediate shared halt across the project:**
   - Recording an active privacy incident bumps the approval generation (when a grant exists), immediately invalidating stale worker receipts and blocking late-joining workers, supervisors, swarm execution, unattended runs and ordinary task admissions.
   - Unlike an ordinary Code Bounds task pause (which holds only dependent tasks while independent work continues), a confirmed privacy incident pauses the **entire affected project**.
   - While active, `workflow admit` permits **only** explicitly marked read-only incident assessment (`--action read --incident-assessment`). All writes, commits, pushes, PRs, releases and ordinary tasks are held.
3. **Preserve work and evidence:**
   - Do **not** silently delete files, amend commits, force-push, rewrite Git history, close PRs or conceal the finding.
4. **Single plain-English private notification to the owner:**
   - Notify the owner once (not repeated alerts from every worker) with:
     - Affected repository, file/path/ref and commit identifier
     - Data category (redacted by default; offer exact value privately on verified owner request)
     - Current vs historical exposure status (noting that previously published PR refs, forks and remote caches require separate verification)
     - Evidence supporting the finding and exact coverage limits
     - Proposed safe remediation options and next decision needed
5. **Owner-directed remediation and verified resume:**
   - Wait for explicit owner direction before modifying files, rewriting history or updating remote refs.
   - After authorized remediation, re-run the deterministic local privacy gate on the remediated revision/history/artifacts to verify the result honestly (disclosing anything remote caches or forks could still retain).
   - Close the incident and decide whether to resume only on the owner's explicit decision:
     - `python3 -B starcode.py --project . workflow privacy-resolve --decision "<owner decision>" --remediation "<verified remediation>" [--resume]`
   - Never resume normal work silently after a privacy pause.
