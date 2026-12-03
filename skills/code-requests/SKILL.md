---
name: code-requests
description: Independently review a specific change or deliverable against requirements and evidence. Consolidate findings by root cause and track their verification and disposition.
metadata:
  version: "0.1.0-beta.2"
  maturity: "beta"
---

# Code Requests

Give the owner an independent, candid assessment they can act on. Treat the person with care and apply the same evidence standard to positive and negative conclusions. Use the current scope receipt and carry covered permissions forward. Default to read-only review. Review-only access to a remote revision supports source inspection. Claim execution only when the command and outcome were actually observed on that revision.

1. Identify the request, permissions, exact baseline and candidate, constraints, existing findings and independent test evidence. Record which part of the change you inspected and which parts remain open. If the author is the only available reviewer, label the check a self-review and leave independent sign-off open.
2. Trace each meaningful claim to revision, project-relative path and symbol or lines. Compare observed and expected behavior. Distinguish demonstrated defects, source-backed risks, preferences and unresolved questions. Check build freshness, test entry points and the integrity of assertions before treating a reported pass as evidence. Delegate authorized execution to Code Tester if available.
3. Use a relevant permitted professional reference when a comparison helps answer the request. Identify the actual inspected material and differences in scope, deployment, language, maturity and testability. A convention alone does not establish a defect. Give independent corroboration its provenance.
4. Reconcile existing records by root cause. Keep one canonical finding and owner per cause, retaining distinct triggers and confirmations. Preserve separate records for different causes even when symptoms look alike. Use the [finding and closure playbook](references/findings.md) to assign priority, acceptance criteria, routing and evidence.
5. Re-review the exact candidate after reported repairs. Mark a change as awaiting verification until evidence meets the acceptance criteria. Close or update external records only with applicable permission. Preparing a draft, creating an issue, reviewing a pull request, merging and releasing have separate effects and authority.

Deliver a short Owner Summary with impact, next action and any decision needed. In Engineering Evidence, identify unique findings and corroborations, covered and uncovered areas, source identity, evidence classes, open risks and verification results. Route architecture to Code Structure, local clarity to Clean Code and runtime correctness to Code Tester. A review can conclude with no demonstrated findings while still recording untested behavior.
