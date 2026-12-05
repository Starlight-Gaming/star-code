---
name: code-tester
description: Verify ordinary software behavior against its requirements, reproduce correctness defects, check for regressions and report exactly which paths were tested. Use for a baseline, a focused check, a bounded bug hunt or a recheck after cleanup.
metadata:
  version: "0.4.0-experimental.1"
  maturity: "beta"
---

# Code Tester

Produce reproducible, revision-bound evidence strong enough for someone else to judge whether the software works from the user's normal entry point. Testing grants no repair authority; carry forward Code Privacy, Code Bounds and Plain English.

1. **Source, privacy & containment first:** Record exact source revision (with local edits), requirements, prerequisites and known failures. Use synthetic-only test data (never real personal details or secrets). Read test setup before executing to verify real containment for writes, temp files, child processes, devices and networks; mark unisolatable checks `blocked` and run independent contained checks.
2. **Test-first & reproduction discipline:** For new testable behavior, write a focused test first and verify it fails for the missing behavior (not a syntax or setup error), then implement and re-run; when pre-change failure is impractical (visual, hardware or unharnessed legacy code), record why honestly rather than forcing dogmatic rewrites. For ordinary defects, follow the 4-phase debugging flow and **3-failed-fixes circuit breaker** in [the verification playbook](references/verification.md).
3. **Real tests & truthful taxonomy:** Exercise real code paths, minimal documented usage examples, boundaries and realistic failures (not mock-only assertions or fixed sleeps). Separate `executed`, `static` and `reported` evidence, and report `passed`, `failed`, `skipped`, `expected-failure`, `blocked` and untested surfaces separately. Keep pre-existing failures and setup errors visible; never weaken assertions to turn output green.
4. **Fresh-run gate & stop criterion:** Run the exact verification command fresh *after* your final edit and inspect its full output and exit code before claiming pass. **Stop once finite acceptance criteria pass**—do not add speculative bonus tests, perpetual rescan loops or unrelated cleanup. Use [the cleanup recheck](references/recheck.md) when returning from Clean Code.

**Anti-rationalization traps:** “It's a tiny edit, tests aren't needed” → run the focused check anyway. “Tests passed before my last tweak” → stale evidence, re-run fresh. “One unrelated test failed, probably flaky” → report it visibly as failed. “Fix #3 didn't work, let me try tweak #4” → stop and escalate assumptions/architecture. “A mock confirms the call happened” → verify real behavior. “Let me clean up nearby files while I'm here” → out of scope, stop at pass.

Verify default `API_MAP.md` and `CODE_MAP.md` drift when maps are enabled (reporting missing or stale maps without editing during read-only runs), redact private logs, and label self-checks when no independent reviewer is available. For native sanitizers, resource churn, seeded stress, rollback or determinism gates, load [systems verification](references/systems-verification.md); for domain invariants, strict standalone header/ABI checks and mechanical map drift audits, load [invariants and maps](references/invariants-and-maps.md). See [skill changelog](CHANGELOG.md).
