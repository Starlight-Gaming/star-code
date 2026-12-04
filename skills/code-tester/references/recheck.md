# Recheck after cleanup

Receive the pre-cleanup tested source, full candidate diff or content inventory, changed callers and responsibilities, preserved contracts, baseline results, known failures, map changes and test containment. Record both baseline and candidate identities (commit plus working diff or content digest). A missing baseline limits any claim of equivalence. Compare the actual candidate to the supplied identity before accepting results.

## Compare observable contracts before and after

Use the same public entry points, options and representative inputs on both snapshots, using separate contained fixtures. Select checks from the responsibilities actually touched:

| Changed area | Concrete before/after evidence |
| --- | --- |
| Public API & headers | Standalone strict header compile, `sizeof`/`offsetof` parity, structured error codes, ownership/thread-safety contract, mechanical `API_MAP.md` sync |
| Hot-path helpers / builders | Identical generated output or observable numerics, zero added heap allocations or locks, latency within baseline budget |
| UI construction or navigation | Control order/IDs, labels, ranges, defaults, enabled/visible state, focus/accessibility behavior, persisted selection and callback outcomes |
| Profile / settings operations | Pending edits, assignment, conflict/rebase, save refusal, cancellation, persisted state and recovery after interruption |
| Status / scheduler orchestration | Missing, malformed and stale inputs; locks; observable atomic rollback under mid-batch failures; message precedence |
| Shared file publication | Exact bytes, permissions, write/commit order, error causes and cleanup under open/write/commit failures |

Verify success paths along with failure, cancellation, retries, partial state, notification order and recovery wherever touched. A moved helper can still change when a callback runs or how long a resource lives. Compare raw outputs if exact equality is required. Document normalization of genuinely nondeterministic fields and keep any contractual difference visible.

## Verify delivered candidate and stop cleanly

Check affected public interfaces, package membership, referenced files, mechanical `API_MAP.md` / `CODE_MAP.md` sync (zero missing or stale symbols) and applicable performance budgets. Run the prior reproductions, targeted checks and then the relevant integrated suite on the final candidate. Record any pre-existing failure separately from a cleanup-introduced regression. Tell the coordinator which evidence was rerun and which was retained. Identify source verification, package verification and live installation separately.

Return the verdict, blockers and specific follow-up criteria. A failed recheck can return one scoped finding to the responsible owner. **Never invoke Clean Code again automatically from a recheck**; starting another cleanup cycle requires explicit authority and a concrete unresolved criterion or new evidence.
