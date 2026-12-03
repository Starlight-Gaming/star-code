# Recovery before cleanup

For each proposed change, record the relative path, content identity or inventory, current owner or producer, active consumers, byte count, permitted action and restoration method. Recheck that the entry still points inside the approved root. A recursive move or removal affects everything under a directory, including hidden and newly added files.

| Candidate | Evidence to obtain | Disposition |
| --- | --- | --- |
| Generated fixture or spare build | Exact source and configuration, tool versions, rebuild procedure and confirmation that the inputs are available | Stage a reversible change only if the current grant covers it and no active job or retained check needs it |
| User edit, worktree, private configuration or deployed content | Current use, ownership and retention instructions | Protect the item and all required inputs |
| Failure log or reference capture | Which finding, revision and check depend on it | Retain it until an authorized evidence owner confirms an adequate retained copy |
| Uncertain file or mixed directory | What is known and what is missing | Preserve it, continue with independent covered items, and describe the single decision needed |

A reproducible artifact needs a credible rebuild path. When recovery is consequential, demonstrate it in an authorized isolated location and compare the results using the contract that matters. A path in a manifest or a successful backup command does not establish that a recoverable copy exists.

If backup was explicitly requested, use its approved destination and minimum necessary content. Exclude credentials, unrelated files and personal diagnostics. Independently read back the stored revision or content digest and verify the required files can be restored. If backup, storage, or verification falls outside the grant, retain the source. Preserve both copies on an identity mismatch.

Report the bytes moved out of the workspace separately from bytes freed on the volume. Record measurement units, time and any competing activity that affects interpretation. A staged copy can increase storage until its original is removed. Preserve a restore path and any retention deadline for staged material.
