# Documentation Hub

Welcome to the canonical documentation for the **Word Similarity Game** (`verbotinbox.com`). This repository keeps all architecture, business process, operational, decision, and specification documentation as plain Markdown files with Mermaid diagrams under `docs/`.

## Navigation Index

### Architecture & System Design (`docs/architecture/`)

- [C4 & Deployment Architecture](architecture/c4.md) — System Context (L1), Container (L2), Component (L3) for the **Game API** and **Embedding Service**, and Docker Compose deployment topology.
- [Business Process Diagrams (BPMN)](architecture/business-process.md) — End-to-end swimlane workflows for Solo Gameplay, **PvP Challenge** & Score Sharing, Offline **Dictionary** & **Pre-Calculated Embeddings** maintenance, embedding model evaluation, **Live Duels**, and **Release**, **Deployment** and rollback.
- [Call Diagrams (Sequence Flows)](architecture/call-diagrams.md) — Concrete runtime call sequences for startup, **Game Session** start, store-first round evaluation, session controls, **Telegram Bot** flows, Prometheus/health probes, embedding model evaluation, and **Live Duels**.
- [API, Data & Metrics Reference](architecture/api-and-data.md) — Authoritative HTTP and WebSocket routes, request/response models, **Live Duel** messages, gameplay constants, **Dictionary** and **Pre-Calculated Embeddings** schemas, evaluation KPIs and reports, and Prometheus metrics.

### Operations (`docs/operations/`)

- [Development & Deployment Runbook](operations/development-and-deployment.md) — Local `uv` development, Docker Compose, **Releases** and **Deployments**, offline embedding precomputation, embedding model evaluation, static asset cache stamping, environment variables, Prometheus inspection, and disk usage.

### Testing and Theme (`docs/`)

- [Testing Guide](testing.md) — Test levels, commands, browser profiles and the device checklist.
- [Theme Guide](theme.md) — Colors, fonts, light and dark, the **Theme Workbench**, contrast rules and graphics.

### Architectural Decisions (`docs/adr/`)

- [ADR Index & Lifecycle](adr/README.md) — Immutable log of accepted architectural decisions (`0001`–`0011`) and supersession rules.
- [ADR Template](adr/template.md) — Lightweight MADR template for new architectural decisions.

### Future Development Specifications (`docs/specs/`)

- [Specifications Guide & Index](specs/README.md) — Spec lifecycle, backlog boundary with GitHub Issues, index of past and active specs, and links to reusable templates.
- [Outcome Spec Template](specs/templates/outcome-spec.md) — Reusable 5-section Outcome Spec template.
- [Design Plan Template](specs/templates/design-plan.md) — Reusable 3-section Design Plan template.

### Repository Root Documents

- [Project README](../README.md) — Public game overview, live Web/Telegram links, and top-level documentation entry point.
- [Project Glossary](../GLOSSARY.md) — Canonical domain vocabulary.
- [Project Conventions](../AGENTS.md) — Agent workflow, component map, and CI deterministic check commands.
- [Coding Standards](../CODING_STANDARDS.md) — Python, frontend, logging, testing, and documentation engineering rules.

## SSOT Ownership Matrix

Every knowledge domain in this repository has exactly one authoritative owner. Other documents MUST link to the owner rather than copying facts verbatim.

| Knowledge Domain | Authoritative Owner (SSOT) | Notes |
| --- | --- | --- |
| Public game overview & live play links | [`README.md`](../README.md) | Links here for technical docs |
| Domain terminology & definitions | [`GLOSSARY.md`](../GLOSSARY.md) | Use canonical terms everywhere; never redefine |
| Agent conventions & CI check commands | [`AGENTS.md`](../AGENTS.md) | Always-binding Project Constitution |
| Engineering, logging, testing & doc rules | [`CODING_STANDARDS.md`](../CODING_STANDARDS.md) | Always-binding Project Constitution |
| Gemini CLI auto-discovery entry | [`.gemini/GEMINI.md`](../.gemini/GEMINI.md) | Slim pointer only; holds zero standalone rules |
| Documentation navigation & SSOT policy | [`docs/README.md`](README.md) | This file |
| System, container, component & deployment diagrams | [`docs/architecture/c4.md`](architecture/c4.md) | Mermaid C4 and topology diagrams |
| End-to-end business workflows (BPMN) | [`docs/architecture/business-process.md`](architecture/business-process.md) | Mermaid swimlane flowcharts |
| Runtime HTTP & internal call sequences | [`docs/architecture/call-diagrams.md`](architecture/call-diagrams.md) | Mermaid sequence diagrams |
| HTTP endpoints, constants, data schemas & metrics | [`docs/architecture/api-and-data.md`](architecture/api-and-data.md) | Verified against FastAPI routes in CI |
| Local dev, Docker, precompute, cache stamping & ops | [`docs/operations/development-and-deployment.md`](operations/development-and-deployment.md) | References config/env files instead of copying |
| Release history & versions | GitHub Releases | Git tags `v*`; [`scripts/release.sh`](../scripts/release.sh) chooses the version |
| Deployment history | `deployments.log` on the server | Written by `make deploy`; format in the ops runbook |
| Test levels, test commands & device checklist | [`docs/testing.md`](testing.md) | Binding rules live in `CODING_STANDARDS.md` |
| **Theme** tokens, contrast rules & graphics | [`docs/theme.md`](theme.md) | Values live in `theme.css`, `presets.json` and `contrast_pairs.json` |
| Dictionary paths & embedding model parameters | [`configs/config.yaml`](../configs/config.yaml) | Loaded by `src/data/loader.py` |
| **Embedding Benchmark** data | [`benchmarks/embedding_quality/`](../benchmarks/embedding_quality) | First-party labels, reviewed in pull requests |
| Evaluation KPI & verdict definitions | [`docs/architecture/api-and-data.md`](architecture/api-and-data.md#evaluation-kpis) | Computed by `src/evaluation/` |
| **Live Duel** timing & capacity limits | [`src/game/duel.py`](../src/game/duel.py) | `DuelConfig`; explained in the API reference |
| **Perk** prices, durations, recovery & **Gold Word** frequency | [`src/game/perks.py`](../src/game/perks.py) | `PerkConfig`; explained in the API reference |
| **Similarity Score** thresholds | [`src/game/rules.py`](../src/game/rules.py) | Shared by the game and the evaluation |
| Environment variable template & defaults | [`.env.example`](../.env.example) | Operational meanings live in the ops runbook |
| Architectural decisions & trade-off history | [`docs/adr/README.md`](adr/README.md) | Individual ADRs are immutable once `Accepted` |
| Work-item specs & design plans | [`docs/specs/README.md`](specs/README.md) | Per-work-item history; living truth moves to `docs/architecture/` |
| Future feature backlog & prioritization | GitHub Issues | Specs are authored under `docs/specs/` when work begins |

## Authoring & Maintenance Guidelines

### Mermaid-First Diagrams

- Keep all diagrams as fenced `mermaid` code blocks directly inside Markdown files so they render natively on GitHub and stay diff-friendly in Git.
- Do not commit exported PNG/SVG renders of diagrams or introduce external doc builders (`MkDocs`, `Sphinx`, `mermaid-cli`).
- Quote Mermaid node labels that contain parentheses, brackets, or colons (for example, `id["Label (Detail)"]`) and avoid raw HTML tags inside labels.

### When Code Changes, Update These Docs

1. **Added, renamed, or changed HTTP routes, schemas, constants, or Prometheus metrics**: update [API, Data & Metrics Reference](architecture/api-and-data.md) and any affected flows in [Call Diagrams](architecture/call-diagrams.md).
2. **Changed service boundaries, containers, Compose wiring, or major components**: update [C4 & Deployment Architecture](architecture/c4.md) and [Development & Deployment Runbook](operations/development-and-deployment.md).
3. **Changed gameplay rules, PvP sharing flow, or offline embedding pipeline**: update [Business Process Diagrams](architecture/business-process.md) and [Call Diagrams](architecture/call-diagrams.md).
4. **Made a durable architectural trade-off**: add a new sequential ADR in `docs/adr/` using [ADR Template](adr/template.md) and register it in [ADR Index](adr/README.md).
5. **Changed colors, fonts, icons, or the Theme Workbench**: follow and update the [Theme Guide](theme.md).
6. **Introduced a new domain term**: add it once in [`GLOSSARY.md`](../GLOSSARY.md) and use it consistently.
7. **Before opening a PR**: run `uv run --no-sync pymarkdown scan .` and `uv run --no-sync python -m pytest -v tests/docs/test_docs_integrity.py` (included in the standard CI test suite).
