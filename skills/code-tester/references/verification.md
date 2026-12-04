# Verification playbook

## Establish what ran

Identify the source by revision plus any local changes, or by a reproducible content digest when no revision exists. Give the baseline and candidate separate fixtures and outputs. Record relevant options, dependency versions and environment capabilities without collecting personal details. Choose a passing control that reaches the same entry point. For generated files, start with an empty task-owned output location, verify the producer's exit status and check the actual fresh contents. A file left by a previous run can satisfy an existence check while the current producer fails.

For each check give its area, owner, source, requirement, method, inputs, command or steps, observation, outcome, evidence location and limits. Define the unit being counted. Keep a failed invocation distinct from a product defect and from a check it prevented. An expected failure requires a documented expectation. An unexpected pass warrants inspection. Preserve prior failures even when a later attempt succeeds.

## Ordinary debugging flow and 3-failed-fixes circuit breaker

Never patch symptoms blindly. For any ordinary bug, failure or regression:

1. **Reproduce & inspect full output:** Read the complete error message, stack trace and recent changes (`git diff`). Confirm whether the failure is a setup/environment error or a real product defect.
2. **Trace backward to the mechanism:** Follow bad values or wrong state backward from the failure site through callers to the responsible owner. Compare against a working sibling path when available.
3. **One falsifiable hypothesis:** State one specific suspected cause and test it with the smallest isolated observation or targeted log. Admit unknowns rather than guessing.
4. **Regression test & minimal root-cause fix:** When repair is authorized, pin a failing regression test on the old behavior first (verifying it fails for the bug, not a setup error), grep all callers of the shared routine, apply one minimal root-cause fix, and re-run the regression test plus the relevant suite.
5. **3-failed-fixes circuit breaker:** If three consecutive fix attempts fail to resolve the defect or keep breaking neighboring behavior, **STOP**. Do not attempt a fourth shotgun patch. Summarize what was tried, what each test ruled out, and escalate the underlying assumption or architectural mismatch to the owner and Code Structure.

## Real test quality checks

- **Exercise real code, not mocks:** Avoid tests that only assert a mock was called or mirror the implementation line for line.
- **Name the break & mental mutation check:** Every test should catch a concrete broken behavior—ask “if I broke this branch or edge case, would this test actually fail?”
- **Condition-based waiting:** For async or concurrent flows, poll/wait for the observable completion condition with a clear timeout instead of hard-coding fixed `sleep` delays.
- **One meaningful test beats inflated coverage:** Prioritize high-impact user entry points, boundaries, error paths and retries over blanket line-count targets.

## Choose checks from the contract

| When the code promises | What to observe |
| --- | --- |
| Collections, parsers or state machines accept defined inputs | Exercise representative values, empty inputs, boundaries and valid operation sequences. A fixed seed makes ordinary randomized cases repeatable. Save the smallest failing case and seed. |
| A sequence or write is atomic | Inject a controlled failure through an approved test seam. Compare caller-visible state, counters and outputs before and after. Check a successful retry and ordering. |
| Resources have a lifecycle | Repeat acquire, use and release. Inspect outstanding resources and memory after warmup. Exercise extra cleanup only when the contract supports it. |
| A domain law holds | Check symmetry or sign, conserved totals, stable zero-input cases and bounded drift across many steps where each law applies. Exercise tiny deltas and large scale differences. Use tolerances established in advance. |
| Native code is memory- or thread-safe | Run supported address, undefined-behavior or thread diagnostics on isolated ordinary tests. Preserve findings. If a tool cannot run, name the cause and record any smaller verified subset. |
| Output is deterministic | Run identical independent baselines first, then compare baseline and candidate on matching inputs, including unseen cases. Check save, load and continue when supported. Preserve raw bytes when exact equality is required. |
| A hot path has a budget | Measure the specified allocation, lock, latency or throughput counters on matched inputs and configuration. Declare warmup, sample size and variability. A visual inspection cannot establish a timing bound. |
| An interface has a binary or source compatibility contract | Compile each public header independently in supported language modes with strict warnings. Check exported symbols, signatures and necessary layout sizes/offsets. Include an actual caller and a clean build when in scope. |

## Map what callers and maintainers need

Reuse the project's `API_MAP.md` and `CODE_MAP.md` or their established equivalents. The caller map identifies supported interfaces, types, signatures, input bounds, return or error behavior, ownership, concurrency rules, stability and a small usable example. The contributor map traces modules, entry points, dependencies, state ownership, data shapes, invariants and matching checks. Compare the actual exported or declared inventory with the map in both directions and report missing or stale entries plus blind spots such as dynamic exports.

## Report honestly and stop on pass

The owner summary tells the user what now works, what still fails, what was not checked and how uncertainty affects them. The engineering evidence identifies skill/version, baseline and delivered source, ledger and findings, actual outputs, remaining limits, reviewer independence and package/installation evidence where available. Once all authorized acceptance criteria pass on the exact delivered source, stop changing code.
