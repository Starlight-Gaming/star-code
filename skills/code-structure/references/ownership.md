# Ownership and migration

## Trace ownership and build boundaries

Trace one value or resource from creation, through its callers, to release. Write down who may change it, what synchronization applies, what happens on early failure and whether a second owner can observe partial state. For build-time inputs, trace which rule creates the input, which target consumes it and which version or platform choice affects the result.

| Source evidence | Questions to resolve |
| --- | --- |
| Two modules validate the same stored field | Do they accept the same values and choose the same error first? Is the caller contract shared? |
| A public module imports a platform implementation | Can callers build on other targets? Which interface preserves that dependency boundary? |
| A module registers a callback during startup | Who owns cancellation? Can teardown run after partial initialization? |
| Builds succeed only with previously generated inputs | Which clean-build dependency or pinned tool is missing? What demonstrates a fresh build? |
| A module or export appears unused | Did a whole-tree search check dynamic imports, reflection, string keys, CLI entrypoints and configs? |

## Reversible migrations (Expand → Migrate → Verify → Contract)

Use this four-stage sequence for data schemas, saved files, config formats, public APIs, protocols or major dependency transitions:

1. **Inventory readers and writers:** List every producer, consumer, stored format, compatibility window and version constraint before proposing changes.
2. **Expand (additive, backward-compatible):** Add the new field, format, adapter or endpoint while keeping existing readers and writers working across mixed versions. Keep every intermediate commit buildable and testable.
3. **Migrate & Verify:** Move one ownership boundary or caller group per verified slice. Ensure migration steps are idempotent on retry, leave partial failures observable and recoverable, and verify BOTH untouched legacy fixtures and new fixtures along with the rollback path.
4. **Contract (separate authorization required):** Stop after verification while legacy compatibility is still intact. Remove deprecated paths, old columns or compatibility shims only after explicit separate owner authorization and confirmed caller migration.

## Structural migration slices

Write each cross-module slice as one ownership change with an acceptance check and recovery point. For example, moving a parser behind a shared interface first requires proving both callers share validation order (or explicitly preserving distinct policies). Verify both call paths after rewiring; if the new owner still imports the old module, the cycle remains open.

For a historical baseline that cannot run locally, retain what source inspection proves, state what could not run and name the smallest check that would close the gap.
