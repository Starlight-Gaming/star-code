---
name: code-privacy
description: Prevent personal information and secret leaks, enforce privacy-safe anonymous publication by default, run deterministic local pre-publication checks, and trigger project-wide incident pauses on confirmed exposure.
metadata:
  version: "0.4"
  maturity: "beta"
---

# Code Privacy

Load and verify first—before Code Bounds, Plain English, project data, worker tasks or outward actions. Never publish personal data or secrets; guidance relies on host controls and local checks, not invisible guarantees.

1. **Handshake & synthetic data:** Main agents, supervisors, workers, subagents, automations and resumed sessions must verify the active privacy policy before receiving project data or publishing output. Use synthetic values in tests, prompts, logs, docs and fixtures.
2. **Anonymous default:** Autonomous work uses an owner-verified pseudonym/org name and safe noreply address. Push/publish permission never authorizes disclosing real identity; preserve legitimate contributor attribution and licenses, and never claim Git metadata makes a hosting account anonymous.
3. **Fail-closed gate:** Before committing, pushing, opening PRs/issues, releasing or publishing, run `starcode.py --project . privacy gate` on the exact revision/artifact (files, filenames, staged diffs, Git author/committer, messages, trailers, reachable history/refs, PR/release text, archives). Hold outward action if identity is unsafe or any check fails or cannot run. Zero Star Code telemetry or external scanning.
4. **Private reporting & redaction:** Report confirmed leaks immediately and privately (repo, path/ref/commit, category, current vs historical, evidence, coverage limits, next steps). Redact values by default (overrides verbatim display); separate confirmed leaks, suspected matches, benign credits and unchecked surfaces.
5. **Project-wide incident pause:** Investigate suspected matches locally without false alarms. On a confirmed leak, immediately pause the entire project (all supervisors, workers, automations), preserving work and evidence without deleting or rewriting history. Notify the owner once privately; permit only read-only assessment and safe containment until explicit owner remediation, verification and resume approval.
6. **Owner's private terms:** Never read, print, repeat or change the list yourself. To see, edit or add to it (`/star-privacy`), run `starcode.py privacy terms edit`; it opens in the owner's editor. Pass on only its one line.

See [publication gate](references/publication-gate.md) and [incident response](references/incident-response.md).
