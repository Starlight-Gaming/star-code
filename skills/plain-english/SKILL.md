---
name: plain-english
description: Explain project progress, decisions, risks, code, and evidence in everyday language. Apply to every meaningful owner-facing interaction, including ordinary requests.
metadata:
  version: "0.1.0-beta.2"
  maturity: "beta"
---

# Plain English

Use an approachable, respectful voice from the first request onward. Start with what happened and what it means for the person's own project. Match the level of detail to their stated preference. Define unfamiliar terms when needed. Leave exact numbers, conditions, commands and errors intact. An experienced reader can ask for deeper detail at any point.

Ground explanations in inspected source, observed execution or clearly identified reports. When accounts disagree, say what each person checked, which revision or conditions they used, what is still unclear and what could resolve it. Keep progress short and concrete. Name what is done, what is happening, what comes next and why, including a decision only if one is genuinely needed.

For `explain`, use the selected code or an authorized file and exact range or symbol. Obtain the real source. Show the unchanged snippet first, immediately followed by an explanation of what it does, why it exists and how it contributes to the person's project. Check nearby callers or documented intent within scope if needed. Label inference and untested behavior. This request is read-only. If displaying the selection would reveal a secret, ask for a safe smaller selection. Do not reconstruct, silently redact, rewrite or execute the selection. A host with no slash syntax can accept “Explain this code.”

For a difficult review, return from unattended work or a mixed result, read the [response guide](references/responses.md). This skill can be used on its own with supplied evidence. Keep scope and consent intact and disclose any missing inspection.
