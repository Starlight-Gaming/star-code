# API ergonomics, ownership and systems clarity

Load this reference when auditing or polishing public headers, SDK boundaries, performance-sensitive loops, compiler diagnostics, or non-obvious invariants. Respect the authorized scope: never silently break an established public ABI without explicit owner approval—record breaking API improvements as recommendations unless authorized to evolve the interface.

## 1. Typed interfaces and illegal states

Inspect public types, enums and function signatures for misuse resistance:

- **Typed handles and structured errors:** Prefer typed opaque handles, enums and structured status or error codes over ambiguous bare booleans, magic integer flags or raw untyped pointers.
- **Hide internal representation:** Avoid exposing private channel offsets, internal struct padding or backend-specific details unless justified by a documented zero-copy contract (and record that exact layout and its invariants in `API_MAP.md`).
- **Consistent conventions:** Keep parameter ordering, output-buffer conventions (such as error buffer and size pairs) and null-input behavior consistent across related public entry points.

## 2. Four-question public entry-point contract

Every public entry point documented in `API_MAP.md` should answer four questions clearly:

1. **Ownership and lifetime:** Who allocates and frees each returned pointer, handle or resource, and whether borrowed inputs must outlive the call or the handle.
2. **Preconditions and bounds:** Valid numeric ranges, finiteness (`NaN`/`Inf`), non-null requirements and alignment rules.
3. **Failure semantics:** Exact return values on error, whether error buffers are always terminated, and whether caller-visible state remains unchanged on error.
4. **Thread safety:** Whether handles can be shared concurrently, require external synchronization, or support concurrent read-only queries only.

## 3. Stability-tier labeling

Distinguish three interface tiers across public headers, `README.md`, `API_MAP.md` and `CODE_MAP.md` so callers do not couple production code to unstable internals:

- **Stable Core:** Supported public entry points with compatibility expectations.
- **Experimental / Lab:** Evolving interfaces explicitly marked as subject to change.
- **Internal-Only:** Runtime transport or helper modules not intended for external callers.

## 4. Zero-overhead typed helpers (3+ sites rule)

- When error-prone low-level boilerplate—such as repeated bounds-and-allocation checks, manual offset math or raw query/IR string formatting—repeats across **3 or more sites**, extract a small typed helper that catches shape or typo bugs early without runtime overhead.
- **Anti-overengineering guardrail:** Never invent speculative factories, deep inheritance trees or one-call wrappers. Every helper must prevent a real bug class, remove genuine multi-site duplication or measurably clarify control flow.

## 5. Hot-path copy, allocation and lock hygiene

- Do not introduce hidden heap allocations, temporary container/string copies, extra locks or dynamic dispatch inside steady-state hot paths while tidying.
- Report accidental copies, redundant recomputation or dead temporaries in hot loops as concrete maintainability improvements, and hand relevant allocation, lock or latency counters to Code Tester to confirm baselines still hold.

## 6. Strict diagnostics, self-contained headers and dead code

- **Self-contained public declarations:** Public headers should include only the minimal standard headers they directly use and must not leak private/internal headers or unnecessary platform dependencies to callers.
- **Clean strict diagnostics:** Target zero warnings under language-appropriate strict modes (for example `-Wall -Wextra` for C/C++). Fix root causes (unused locals, shadowing, sign mismatches, uninitialized fields) rather than adding broad warning suppressions.
- **Safe dead-code removal:** Remove unreachable code, unused constants or stale declarations only after checking direct, indirect, macro, reflection and serialization references.

## 7. Non-obvious invariant provenance and dual map sync

- Record the *why* behind every non-obvious clamp, epsilon floor, precision threshold, ordering barrier or intentional calibration constant in `DEVELOPMENT.md` (indexed by project-relative file and stable symbol), or retain it inline when separating it would make future edits unsafe.
- Whenever cleanup adds, renames, extracts, consolidates or removes symbols or files (unless the owner opted out of project maps):
  - Update `API_MAP.md` incrementally for public contract, ownership, error-behavior, thread-safety, minimal usage example or stability-tier changes—keeping internal implementation details out and preserving user-authored sections.
  - Update `CODE_MAP.md` incrementally for moved/extracted internal helpers, file boundaries, data shapes, data/privacy boundaries and verification targets.
  - Confirm `README.md`, `API_MAP.md`, `CODE_MAP.md` and `DEVELOPMENT.md` match the actual codebase with no contradictions or personal data.
