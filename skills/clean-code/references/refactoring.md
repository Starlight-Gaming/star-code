# Refactoring playbook

## Compare complete responsibilities

Trace the public entry point into the affected code. For each candidate extraction, list inputs, decisions, outputs, mutable state, failures, cleanup and side effects in order. Compare all call sites before combining similar code. Two validation branches can look alike while choosing different errors when both fields are invalid. Check that detail with a case supplying both invalid fields.

Prefer a local simplification, then a cohesive private helper if it improves the caller. A shared typed helper is useful when multiple places repeat the same policy, shape checks, units or conversion rules and it prevents a concrete mistake. Preserve the cost, ordering and lifetime requirements of each caller. Keep the distinct policy visible where it belongs. Choose a module boundary only for an approved ownership or lifecycle reason. Line counts alone cannot identify a good boundary.

Check all readers of removed state, including reflection, generated bindings, macros, stored formats and compatibility data. Check string literals and persisted keys after mechanical renames. Examine callbacks, failure precedence, atomic writes and cancellation around flattened control flow. Test public integration paths before deleting old logic.

## Public clarity and frequent paths

Describe public inputs, valid ranges, errors, ownership, resource lifetime, synchronization and compatibility. Preserve established parameter ordering, type layout and output conventions. Distinguish supported and experimental interfaces from internal helpers. Where a more expressive public type would change existing callers, present it as a separate decision. Check self-contained public declarations and dependencies. Fix the cause of an applicable warning and retain meaningful diagnostics.

In frequent operations, look for changes in allocation, copying, locking or repeated work. Pass the relevant benchmark or counter to the verifier. A source transformation that looks cheaper still needs a measurement before anyone claims a speed improvement.

## Preserve useful explanations

Check each affected comment against the actual implementation. Retain licensing, attribution, tool directives, documentation consumed by public callers, executable examples and warnings whose placement protects a sensitive invariant. If the project asks to relocate ordinary explanations, use its existing engineering documentation with project-relative file and stable symbol. Preserve the author's meaning and distinguish quoted text from new explanation. Leave an uncertain safety comment in place pending verification.

Trace constants, thresholds and ordering barriers to a requirement, calculation or test. Record why each safeguard matters when that reason can be established. Flag untraceable rationale for the owner. Update the caller map for actual public contract changes and the contributor map for moved code, internal ownership, shapes and tests. Check the project overview and established engineering notes for newly inaccurate claims.
