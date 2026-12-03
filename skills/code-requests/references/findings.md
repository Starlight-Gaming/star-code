# Finding and closure playbook

For each canonical issue, record its stable identity, requirement, expected and observed behavior, root cause or hypothesis, impact, priority, confidence, affected paths and symbols, source revision, evidence class and origin. Include one accountable owner, acceptance criteria, validation method, linked confirmations and current disposition.

Prioritize by consequence, reach and reproducibility. A low-confidence high-consequence concern remains visible with the uncertainty stated. Record proposed design alternatives as choices where multiple implementations satisfy the contract.

Example: one reviewer observes duplicated list entries after a retry. Another observes an item count increasing after the same interrupted save. If both trace to a shared unguarded append, preserve both triggers under one root cause. If the count changes because the display separately caches an old result, keep that cause separate. Unknown causes stay provisional until a trace or controlled observation distinguishes them.

A reported implementation can move an accepted item to fixed-pending-verification. Verify the original trigger and the affected normal entry point at the delivered revision. Record the observed result, source identity and limitation. When verification is blocked, keep the reason visible. A prior pass on a different source can support context but cannot close the current candidate. Reopen or invalidate affected checks if the candidate changes.

Keep accepted, deferred, rejected, duplicate and blocked records traceable. Link a duplicate to its canonical record and preserve unique evidence. For any external action, use the owner's approved destination, share only the authorized material and record the outcome.
