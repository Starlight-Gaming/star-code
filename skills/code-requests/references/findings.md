# Finding and closure playbook

## Outgoing review findings

For each canonical issue, record its stable identity, requirement, expected and observed behavior, concrete failure case, root cause or hypothesis, practical `If skipped` impact, priority, confidence, affected paths and symbols, source revision, evidence class and origin. Include one accountable owner, acceptance criteria, validation method, linked confirmations and current disposition.

Prioritize in order: (1) behavioral defects (including broken untouched callers or symptom-only patches), (2) privacy, security or data-loss risks, (3) scale/concurrency flaws under the stated assumed load, (4) missing verification on risky paths, (5) measurable performance risks, (6) genuine maintainability/readability or documentation/map drift issues. Group review feedback cleanly under **(a) Correctness & privacy**, **(b) Maintainability & readability**, and **(c) Documentation & maps** so optional clarity suggestions never blur with blocking defects. Ban vague “consider refactoring” nits without a concrete failure or maintenance cost. If a `shortcut: <limit>, <trigger>` comment already documents an intentional ceiling and assumed load is below that limit, treat it as an accepted decision rather than a defect.

Always include a **Not inspected / Declined to judge** section naming files, runtime environments, hardware paths or integrations that were not checked so omissions are never mistaken for approval.

Example: one reviewer observes duplicated list entries after a retry. Another observes an item count increasing after the same interrupted save. If both trace to a shared unguarded append, preserve both triggers under one root cause. If the count changes because the display separately caches an old result, keep that cause separate. Unknown causes stay provisional until a trace or controlled observation distinguishes them.

## Receiving external or automated review feedback

Never implement review suggestions blindly or respond with sycophantic filler (“Great catch!”) before checking the code. For every incoming comment:

1. **Read & locate:** Inspect the exact referenced file, callers, tests and requirements.
2. **Verify technically:** Confirm whether the reported failure actually happens on the current revision, whether a suggested helper/endpoint is actually used (whole-tree check), and whether the suggestion contradicts owner constraints.
3. **Classify each item clearly:**
   - **Accept:** Verified real issue within scope; implement one item at a time with a focused regression check.
   - **Defer:** Valid lower-priority improvement outside current scope; record rationale and trigger cleanly (for example, `disposition --status deferred` or a `shortcut:` marker).
   - **Reject with evidence:** Factually incorrect, already handled, or unrequested bloat; reply respectfully in plain English citing the exact file, lines and test/behavior that prove why no change is needed.
   - **Clarify:** Genuinely ambiguous requirement; ask one concrete question while still proceeding with independent unambiguous accepted fixes.

## Verification, deferred items and integration handoff

A reported implementation moves an accepted item to `fixed-pending-verification`. Verify the original trigger and normal entry point on the delivered revision before marking `verified`. When a low-priority finding is intentionally `deferred`, keep it explicitly recorded in the sign-off summary (`deferred_findings`) with its reason and reviewer so nothing disappears silently. Reopen or invalidate affected checks whenever source changes.

Once all criteria pass and sign-off is complete, present clear integration options when relevant (merge to base branch, push/open a review PR, or leave on the current branch) and wait for explicit authorization before executing any git/GitHub mutation.
