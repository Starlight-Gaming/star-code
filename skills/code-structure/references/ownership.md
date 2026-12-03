# Ownership and migration

Trace one value or resource from creation, through its callers, to release. Write down who may change it, what synchronization applies, what happens on early failure and whether a second owner can observe partial state. For build-time inputs, trace which rule creates the input, which target consumes it and which version or platform choice affects the result.

| Source evidence | Questions to resolve |
| --- | --- |
| Two modules validate the same stored field | Do they accept the same values and choose the same error first? Is the caller contract shared? |
| A public module imports a platform implementation | Can callers build on other targets? Which interface would preserve that dependency boundary? |
| A module registers a callback during startup | Who owns cancellation? Can teardown run after partial initialization? |
| Builds succeed only with previously generated inputs | Which clean-build dependency or pinned tool is missing? What evidence demonstrates a fresh build? |

Write each migration slice as a change in ownership with a check and recovery point. For example, moving one parser behind an existing interface first requires showing that both old callers have matching validation order. If their errors differ intentionally, preserve each policy. Verify both call paths after changing their dependencies. If the new owner depends back on the old module, the cycle is still open.

For a historical baseline that cannot be executed, retain what the source establishes, state what could not run and identify the smallest future check that would answer the question.
