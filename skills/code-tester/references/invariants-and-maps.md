# Domain invariants, strict ABI checks and mechanical map audits

Load this reference when verifying domain or numerical laws, public headers and ABI contracts, or mechanical accuracy of `API_MAP.md` and `CODE_MAP.md`. Apply only the sections relevant to the project under test.

## 1. Ordinary domain and numerical invariants

Crash-free execution is necessary but insufficient. Test the core laws the software promises directly, using tolerances defined before running:

- **Symmetry and sign invariance:** Flipping a symmetric input (`+x ↔ -x`, swapping symmetric pairs, reversing orientation) should produce mirrored output within documented precision. Asymmetric clamps, sign mistakes and directional bias fail immediately.
- **Conservation and bounded drift:** Verify quantities that should stay conserved (totals, balances, mass, energy, passivity, checksums) over sustained multi-step runs rather than single-step smoke checks alone.
- **Resting equilibrium and zero runaway:** Stationary, pinned or zero-input states must remain within documented tolerance—no spontaneous drift, phantom triggers or boundary bleed.
- **Precision and scale extremes:** Exercise float and reduced-precision paths (`FP16`/`BF16`) with extreme scale ratios (`1:100` to `1:1000`), large coordinates, tiny non-zero deltas (flush-to-zero / `0/0`) and products that risk `Inf * 0 = NaN`.

## 2. Standalone public header and ABI checks

For libraries exposing public C, C++ or FFI headers (or language-equivalent public module contracts):

- **Standalone strict compilation:** Compile every public header as the sole `#include` in an empty translation unit under strict flags (for example `clang -std=c11 -Wall -Wextra -Wpedantic -fsyntax-only` and `clang++ -std=c++17 -Wall -Wextra -Wpedantic -fsyntax-only`).
- **Zero internal leakage:** Confirm public headers do not include private/internal headers, expose internal platform types or depend on caller-supplied macros.
- **Layout parity:** Where public C structs mirror internal structs, verify compile-time `static_assert` checks on `sizeof` and `offsetof` for every field.
- **Clean build diagnostics:** Verify library, app and test targets build cleanly from a fresh clean state without suppressing real warnings (`-Wshadow`, `-Wunused`, sign mismatch, uninitialized values).

## 3. Dual map contract (`API_MAP.md` and `CODE_MAP.md`)

Code Bounds keeps `API_MAP.md` and `CODE_MAP.md` enabled by default unless explicitly disabled per project. Keep them proportional, navigable (short orientation, stable links, project-relative paths and symbols) and cleanly separated:

- **`API_MAP.md` (caller-facing public map):** Quick-start integration, stability tiers (**Stable Core** vs. **Experimental / Lab**), public types/enums/constants/exported functions with exact signatures, return and error contracts, ownership (`who allocates / frees`), thread safety and minimal verified synthetic usage examples—with zero internal implementation clutter.
- **`CODE_MAP.md` (internal contributor map):** Repository architecture layers, internal files, dispatch boundaries, data/privacy boundaries, helpers/kernels (with exact data or tensor shapes and safety invariants) and a subsystem-to-verification-command matrix.

## 4. Mechanical bidirectional map drift audit

Do not rely on visual skimming when `API_MAP.md` or `CODE_MAP.md` is enabled. During read-only runs, report missing or stale maps without writing them; during authorized verification, run a scripted or grep cross-check against the actual revision to verify:

1. **Zero missing public symbols:** Every exported public function, type or enum appears in `API_MAP.md`.
2. **Zero stale or deleted symbols:** Every symbol and file path named in `API_MAP.md` and `CODE_MAP.md` still exists in the tested revision with matching signature or shape.
3. **Zero sensitive leaks:** Neither map contains credentials, tokens, secrets, personal usernames, local home paths or private machine identifiers (verify with `starcode.py --project . privacy scan`).
4. **Explicit blind spots:** Note any dynamically exported or runtime-registered symbols that static extraction cannot enumerate.
