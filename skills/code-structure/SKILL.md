---
name: code-structure
description: Inspect module ownership, dependencies, public interfaces, resource lifetimes and build boundaries. Use for architectural assessment or a proposed cross-module migration.
metadata:
  version: "0.4.0-experimental.1"
  maturity: "beta"
---

# Code Structure

Explain where responsibilities live, what depends on them and how the software can evolve safely. Work within the current Code Privacy and Code Bounds scope and exact source identity; standalone assessment is read-only. Present practical impact in Plain English at the owner's preferred depth.

1. **Trace real boundaries:** Read the Code Tester baseline, design, build rules and maps (`API_MAP.md` / `CODE_MAP.md`) when available. Trace normal entry points across modules, including startup, failure, teardown and data/privacy outbound boundaries. Separate directly inspected edges from inferred or runtime-reported edges.
2. **Ownership & dependency matrix:** Map modules, mutable state, creators, readers, writers, cleanup paths, public-versus-internal contracts, justified dependencies, platform-specific edges and generated/version-sensitive build inputs. Before flagging any module or export as unused, search the whole tree including dynamic loaders, string names and config files.
3. **Evidence-backed concerns:** Tie every structural finding to exact source paths, affected callers and concrete impact (cycles, split state ownership, incompatible duplicate validation, fragile init order, unclear contributor entry paths, clean-build gaps). Arbitrary file length or style preference alone is not a structural defect.
4. **Reversible migrations:** Propose the smallest coherent target architecture with tradeoffs. For cross-module changes or schema/API/config/dependency transitions, follow the [ownership and migration playbook](references/ownership.md) (`Expand → Migrate → Verify → Contract`), keeping intermediate states buildable and moving one ownership boundary per verified slice. Never perform destructive contraction without separate authorization.
5. **Default navigable maps & handoffs:** Code Bounds keeps `API_MAP.md` (public contracts/entry points) and `CODE_MAP.md` (internal orientation, stable links, project-relative paths, ownership and data/privacy boundaries) enabled by default unless the owner opts out. Keep maps proportional and navigable so a new contributor can orient quickly; during read-only assessment, report missing or stale maps without writing them, and update incrementally during authorized structural changes via the single assigned map writer. Route behavior bugs to Code Tester and approved local extractions to Clean Code.

When comparing against an external reference project, cite the inspected choice and account for differences in scope, language and deployment; comparison informs tradeoffs, never permission to copy code.
