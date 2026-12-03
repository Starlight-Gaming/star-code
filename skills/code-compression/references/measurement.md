# Comparable size and runtime evidence

Use project-relative paths. Record source identity, build mode, target, tool versions, dependency inputs and measurement method. Repeat the baseline with the same membership and method as the candidate. Use bytes for calculations, and label any rounded display units.

| Surface | What to count | Common source of error |
| --- | --- | --- |
| Shipped artifact | Transfer bytes, installed logical bytes, executable sections when relevant | Comparing a compressed archive with an unpacked directory |
| Working tree | Source, assets and configuration, with explicit exclusions | Adding build or repository bytes again when they are nested inside it |
| Build outputs | Current and extra builds, intermediates and their configuration | Comparing a release build with an instrumented one |
| Repository storage | Accessible local objects and metadata, with shared storage identified | Treating a linked worktree pointer as a complete history or claiming remote savings |

Use separate rows for dependency or cache material if it is in scope. For shared storage, sparse files, block clones or hard links, distinguish allocated from logical bytes. Record an unavailable measurement and its reason instead of assuming zero. Use the owner’s prior budget only when its measurement basis is known.

For a lossless archive change, list entries before and after and compare the unpacked bytes and required metadata such as file permissions. Investigate membership changes, including entry points, licenses and runtime-loaded resources. Verify install and execution on the supported target using permitted fixtures. A smaller archive may extract more slowly or require more peak memory.

For a release-flag change, check compilation, startup, runtime-loaded symbols, required diagnostics, representative behavior and agreed speed thresholds on comparable inputs. Collect repeated measurements using the same hardware and conditions when timing matters. For an asset change, evaluate the specified quality metric and include a fresh representative input. Literal byte or pixel parity requires zero differences in raw comparable output.

The result table should show baseline, candidate, absolute change, method and verification status in each measured row. Preserve evidence if a candidate regresses. An authorized rollback restores the prior inputs and rechecks their identity. Record any remaining limitations.
