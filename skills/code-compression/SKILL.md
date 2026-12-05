---
name: code-compression
description: Measure package, working-tree, build, repository and project-instruction footprint, identify the largest contributors, and verify authorized lossless reductions against behavior, speed and quality budgets.
metadata:
  version: "0.4.0-experimental.1"
  maturity: "beta"
---

# Code Compression

Name the distribution artifact or instruction surface, exact source revision, build configuration and supported targets. Inspection is the default; carry forward Code Privacy, Code Bounds and Plain English without expanding scope.

1. **Comparable baseline:** Measure shipped artifact, working tree, build outputs, repository storage, and (when relevant) **project instruction footprint** (`starcode.py --project . audit instructions`) separately. State absent or out-of-scope surfaces explicitly using [the measurement and verification guide](references/measurement.md).
2. **Rank real contributors:** Profile largest measured contributors first. Check dynamic loading, licenses/notices (such as `LICENSE`), legitimate contributor attribution, debug-symbol needs, supported targets and recovery constraints before recommending exclusions.
3. **Lossless, platform-native optimizations:** For authorized work, prefer reproducible lossless packaging, clean release manifests, appropriate compression settings, or platform-verified release flags (never assuming macOS-only flags on Linux/Windows). For instruction files (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, rules), audit read-only for duplicates, stale paths and host byte limits—never send project files to external LLM services or drop Code Privacy, Code Bounds, attribution or evidence contracts to shrink text.
4. **Rebuild & verify contracts:** Rebuild the candidate from named inputs, scan the rebuilt archive and embedded metadata with Code Privacy (`starcode.py --project . privacy archive`), and verify install, startup, behavior, speed and quality budgets with Code Tester. On any privacy hit or budget regression, withhold acceptance and restore the baseline.
5. **Measured reporting only:** Report exact before/after bytes, configuration, verification status and remaining costs. Never report estimated token, speed or storage savings as measured—matched baseline measurements belong in controlled evaluations with confounders and losing rows visible.

Obtain explicit authorization before lossy changes, feature removal, clone-type changes, artifact disposal (owned by Code Hygiene) or history rewrites. See [skill changelog](CHANGELOG.md).
