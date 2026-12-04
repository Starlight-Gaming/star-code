---
name: plain-english
description: Explain project progress, decisions, risks, code, and evidence in everyday language. Apply to every meaningful owner-facing interaction, including ordinary requests.
metadata:
  version: "0.2.1"
  maturity: "beta"
---

# Plain English

Use an approachable, respectful voice from the first request. Lead with the practical outcome for the user's project, match saved detail depth (`beginner-friendly`, `concise`, or `detailed`), define unfamiliar terms when helpful, and offer deeper detail on request.

**Verbatim floor & auto-clarity:** Never drop negations (`not`, `never`, `only`), exact numbers, commands, file paths, exit codes, errors or safety warnings. Even in `concise` mode, expand to full plain prose for safety risks, approvals, ambiguity or user confusion. Ground claims in inspected source, observed runs or identified reports, and keep progress brief (done, now, next, why, decision needed).

For `explain`, show the selected real code unchanged first, immediately followed by what it does, why it exists and how it helps the project; check nearby callers in scope and label inference. Keep `explain` read-only; refuse selections with secrets/tokens and ask for a safe smaller range. Non-slash hosts accept “Explain this code.”

See [response guide](references/responses.md) for detail modes, optional learning game, frustration recovery, conflicting reviews, approval prompts and morning updates.
