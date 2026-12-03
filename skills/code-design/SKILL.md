---
name: code-design
description: Turn a project idea or feature change into a bounded design with interfaces, failure cases, tradeoffs and measurable acceptance checks. Use before implementing new behavior.
metadata:
  version: "0.1.0-beta.2"
  maturity: "beta"
---

# Code Design

Help the owner decide what the software should do and how they will know it works. If invoked alone, establish the allowed project, actions and outputs from the current request. Carry any existing scope and approval receipt forward. Work read-only unless an edit is already covered. Explain consequential choices in everyday language and ask only when the answer changes the outcome.

1. Start with the owner's goal and project profile. Identify who needs the behavior, the smallest useful result, existing behavior to preserve, excluded work and unresolved assumptions. Reuse the project's contracts and maps. Record which source you inspected.
2. Walk a user through a representative success and failure. Specify the entry point, accepted inputs, observable output, ownership, validation and error priority. Include persistence, retries, interruption and compatibility where those change the outcome. Put numbers and units on requirements when the owner supplied them.
3. Compare the smallest viable choices, including keeping the existing behavior when appropriate. Explain each practical benefit and cost. Label recommendations separately from decisions made by the owner. If requirements conflict, hold the affected choice and continue any independent part.
4. Give each acceptance criterion an observable result, verification owner, fixture or input, pass condition and evidence to retain. For a complex change, use the [acceptance and migration worksheet](references/acceptance.md). Capture assumptions, alternatives, decisions, known limitations and open questions in the project's existing approved record.
5. Order the implementation into bounded slices. Name the callers, dependencies, prerequisites, checks and recovery point for each. Hand cross-module ownership questions to Code Structure, local changes to the assigned implementer and the acceptance contract to Code Tester. Stop at the design if the request covers design alone.

Show the roadmap in the owner's language: completed, current, next and why each step matters. What has been specified, built and observed are three distinct milestones. New dependencies, purchases, publication and implementation need their own applicable authority.
