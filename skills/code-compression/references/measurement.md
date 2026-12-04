# Comparable size and runtime evidence

Use project-relative paths. Record source identity, build mode, target, tool versions, dependency inputs and measurement method. Repeat the baseline with the same membership and method as the candidate. Use bytes for calculations, and label any rounded display units.

| Surface | What to count | Common source of error |
| --- | --- | --- |
| Shipped artifact | Transfer bytes, installed logical bytes, executable sections when relevant | Comparing a compressed archive with an unpacked directory, or confusing compressor-dependent ZIP bytes with logical `MANIFEST.sha256` content identity |
| Working tree | Source, assets and configuration, with explicit exclusions | Adding build or repository bytes again when they are nested inside it |
| Build outputs | Current and extra builds, intermediates and their configuration | Comparing a release build with an instrumented one |
| Repository storage | Accessible local objects and metadata, with shared storage identified | Treating a linked worktree pointer as a complete history or claiming remote savings |
| Project instructions & prompt rules | Always-loaded instruction files (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `.claude/rules/`, plugin startup rules) via `starcode.py --project . audit instructions` | Dropping safety warnings, approval gates or required evidence rules to shave bytes, or uploading private rule files to external LLM services |

Use separate rows for dependency or cache material if it is in scope. For shared storage, sparse files, block clones or hard links, distinguish allocated from logical bytes. Record an unavailable measurement and its reason instead of assuming zero. Use the owner’s prior budget only when its measurement basis is known.

For a lossless archive change, list entries before and after and compare unpacked bytes, required metadata (such as file permissions) and required license notices (`LICENSE`). Investigate membership changes, including entry points and runtime-loaded resources. Verify install and execution on the supported target using permitted fixtures. A smaller archive may extract more slowly or require more peak memory.

For a release-flag change, check compilation, startup, runtime-loaded symbols, required diagnostics, representative behavior and agreed speed thresholds on comparable inputs. Collect repeated measurements using the same hardware and conditions when timing matters. For an asset change, evaluate the specified quality metric and include a fresh representative input. Literal byte or pixel parity requires zero differences in raw comparable output.

For instruction-footprint audits, report exact byte/line counts, duplicate paragraphs across rule files, and broken relative file references read-only. If optional runtime token/latency/cost benchmarks are run in a controlled offline harness, keep attribution buckets separate (measured matched-baseline runs vs. unverified estimates), never project short windows to monthly savings, keep losing or neutral rows visible in aggregates, and do not install per-turn background telemetry or external proxies.

The result table should show baseline, candidate, absolute change, method and verification status in each measured row. Preserve evidence if a candidate regresses. An authorized rollback restores the prior inputs and rechecks their identity. Record any remaining limitations.
