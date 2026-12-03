# Verification playbook

## Establish what ran

Identify the source by revision plus any local changes, or by a reproducible content digest when no revision exists. Give the baseline and candidate separate fixtures and outputs. Record relevant options, dependency versions and environment capabilities without collecting personal details. Choose a passing control that reaches the same entry point. For generated files, start with an empty task-owned output location, verify the producer's exit status and check the actual fresh contents. A file left by a previous run can satisfy an existence check while the current producer fails.

For each check give its area, owner, source, requirement, method, inputs, command or steps, observation, outcome, evidence location and limits. Define the unit being counted. Keep a failed invocation distinct from a product defect and from a check it prevented. An expected failure requires a documented expectation. An unexpected pass warrants inspection. Preserve prior failures even when a later attempt succeeds.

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

Reuse the project's API_MAP.md and CODE_MAP.md or their established equivalents. The caller map identifies the supported interfaces, types, signatures, input bounds, return or error behavior, ownership, concurrency rules, stability and a small usable example. The contributor map traces modules, entry points, dependencies, state ownership, data shapes, invariants and matching checks. Restrict coverage claims to the scoped surface. Compare the actual exported or declared inventory with the map in both directions, then verify referenced paths and internal symbols against the final source. Report the missing and stale entries, the extraction method and blind spots such as runtime-generated exports.

## Triage and repair

Match the observation to a documented expectation and inspect the suspected cause. Record impact, confidence and repeatability separately. A confirmed failure can have an unknown cause. Link independent observations to the canonical finding, including distinct triggers. For an authorized behavioral repair, keep a failing test on the old state, make the smallest supported change and rerun the same case and relevant neighbors. Never alter the obligation merely to turn a result green. Route an architectural finding to Code Structure and a local readability finding to Clean Code.

The owner summary tells the user what now works, what still fails and how the uncertainty affects them. The engineering evidence identifies skill/version, baseline and delivered source, ledger and findings, actual outputs, remaining limits, reviewer independence and exact package or installation evidence where available.
