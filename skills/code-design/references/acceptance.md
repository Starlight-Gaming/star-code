# Acceptance and migration worksheet

For each requirement, fill in one sentence of the form “Given [starting state], when [user action], the user observes [result].” Add the method that can prove it. State the exact threshold for timing, fidelity or size when one is required. For a behavior-preserving change, identify the comparison baseline and the outputs that must agree.

| Decision to make | Evidence to collect |
| --- | --- |
| Can an old saved record be opened after an update? | Load an untouched older fixture through the normal entry point. Record expected fields and behavior. |
| Is retry safe if saving fails halfway through? | Inject an ordinary write failure into a contained fixture. Compare committed state before retry, then verify one complete result after retry. |
| Is the change usable from the original workflow? | Exercise the action from the normal user-facing entry point. Include one missing or invalid input. |
| Can a failed rollout be reversed? | Name the previous compatible format, restore procedure and any irreversible effects. Obtain a decision before crossing that boundary. |

Use only the rows the actual feature needs. A requirement with no verification method remains open. If an existing contract excludes the preferred design, explain both constraints and offer the smallest compatible alternative. The final handoff ties the contract to the candidate revision when it exists.
