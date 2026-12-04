# Refactoring playbook

## Compare complete responsibilities and callers

Trace the public entry point into the affected code and grep every caller of any function you touch. For each candidate extraction, list inputs, decisions, outputs, mutable state, failures, cleanup and side effects in order. Compare all call sites before combining similar code: two validation branches can look alike while choosing different errors when both fields are invalid—check that with a case supplying both invalid fields.

Prefer a local simplification, then a cohesive private helper if it makes callers clearer. A shared typed helper earns its place when multiple sites repeat the same policy, shape checks, units or conversion rules and prevents a real mistake. Preserve cost, ordering and lifetime guarantees of each caller, and keep distinct policies visible where they belong. Choose a module boundary only for an approved ownership or lifecycle reason; line counts alone never define a good boundary.

Keep edits surgical: do not reformat untouched code, rename unrelated symbols, or delete pre-existing dead code outside your scope. Remove only newly orphaned helpers/imports created by your own edit, and list unrelated dead code as a separate note for the owner.

Check all readers of removed state, including reflection, generated bindings, macros, stored formats and compatibility data. Check string literals and persisted keys after mechanical renames. Examine callbacks, failure precedence, atomic writes and cancellation around flattened control flow. Test public integration paths before deleting old logic.

## Public clarity and frequent paths

Describe public inputs, valid ranges, errors, ownership, resource lifetime, synchronization and compatibility. Preserve established parameter ordering, type layout and output conventions. Distinguish supported and experimental interfaces from internal helpers. Where a more expressive public type would change existing callers, present it as a separate decision. Check self-contained public declarations and dependencies. Fix the cause of an applicable warning and retain meaningful diagnostics.

In frequent operations, look for changes in allocation, copying, locking or repeated work. Pass the relevant benchmark or counter to the verifier. A source transformation that looks cheaper still needs a measurement before claiming a speed gain.

## Preserve useful explanations and track deliberate shortcuts

Check each affected comment against the actual implementation. Retain licensing, attribution, tool directives, public docstrings, executable examples and warnings whose placement protects a sensitive invariant. When relocating ordinary explanations into `DEVELOPMENT.md` or established engineering notes, include project-relative file and stable symbol provenance and keep uncertain safety comments inline pending verification.

When intentionally choosing a simpler implementation with a known ceiling (for example, an in-memory map instead of a distributed cache), leave one concise inline marker:

`shortcut: <the limit or ceiling>, <the concrete trigger to upgrade>`

Run `python3 -B starcode.py --project . audit shortcuts` for a read-only debt ledger listing every marker and flagging entries missing an upgrade trigger (`no-trigger`). Never cut trust-boundary validation, data-loss error handling, security controls, accessibility, real-hardware calibration, or requested behavior as a shortcut.

Trace constants, thresholds and ordering barriers to a requirement, calculation or test. Update `API_MAP.md` for actual public contract changes and `CODE_MAP.md` for moved code, internal ownership, shapes and tests.
