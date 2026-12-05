# Code Tester changes

## 0.3.0

- Required synthetic-only test data, verified minimal documented usage examples and default-on map drift audits, and aligned finite stop rules with Code Privacy.

- `0.2.0` — Added `references/systems-verification.md` (sanitizers, lifecycle churn, fixed-seed stress, atomic rollback, determinism/roundtrip) and `references/invariants-and-maps.md` (domain invariants, standalone strict header/ABI checks, mechanical dual-map drift audit), and expanded the before/after contract matrix in `references/recheck.md`.

## 0.1.0-beta.3

- Added bounded test-first guidance, 4-phase debugging flow with 3-failed-fixes circuit breaker, real-test quality checks, fresh-run/stop-on-pass gate and anti-rationalization traps.

## 0.1.0-beta.1

Introduces source-bound coverage, ordinary correctness checks, public and internal map drift checks and a bounded post-cleanup recheck. This version distinguishes executed, inspected and reported evidence.
