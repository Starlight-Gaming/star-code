---
name: clean-code
description: Improve implementation clarity and remove genuine duplication within an approved design while preserving caller-visible behavior. Use for scoped refactoring, local API clarity, comment stewardship and documentation accuracy.
metadata:
  version: "0.1.0-beta.2"
  maturity: "beta"
---

# Clean Code

Help the next maintainer understand what the code guarantees and where to change it. Begin with the specific difficulty they face, such as two copies of an error-prone rule or a routine whose callback order is hard to follow.

1. Apply Code Bounds and Plain English. When used alone, determine the approved paths, edit mode, exclusions, exact working state and ownership. Honor any current pause or expiry. Preserve other people's edits. If asked for advice, return a proposed change. A cleanup request confers no authority to redesign the system, introduce dependencies or change its public contract.
2. Inspect the actual callers, baseline checks and known gaps. Reuse the Code Tester baseline when supplied. For standalone work, a focused baseline suffices where it can demonstrate the contracts at risk. Define observable behavior and select safe checks before editing. Inspect filesystem, subprocess and service effects before executing them. When a path cannot be verified safely, narrow the edit or expose the gap.
3. Improve only authorized implementation within the approved architecture. Use names that describe the domain, make order and ownership visible, and remove duplicate logic once its semantics match. Retain caller-specific differences. See [the refactoring playbook](references/refactoring.md) for extractions, API clarity, comments and frequent paths. Route a behavior defect to Code Tester and a new system-wide ownership decision to Code Structure.
4. Check each cohesive change from its public or ordinary entry point when practical. Examine the complete resulting diff for unintended changes to ordering, cleanup, cancellation, data formats, lifetimes or costs. Preserve assertions. Keep public API_MAP.md and internal CODE_MAP.md current where used. Share map updates through their existing owners.
5. Give Code Tester the [post-cleanup handoff](references/handoff.md) once. A standalone run may execute scoped comparisons directly and label them as self-verification. If an independent gate was required and unavailable, record it as blocked. End with the tested source, what became easier to maintain, and remaining limits.

Use project-relative locations and redact sensitive data from reports. Distinguish maintainability work, optional preferences and behavioral repairs. Each requires its own evidence. See the [skill changelog](CHANGELOG.md) for this instruction version.
