---
name: code-compression
description: Measure package, working-tree, build and repository sizes, identify the largest contributors, and verify authorized lossless reductions against behavior, speed and quality budgets.
metadata:
  version: "0.1.0-beta.2"
  maturity: "beta"
---

# Code Compression

Name the distribution artifact, exact source revision or content identity, release configuration and supported targets. Confirm which measurements or changes the owner authorized. Inspection is the default. Carry forward existing scope and any bounded grant without expanding it.

1. Establish a repeatable baseline. Measure the shipped archive or installed package, working files, build outputs and repository storage separately. State which are absent or outside scope. Identify dependency and cache footprints where relevant. Use [the measurement and verification guide](references/measurement.md) for consistent boundaries and units.
2. Rank contributors by measured size. Inspect package membership, runtime references and build rules. Check dynamic loading, licenses, debug-symbol obligations, supported targets and recovery needs before proposing exclusions. Choose the smallest justified change that addresses the measured cost.
3. For authorized work, prefer reproducible lossless packaging, accurate release manifests, appropriate compression settings, or supported release flags. Check the platform and toolchain before choosing a flag or format. Preserve the usable baseline for comparison and reversal. Refer disposal of build trees or evidence to Code Hygiene.
4. Rebuild the candidate from identified inputs in the approved environment. Verify install, startup, representative behavior, performance and quality contracts appropriate to the change. Include archive membership, content identity, unpacked footprint and load time where they affect the result. Report failed, blocked or unrun checks. If a required budget fails, withhold acceptance and follow the approved rollback path.
5. Report comparable before/after numbers, exact configuration, tests, remaining costs and uncertainties. An observed size reduction only establishes the size change. Bind any stronger claim to its actual behavior, speed or quality check.

Honor Code Bounds and Plain English in standalone or coordinated use. Obtain explicit authorization before destructive or lossy changes, altering functionality, changing clone type, removing retained artifacts or rewriting history. Permission for a size audit extends to none of these actions. Carry candidate evidence to Code Tester for rechecks.
