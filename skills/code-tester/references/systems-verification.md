# Systems verification: sanitizers, churn, seeded stress and determinism

Load this reference when testing native codebases (C, C++, Objective-C++, Rust, Go), concurrent or async runtimes, resource-owning handles, transactional batches or latency-sensitive hot loops. Every check must obey containment and isolation rules and report its exact outcome (`passed`, `failed`, `skipped`, `expected-failure` or `blocked`).

## 1. Memory and concurrency sanitizers

- **Opportunistic isolated runs:** When the toolchain and runtime allow, build and run isolated unit or runtime tests under AddressSanitizer (`-fsanitize=address`), UndefinedBehaviorSanitizer (`-fsanitize=undefined`) and ThreadSanitizer (`-fsanitize=thread`, Go `-race` or Rust Miri where applicable).
- **Host or driver blockers:** If a private OS framework, GPU driver or hardware accelerator conflicts with sanitizer interception and crashes outside project code, record the exact command, environment and failure as `blocked` (never `passed`), and run the sanitizer on cleanly isolatable pure-logic subsets when available.
- **No silent suppression:** Never disable a sanitizer check that flags project code to force a green run; treat confirmed project out-of-bounds access, leaks, undefined behavior or data races as confirmed defects.

## 2. Handle and resource lifecycle churn

- For public resource lifecycles (`create`/`open`/`compile` → `use` → `destroy`/`close`), run bounded repeated churn tests (for example 200–1,000 cycles scaled to setup cost so runs remain practical).
- Verify:
  1. Zero handle, file-descriptor or surface leaks and zero use-after-free across rapid teardown and re-creation.
  2. Bounded resident memory after warmup (no monotonic leak per cycle).
  3. Safe double-cleanup or null-handle destroy semantics wherever promised by the public contract.

## 3. Fixed-seed boundary stress and atomic rollback

- **Deterministic seeded stress:** Exercise public entry points, parsers, schedulers or numerical routines with a compact fixed-seed randomized test covering:
  - Boundary scalars (`0`, `-0.0`, `NaN`, `±Inf`, subnormals, `INT_MIN`/`INT_MAX`, `UINT64_MAX` and size-overflow boundaries).
  - Degenerate inputs (empty buffers, null pointers with non-zero counts, zero/negative lengths, aliased input/output buffers or shared handles).
  - Unusual call orders (step before write, repeated resets, mixed valid and invalid batch entries).
- **Pin every catch:** When a seeded run uncovers a crash, `NaN`, corruption or contract violation, save the minimal triggering case and exact RNG seed as a permanent named regression test before fixing.
- **Observable rollback under failure injection:** For batched or multi-step transactional APIs, inject a controlled mid-batch failure (invalid index, unloaded component, overflow or allocation failure) through an approved test seam and assert that caller-owned state, sequence counters and visible outputs remain unchanged on error return.

## 4. Hot-path budgets and determinism gates

- **Hot-path ceilings:** Where a subsystem documents zero-lock, zero-allocation or bounded-latency steady-state behavior, measure and assert those counters directly during execution rather than inferring compliance from source review.
- **Determinism and state roundtrip:** Where reproducible output is required, run two independent baselines from identical initial state and compare raw outputs (exact bytes or documented pre-agreed tolerance). Where state serialization exists, verify that save → reload → continue matches continuous execution.
