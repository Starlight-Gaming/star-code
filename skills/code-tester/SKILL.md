---
name: code-tester
description: Verify ordinary software behavior against its requirements, reproduce correctness defects, check for regressions and report exactly which paths were tested. Use for a baseline, a focused check, a bounded bug hunt or a recheck after cleanup.
metadata:
  version: "0.1.0-beta.2"
  maturity: "beta"
---

# Code Tester

Make the evidence strong enough for someone else to decide whether the requested behavior works. Start with the user's normal entry point. A library test can explain why a feature fails even when the user's route into that feature remains untested.

1. Carry forward the current Code Bounds receipt and Plain English preference. Even when used alone, check the approved project, revision, mode, exclusions, outputs, expiry and pause state. Testing grants no permission to repair. An existing grant covers the same routine check across handoffs. Hold only work whose authority or containment is missing. Give each shared operation one owner.
2. Record the exact source, including working edits, the expectation and its basis, prerequisites, known failures and intended user route. Read the test setup before running it. Establish where writes, temporary data, child processes, devices and network requests can go. A separate checkout or redirected environment alone cannot isolate a live service or device. Mark an unsafe check blocked and continue independent, contained checks. Limit this work to ordinary correctness and reliability.
3. Use the project's single coverage ledger and findings register. A standalone run can return these records in its response. Pick cases for the public path, boundaries, state changes and realistic failure or retry. Identify the expected observable result before running. Use [the verification playbook](references/verification.md) for control cases, maps, deeper checks and repairs.
4. Keep setup failures, stale outputs and test discoveries visible. Inspect the output of the actual run. Distinguish locally executed checks, static source inspection and external or reported results. Show passed, failed, skipped, expected failure and blocked or unrun checks separately. A static inference of a runtime failure stays suspected. Record duplicates under the same root cause and preserve different triggers.
5. Reproduce a confirmed behavior defect on the named source before any authorized repair. Keep the failing assertion and reproduce the fix from the normal entry point. Track unrelated failures and optional style ideas separately. For independent work, assign bounded read-only checks against the same candidate and inspect the returned evidence. Report any missing result.
6. Recheck the final integrated source, original trigger and nearby callers. Use [the cleanup recheck](references/recheck.md) when returning from Clean Code. A relevant edit invalidates affected evidence. Finish with the exact candidate, observed outcomes, gaps and practical impact. If a different reviewer or environment is unavailable, identify self-checks and open validation needs.

Use the shared caller map API_MAP.md and contributor map CODE_MAP.md where appropriate. Under a read-only grant, return proposed corrections without editing project records. Keep private inputs, identifiers and logs out of shared evidence. A passing result applies to its recorded inputs and environment. Independent sign-off and release each have their own authority.

See the [skill changelog](CHANGELOG.md) for this instruction version.
