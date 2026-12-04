---
name: code-structure
description: Inspect module ownership, dependencies, public interfaces, resource lifetimes and build boundaries. Use for architectural assessment or a proposed cross-module migration.
metadata:
  version: "0.1.0-beta.3"
  maturity: "beta"
---

# Code Structure

Explain where responsibilities live, what depends on them and how the software can evolve safely. Work within the current Code Bounds scope and exact source identity; standalone assessment is read-only. Present practical impact in Plain English at the owner's preferred depth.

1. **Trace real boundaries:** Read the Code Tester baseline, design, build rules and maps (`API_MAP.md` / `CODE_MAP.md`) when available. Trace normal entry points across modules, including startup, failure and teardown. Separate directly inspected edges from inferred or runtime-reported edges.
2. **Ownership & dependency matrix:** Map modules, mutable state, creators, readers, writers, cleanup paths, public contracts, platform-specific edges and generated/version-sensitive build inputs. Before flagging any module or export as unused, search the whole tree including dynamic loaders, string names and config files.
3. **Evidence-backed concerns:** Tie every structural finding to exact source paths, affected callers and concrete impact (cycles, split state ownership, incompatible duplicate validation, fragile init order, clean-build gaps). File length or style preference alone is not a structural defect.
4. **Reversible migrations:** Propose the smallest coherent target architecture with tradeoffs. For cross-module changes or schema/API/config/dependency transitions, follow the [ownership and migration playbook](references/ownership.md) (`Expand → Migrate → Verify → Contract`), keeping intermediate states buildable and moving one ownership boundary per verified slice. Never perform destructive contraction without separate authorization.
5. **Shared maps & handoffs:** Record internal ownership in `CODE_MAP.md` and public obligations in `API_MAP.md` only when authorized. Route behavior bugs to Code Tester and approved local extractions to Clean Code; report unverified claims and open constraints clearly.

When comparing against an external reference project, cite the inspected choice and account for differences in scope, language and deployment; comparison informs tradeoffs, never permission to copy code.
