# Scope and recovery playbook

## Read a grant

Record the owner's words, their source and order, project and revision, permitted actions and targets, exclusions, start/end conditions, current pause or revocation, and required supervision. Record the question a short answer resolved. “Yes” normally answers the last clear question. If two changes could fit, hold the affected change until clarified. Avoid storing personal details or credentials.

For each proposed action compare the actual target, effect, actor, purpose and current conditions to that record. A handoff can carry a valid grant forward. A stale receipt, an expired grant, a lifted pause for a different step, or another worker's consent cannot authorize execution. Notice a changed source identity, recheck affected reads and evidence, and establish whether the existing grant still applies.

## Keep one owner for an operation

A single coordinator represents the owner's current instructions. Use the established coordinator, supervisor and worker roles where available; a solo practitioner coordinates directly. Assign one executor for each mutation or shared resource. Write a bounded brief with actual project/source identity, allowed targets and effects, exclusions, dependency, completion condition, pause state, applicable grant, and exact instructions the lead read with revision or digest. Each recipient reads its own applicable instructions. Escalate a missing or stale receipt once through the known parent. Pause conflicting edits until ownership is resolved.

Keep delegated handoffs compact: pass file-backed task briefs or diff paths when a host supports subagents, ask workers for concise summaries (under 15 lines) with `path:line` evidence, and **verify absence claims** (“no issues”, “no matches”) with at least one targeted check before accepting them. Disallow recursive worker spawning unless explicitly authorized.

Relay revocation or pause to affected participants and verify acknowledgment before describing them as stopped. Do not assume an unresponsive participant has stopped. Keep read-only independent work within its own current grant during an ordinary task pause. Report questions through the coordinator and reuse the one answer for covered assignments.

## Privacy handshake, incident pause and default maps

- **Mandatory first-loaded privacy handshake:** Before passing project data or assigning work to any supervisor, coordinator, swarm worker, subagent, automation or resumed session, record their acknowledgment of the active Code Privacy policy digest (`starcode.py --project . workflow privacy-init --owner <worker>`). Workers missing a matching acknowledgment are held at assignment and admission.
- **Project-wide privacy incident pause:** Unlike an ordinary task pause (which blocks only dependent tasks while independent work continues), a confirmed Code Privacy breach (`workflow privacy-incident`) immediately pauses the entire affected project, bumps approval generation to invalidate stale worker receipts, and blocks late-joining workers, unattended runs and ordinary actions. Only supervised read-only incident assessment (`workflow admit --action read --incident-assessment`) is permitted until the owner directs remediation, checks verify the result, and the owner explicitly decides to resume (`workflow privacy-resolve`).
- **Default continuous maps (`API_MAP.md` and `CODE_MAP.md`):** Keep maps enabled by default (`workflow map-config` / `start --maps on|off --save`). Assign one map writer in multi-worker runs to prevent collisions, update maps incrementally alongside authorized edits rather than rescanning on unrelated turns, preserve user-authored map sections, keep read-only tasks strictly read-only, and never treat default mapping as permission to publish or modify excluded paths.

## Work while the owner is away

Require an explicit unattended grant for this finite task with permitted targets/actions, exclusions, duration and conditions. Carry its identity across covered work. Continue routine safe steps and contained tests without repeatedly asking. When a new dependency requires a supervised decision, mark that step and its dependents held and continue independent authorized work. Peer review can inform a safer option; it cannot supply consent, supervision or platform approval. Stop on completion, expiration, pause, revocation, or exhaustion of authorized work. Record routine autonomous tie-break rulings concisely (`Ruling: what — why — impact if changed`) and leave a private checkpoint (`starcode.py --project . workflow morning`) with completed, failed, blocked and pending outcomes. The owner returning does not automatically resume a sensitive operation.

## Detect competing instructions and triage stalled runs (read-only)

When conflicting rules or stale skill paths are suspected, run a read-only check (`python3 -B starcode.py --project . audit instructions`) to report exact instruction files, byte sizes, duplicate blocks and broken relative references. Present a minimal, reversible recommendation; never rewrite global user rules or disable other plugins without explicit authority.

When the owner asks why a session repeated work, stalled or missed a requirement, inspect only authorized project records (`.star-code/workflow.sqlite3`, git status/log and user-supplied excerpts). Reconstruct what was requested, what was granted, what actually ran and what blocked progress, then propose one concrete correction. Do not scrape unrelated raw session logs or claim a diagnosis from missing records.

## Check containment and recover safely

Identify where data and processes could go before execution. Inspect the authorized entry point and its transitive writes. Verify boundaries for link targets, system configuration, temporary outputs, session services, credentials, hardware and network as relevant. Record which restrictions are enforced by the host, which merely guide behavior and what remains unknown. If a fixture can reach unrelated data or live services, the affected test is blocked. Choose an already-authorized inert alternative when one can genuinely isolate the same check.

If something crossed a boundary, prevent further affected actions and tell the coordinator what happened, what changed, likely effects and remaining uncertainty. Retain private evidence within the existing boundary. Ask for recovery authority when the proposed repair, rollback or process stop would reach beyond that boundary. A convenient rollback or a later passing check does not erase the incident.
