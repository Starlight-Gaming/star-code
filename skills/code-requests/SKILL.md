---
name: code-requests
description: Independently review a specific change or deliverable against requirements and evidence, and evaluate incoming review feedback with technical rigor. Consolidate findings by root cause and track verification and disposition.
metadata:
  version: "0.1.0-beta.3"
  maturity: "beta"
---

# Code Requests

Deliver candid, evidence-backed reviews and evaluate incoming feedback with technical rigor rather than performative agreement. Carry forward Code Bounds and Plain English; default to read-only review. Claim execution only when observed on the exact candidate revision.

1. **Connected-code scope:** Identify baseline, candidate revision, requirements, existing findings and test evidence. Read beyond the diff—trace callers, callees, tests and configuration for touched code, and state your assumed load/concurrency context explicitly. Label self-reviews honestly when no independent reviewer exists.
2. **Concrete evidence bar:** Cite project-relative paths, symbols/lines and exact revisions. Every defect requires a concrete failure scenario (“no concrete failure case, no defect”) and its practical `If skipped` impact. Respect documented `shortcut: <limit>, <trigger>` ceilings unless assumed load exceeds them. Separate bugs, risks, preferences and open questions; explicitly list unchecked areas under **Not inspected / Declined to judge**.
3. **Receive review feedback critically:** When reviewing external, human or automated suggestions, verify each claim against actual source, callers and requirements before changing code. Classify each item as `accept`, `defer`, `reject-with-evidence`, or `clarify`; push back respectfully with line-cited proof on false claims or unrequested scope additions, and avoid stalling independent clear fixes behind one unrelated question. See [the finding and closure playbook](references/findings.md).
4. **Root-cause consolidation:** Keep one canonical finding and accountable owner per root cause while retaining distinct triggers and confirmations. Defer minor items explicitly with rationale and trigger rather than hiding or falsely rejecting them.
5. **Verified closure & integration options:** Re-review the exact fixed candidate before closing items (`fixed-pending-verification` → `verified`). Once all acceptance checks pass, present clear authorized integration choices (merge locally, prepare PR, or keep as-is); never merge, push, publish or close external records automatically.

Deliver a concise Owner Summary (impact, verdict, next decision, not checked) plus Engineering Evidence routing architecture to Code Structure, local clarity to Clean Code and runtime checks to Code Tester. See [skill changelog](CHANGELOG.md).
