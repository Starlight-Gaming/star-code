# Acceptance and migration worksheet

Use this worksheet for substantial or multi-file designs. For simple 1–2 file tasks, a compact `[Step] → verify: [observable check]` list in the main response is enough.

## Global Constraints and Review Focus

- **Global Constraints:** Copy the owner's verbatim non-negotiable constraints (compatibility, latency/size budgets, platform targets, privacy/safety boundaries) here so later implementation slices cannot silently drop them.
- **Review Focus (top 3–5 implied failure modes):** List the highest-risk edge cases not obvious from the happy path (empty/malformed input, duplicate retry, interrupted write, concurrent caller, boundary scale) and bind each to an explicit test or fixture.

## Slice Contract Template

For each implementation slice, record:
- **Slice ID & owner:** Matching the task ID if tracked in `.star-code/workflow.sqlite3`.
- **Files / scope:** Project-relative paths touched and callers affected.
- **Interfaces:** `Consumes:` existing symbols/formats relied on; `Produces:` exact new or updated signatures, return types and error contracts.
- **Acceptance check:** One sentence of the form “Given [starting state], when [user action], the user observes [result],” plus the verification method (`executed` or `static`), fixture/input, pass condition and exact threshold where required.
- **Recovery point:** How to roll back this slice cleanly without breaking earlier slices.

## Common Risk Checks

| Decision to make | Evidence to collect |
| --- | --- |
| Can an old saved record be opened after an update? | Load an untouched older fixture through the normal entry point. Record expected fields and behavior. |
| Is retry safe if saving fails halfway through? | Inject an ordinary write failure into a contained fixture. Compare committed state before retry, then verify one complete result after retry. |
| Is the change usable from the original workflow? | Exercise the action from the normal user-facing entry point. Include one missing or invalid input. |
| Can a failed rollout be reversed? | Name the previous compatible format, restore procedure and any irreversible effects. Obtain a decision before crossing that boundary. |

Use only the rows the actual feature needs. A requirement without a verification method remains open. If an existing contract conflicts with the preferred design, explain both constraints plainly and present the smallest compatible alternative.
