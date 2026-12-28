# Future Development Specifications

This directory holds per-work-item specifications (`outcome-spec.md` and `design-plan.md`) that guide planned changes before implementation begins.

## Backlog and Living-Docs Boundary

- **Feature Backlog (SSOT)**: GitHub Issues are the Single Source of Truth for prioritizing, triaging, and discussing upcoming features and bugs.
- **Work-Item Specifications (`docs/specs/<work-item>-<slug>/`)**: Authored when a work item moves into specification and design. Each work item receives its own directory containing `outcome-spec.md` and `design-plan.md`.
- **Living Current-State Documentation**: Once a work item is implemented, living truth moves into [`docs/architecture/`](../architecture/c4.md), [`docs/operations/`](../operations/development-and-deployment.md), [`docs/adr/`](../adr/README.md), and [`GLOSSARY.md`](../../GLOSSARY.md). Completed specs under `docs/specs/` become read-only historical archives and MUST NOT be treated as authoritative over living docs or code.

## Specification Lifecycle

1. **Draft**: Author `outcome-spec.md` and `design-plan.md` under `docs/specs/<work-item>-<slug>/` starting from the reusable templates below.
2. **Spec Sign-Off**: Review invariants, trade-offs, open questions, and any proposed Project Constitution updates (`AGENTS.md`, `CODING_STANDARDS.md`, `GLOSSARY.md`) before execution begins.
3. **Execute**: Implement code, tests, living architecture docs, and ADRs against the signed-off spec without weakening declared invariants.
4. **Historical Archive**: Keep the completed spec directory intact for auditability; future changes to the same area create a new spec directory rather than editing historical archives.

## Reusable Templates

- [Outcome Spec Template](templates/outcome-spec.md) — 5-section specification template with YAML frontmatter.
- [Design Plan Template](templates/design-plan.md) — 3-section design plan template with Mermaid topology map and trade-off log.

## Specification Index

| Work Item | Title | Status | Artifacts |
| --- | --- | --- | --- |
| `gh-47` | Offline Pre-Calculated Dictionary Embeddings | Historical Archive | [Outcome Spec](gh-47-make-embeddings-pre-calculated-o/outcome-spec.md), [Design Plan](gh-47-make-embeddings-pre-calculated-o/design-plan.md) |
| `gh-48` | Real-Time 1vs1 Live Duel | Active | [Outcome Spec](gh-48-real-time-1vs1-multiplayer/outcome-spec.md), [Design Plan](gh-48-real-time-1vs1-multiplayer/design-plan.md) |
| `gh-50` | Maintainable Repository Documentation & SSOT Structure | Active | [Outcome Spec](gh-50-add-docs-to-the-repo/outcome-spec.md), [Design Plan](gh-50-add-docs-to-the-repo/design-plan.md) |
| `gh-51` | Test Suite Design | Active | [Outcome Spec](gh-51-design-test-suite-for-the-projec/outcome-spec.md), [Design Plan](gh-51-design-test-suite-for-the-projec/design-plan.md) |
| `gh-52` | Mutation Testing for the Core Game Rules | Active | [Outcome Spec](gh-52-add-mutation-testing/outcome-spec.md), [Design Plan](gh-52-add-mutation-testing/design-plan.md) |
| `gh-56` | Embedding Model Quality Evaluation | Active | [Outcome Spec](gh-56-automated-quality-checks-for-emb/outcome-spec.md), [Design Plan](gh-56-automated-quality-checks-for-emb/design-plan.md) |
| `gh-57` | Perks for Live Duels | Active | [Outcome Spec](gh-57-add-perks-for-pvp/outcome-spec.md), [Design Plan](gh-57-add-perks-for-pvp/design-plan.md) |
| `gh-60` | Bounded Disk Usage on the Server | Active | [Outcome Spec](gh-60-optimize-hard-drive-space-consum/outcome-spec.md), [Design Plan](gh-60-optimize-hard-drive-space-consum/design-plan.md) |
| `gh-63` | Beige Theme and Theme Workbench | Active | [Outcome Spec](gh-63-beige-color-theme-for-the-ui/outcome-spec.md), [Design Plan](gh-63-beige-color-theme-for-the-ui/design-plan.md) |
| `gh-65` | Releases and Deployment History | Active | [Outcome Spec](gh-65-add-release-and-deployment-strat/outcome-spec.md), [Design Plan](gh-65-add-release-and-deployment-strat/design-plan.md) |
