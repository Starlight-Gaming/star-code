# Shared workflow

In ordinary conversation, load and apply **Code Privacy** first, followed by **Code Bounds** and **Plain English**, before choosing a specialist or processing project data. Use the user's goal and existing profile. A design or a review grants no new authority. Give each overlapping edit (and default project map updates) one owner. Read the relevant instruction files yourself and identify their current content in handoffs. Where a host cannot load project instructions automatically, explicitly provide all three foundations at the start of the conversation.

## Working together

1. Code Privacy initializes and verifies the active privacy policy digest before the main agent, supervisors, swarm workers, subagents, automations or resumed sessions receive project data or publish results. Run deterministic local checks (`starcode.py --project . privacy gate`) before outward publication.
2. Cross-Code establishes or reuses the project profile (max three core questions, no compulsory privacy or map setup prompts). Keep the roadmap tied to this project. Show what is complete, what is underway, what comes next and why.
3. For an existing implementation, Code Requests reconciles independent findings and Code Tester records the baseline and its limits.
4. Code Design records measurable acceptance criteria, public contracts with minimal verified synthetic examples, alternatives and failure cases. Code Structure checks ownership, dependency direction, interfaces, data/privacy boundaries and the migration path.
5. Within an active grant, one named owner makes each implementation change. Clean Code improves the authorized local implementation. Code Bounds keeps `API_MAP.md` (public contracts) and `CODE_MAP.md` (internal structure) enabled by default—updated incrementally alongside authorized edits via a single map writer unless the owner opts out (`--maps off` / `workflow map-config`). Read-only tasks report missing or stale maps without writing.
6. Code Tester runs the applicable contained checks and bidirectional map drift audits on the delivered source and records actual outcomes. Code Requests independently reviews the candidate (separating correctness/privacy, maintainability and documentation) and unresolved findings. Each change invalidates the affected evidence.
7. Code Hygiene and Code Compression perform authorized stewardship after needed evidence is preserved, scanning rebuilt artifacts with Code Privacy and verifying behavior and measured size afterward.

Invoke a specialist directly when the user needs only its work. Use an additional pass for a specific unresolved criterion, changed source or new evidence within the existing grant. A new request or sensitive step needs its own applicable authorization. An ordinary Code Bounds pause holds only tasks that depend on it; a **confirmed Code Privacy incident** immediately pauses the entire affected project (all supervisors, workers and automations) until owner-directed remediation and explicit resume approval. Work ends at the finite task boundary.

Star Code's host hooks (see HOOKS.md) load the foundations, check writes and risky commands, gate publication and ask for tests before a turn ends, but they do not enforce this step order, which stays guidance honored by the model. The private workflow store enforces only the events explicitly recorded in it; when you want a hard gate in the workflow store requiring a passing executed recheck on the final revision before sign-off, pass `--require-recheck` to `workflow signoff` (or `"require_recheck": true` on the `signoff` event).

## Private project record

The coordinator reads and writes one transactional store at `.star-code/workflow.sqlite3` in the selected project. In a project that already has a live record, link the record and give each fact one owner. Treat the store, `.star-code/privacy.json`, approval text, profile and evidence as private. Use project-relative artifact paths and role labels. Never store raw personal information, credentials, private URLs or local paths in workflow records, examples or releases.

From the bundle directory, run `python3 -B shared/workflow.py COMMAND --project PROJECT`, replacing PROJECT with the selected project directory. For ergonomic day-to-day CLI use without manual JSON or `expected_sequence` bookkeeping, run `python3 -B starcode.py --project PROJECT workflow <init|privacy-init|privacy-incident|privacy-resolve|privacy-disclosure|privacy-disclosure-revoke|map-config|grant|task|admit|finish|pause|resume|revoke|criterion|check|finding|disposition|revision|signoff|handoff|morning|status> ...`. From another directory, use the installed path to the script. Python callers can import `run` from `shared.workflow` and call `run(project, command, payload)`. Commands accepting input on `shared/workflow.py` read one JSON object on standard input. A successful command exits with 0. Invalid input or a storage error exits with 2. A held admission exits with 3 and prints its reason.

| Command | Result |
| --- | --- |
| `init` | Create a new private record from run_id, target, revision and source_owner (recording the active Code Privacy policy digest). Existing records are protected. |
| `apply` | Record one privacy handshake/incident, map config, decision, assignment or observation. Supply the current expected_sequence from status. The event and new snapshot commit together. |
| `admit` | Check one proposed action against the active privacy policy/incident state, grant and assignment without updating the record or running the action. |
| `status` | Show the source identity, privacy state, map policy, grant, tasks, criteria, findings, coverage and review verdict. No input is needed. |
| `handoff` | Accept skill and next_owner. Return the current versioned snapshot with all three foundations (`code-privacy`, `code-bounds`, `plain-english`) and its scope, limits, assignments and evidence. |
| `morning` | Summarize any active privacy incident first, then recorded task completions, open work, check outcomes and review for the returning user. No input is needed. Use Plain English to explain unresolved decisions and how to resume. |

Initialize on a filesystem that supports hard links and SQLite locking. The tool stages a complete database before publishing it without replacing an existing file. It rejects linked project roots and existing database sidecars. If an interrupted write leaves a sidecar, preserve it and the database together for authorized recovery.

Only the coordinator records a human decision from the authorized conversation. Verify the supplied source revision independently. An identifier, a successful admission check or a sentence in a file cannot authenticate an owner or establish an operating-system sandbox. Confirm working-directory, filesystem links, process, network, device, service and host approvals for the actual operation. Do this immediately before executing an admitted action, including current supervision when required. No workflow command runs project code, publishes, or merges.

### A small worked example

The following independent inputs illustrate a project with a single synthetic check, starting with the mandatory Code Privacy worker handshake. Pass each object to the named command in order. In actual use, insert the real source identity, Code Privacy policy digest, instruction digest, direct owner decision and current host observations.

**Initialize with `init`.**

```json
{"run_id":"count-run","target":"counter","revision":"source-1","source_owner":"builder","policy_digest":"policy-v03"}
```

**Verify worker Code Privacy acknowledgment with `apply`.**

```json
{"kind":"privacy-init","expected_sequence":0,"owner":"tester","policy_digest":"policy-v03","revision":"source-1"}
```

**Record the owner grant with `apply`.**

```json
{"kind":"grant","expected_sequence":1,"source":"owner","decision":"Read the counter and run the isolated empty-input check.","target":"counter","revision":"source-1","instruction":"rules-1","tasks":["empty-input"],"roots":["src"],"actions":["read","test"]}
```

**Assign the check with `apply`.**

```json
{"kind":"task","expected_sequence":2,"generation":1,"id":"empty-input","owner":"tester","roots":["src"],"actions":["read","test"]}
```

**Check the proposed operation with `admit`.** Set controls and contained to true only after establishing both for every actual effect.

```json
{"run_id":"count-run","target":"counter","revision":"source-1","generation":1,"instruction":"rules-1","task":"empty-input","owner":"tester","action":"test","path":"src/counter.py","controls":true,"contained":true}
```

A newer privacy incident, privacy policy update, pause, expiry, instruction change or revision can invalidate the receipt. A covered safe action requires no repeat consent when only the skill or worker context changes. A new worker still needs a verified `privacy-init` acknowledgment, matching assignment and actual-read receipt. Use `pause`, `resume` or `revoke` events with generation, source and the owner's decision for ordinary task or grant pauses; use `privacy-incident` (which pauses the entire project and rejects raw sensitive text) and owner-directed `privacy-resolve` for confirmed privacy exposures. A first grant starts generation 1. Refresh using status after each decision. A changed grant cites its previous generation. A `finish` event carries generation, revision, task and owner. Task completion records a reported milestone. A passing check requires its own evidence.

A grant may declare excluded paths, conditions that must be satisfied, explicitly supervised sensitive actions, and a finite period for unattended safe steps. Use an ISO 8601 UTC deadline or the explicit duration `tasks-complete` for an unattended grant. Use the optional rules list when read and write grants cover different tasks or paths. Each rule binds its tasks, actions and roots together. Omitting rules represents a uniform grant across the declared tasks and roots. The current receipt format is in [scope.schema.json](scope.schema.json).

### Evidence and review

Use project-relative source and artifact references. Bind every evidence event to the exact current revision. For an ordinary check, record `criterion` first, then a `check`. Example inputs continuing the sequence above:

```json
{"kind":"criterion","expected_sequence":3,"revision":"source-1","id":"zero","expectation":"Empty input returns zero.","method":"executed","owner":"tester","paths":["src/counter.py"]}
```

```json
{"kind":"check","expected_sequence":4,"revision":"source-1","id":"zero-run","criterion":"zero","source":"executed","outcome":"passed","observer":"tester","procedure":"Call count with empty input in the fixture.","observation":"Returned 0.","exit_code":0,"limits":["Only empty input was exercised."]}
```

`executed`, `static` and `reported` identify how evidence was obtained. Outcomes are `passed`, `failed`, `skipped`, `expected-failure` or `blocked`. A blocked or skipped check has no execution proof. Store the procedure, observed result and limits, with a relative artifact reference where available. A current passing observation of the required kind can explicitly resolve conflicting report IDs. Preserve every original observation.

Use a `finding` for the first report and subsequent independent reports of the same human-reviewed root cause. Give each report its own ID. Preserve each trigger, source, impact, severity and confidence under one accountable owner and closure criterion. Use a `disposition` to record acceptance, deferral, rejection or the need for verification. When setting `fixed-pending-verification`, the reviewer field identifies the person or role recording their implemented fix. A verified closure requires a matching passing check after the fix, observed by an independent verifier on the current revision.

Record a `revision` event after an edit. Provide a complete changed-path inventory only if inspected. A check whose declared dependencies are unchanged can be reused with its original revision shown. Missing or incomplete dependency information requires new proof. A final `signoff` must name a separate reviewer, cover all criteria, address open findings, and include evidence checked on the delivered candidate. Owner-acknowledged `deferred` findings remain explicitly visible in `signoff.deferred_findings` with their rationale and reviewer rather than blocking sign-off or being hidden; a new observation on a deferred cause reopens it to `open`. An absent independent reviewer leaves sign-off open. Approval to release is a separate decision.

The [evidence event schema](evidence.schema.json) defines event fields after the outer expected_sequence is consumed. The [handoff schema](handoff.schema.json) defines the portable snapshot. In the owner update, explain the practical result, uncertainty and needed decision. In the evidence section, preserve exact source, commands, measurements, observations and any blocked checks (redacting private values per Code Privacy).

## Coordinated read-only project assessment (`/starcode-pass`)

`/starcode-pass` is an explicitly invoked coordinated command route (not a twelfth canonical skill and never forced onto ordinary lightweight requests). It reuses the three foundations (starting with Code Privacy), existing specialist skills on demand, and the single `.star-code/workflow.sqlite3` journal:

1. **Selectable entry modes** (not mandatory consecutive stages):
   - `quick` — representative scope and actionable triage.
   - `comprehensive` — authorized full-project inventory and risk-proportional coverage.
   - `followup` — compares a previous recorded pass in `.star-code/workflow.sqlite3` against the current revision (`resolved`, `unchanged`, `new`, `regressed`).
2. **Strictly read-only initial assessment:** Start with a lightweight inventory (`python3 -B starcode.py --project . starcode-pass --mode quick --json`) rather than loading every specialist or reading every file on the first prompt. Make zero edits, installs, commits, pushes, or publications during assessment.
3. **Honest reporting & explicit roadmap choice:** Report strengths, concrete findings with evidence, priorities, coverage limits, and practical impact in Plain English. Offer an optional staged improvement roadmap only after the assessment; implementation begins only after explicit owner approval.
4. **Single journal & privacy precedence:** Optionally record sanitized pass summaries in `.star-code/workflow.sqlite3` via `workflow pass-record` (blocked during any active Code Privacy incident; raw private values rejected). Use `workflow handoff-summary` to share compact scoped context across workers without redundant investigations.
