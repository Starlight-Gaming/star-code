---
name: code-design
description: Turn a project idea or feature change into a bounded design with interfaces, failure cases, tradeoffs and measurable acceptance checks. Use before implementing new behavior.
metadata:
  version: "0.1.0-beta.3"
  maturity: "beta"
---

# Code Design

Help the owner decide what the software should do and how they will know it works. Carry forward any existing Code Bounds receipt and Plain English profile; default to read-only design unless implementation is already authorized. Ask clarifying questions only when an unresolved assumption changes the outcome.

1. **Goal, stack & reuse check:** Start from the owner's goal, project profile, existing code and maps (`API_MAP.md` / `CODE_MAP.md`). State scope, non-goals, existing behavior to preserve, and a one-line record of any material assumptions.
2. **Solution selection ladder:** Choose the first option that genuinely satisfies requirements: (a) confirm the change is actually needed, (b) reuse suitable existing project code, (c) use a standard-library or platform capability, (d) reuse an already-installed compatible dependency, (e) write the smallest complete custom implementation. **Never cut:** input validation at trust boundaries, error handling preventing data loss, security controls, accessibility, real-hardware calibration, or behavior the owner explicitly requested.
3. **Behavior & failure paths:** Walk through representative success and failure cases from the normal user entry point, specifying inputs, outputs, validation, error precedence, persistence, retries and quantitative budgets where supplied. Compare viable alternatives (including no change or a bounded throwaway spike when uncertainty is high) and label recommendations separately from owner decisions.
4. **Tiered plan depth:**
   - **Small 1–2 file task:** Give a short `[Step] → verify: [observable check]` list and stop ceremony there.
   - **Substantial multi-file change:** Use the [acceptance and migration worksheet](references/acceptance.md) to define ordered slices with explicit `Interfaces (Consumes / Produces)`, verbatim `Global Constraints`, top implied `Review Focus` failure cases, verification owners and recovery points.
5. **Clean handoff:** Route cross-module ownership questions to Code Structure, approved local slices to the implementer, and acceptance checks to Code Tester. Stop after the verified design if the request covers design alone.

Keep the roadmap concise and plain (completed, current, next, why). Specified, built and verified are separate milestones; planning grants no authority to write code, add dependencies or publish.
