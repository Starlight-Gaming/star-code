---
name: code-structure
description: Inspect module ownership, dependencies, public interfaces, resource lifetimes and build boundaries. Use for architectural assessment or a proposed cross-module migration.
metadata:
  version: "0.1.0-beta.2"
  maturity: "beta"
---

# Code Structure

Explain where responsibilities live, what depends on them and how the project could change safely. Begin within the current project, approved operations and exact source identity. Use existing scope and approval records. Standalone assessment is read-only. Keep the practical explanation accessible at the owner's preferred depth.

1. Read the relevant Code Tester baseline, design, build inputs and existing project maps when available. Trace a normal entry point into its modules and back to the caller. Include startup, failure and teardown when resource ownership matters. Separate directly inspected edges from inferred or runtime-reported edges.
2. Build a responsibility and ownership matrix with modules, state, creators, readers, writers, release paths, public contracts and allowed dependency directions. Identify platform-specific edges and generated or version-sensitive inputs. For a reproducible build, identify toolchain and input versions, configuration, commands and clean-build evidence.
3. Support each concern with a source location, a real consequence and the affected callers. Identify cycles, repeated policy with incompatible outcomes, missing lifecycle owners, fragile initialization order or platform assumptions only where the evidence supports them. File length and personal style alone do not establish a defect.
4. Propose the smallest coherent migration. Compare viable alternatives and tradeoffs. Name each moved responsibility, old and new dependency direction, compatibility obligations, one edit owner, ordering, recovery boundary and acceptance check. Use the [ownership and migration playbook](references/ownership.md) for multi-module changes.
5. Put internal ownership and dependencies in the existing CODE_MAP.md or equivalent. Public caller obligations belong in API_MAP.md or equivalent. Obtain applicable authority before changing either file or implementing a migration. Refer ordinary behavior defects to Code Tester and approved local extractions to Clean Code. Report open constraints and unverified claims.

When an owner requests a professional comparison, inspect a relevant permitted reference and state the specific design choice it demonstrates. Account for differences in audience, deployment and guarantees. A comparison is evidence for a tradeoff, never permission to import code.
