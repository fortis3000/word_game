---
work_item: gh-50
issue_url: https://github.com/fortis3000/word_game/issues/50
artifact: design_plan
created_at: "2026-12-27T12:10:41Z"
---

# Design Plan: Maintainable Repository Documentation & SSOT Structure (`gh-50`)

## Deliverable & Structural Map

### Documentation Topology & SSOT Map

```mermaid
flowchart TB
    subgraph Root["Repository Root (Always-Binding Constitution & Entry Point)"]
        README["README.md: Public overview & doc links"]
        AGENTS["AGENTS.md: Agent rules & CI checks"]
        STANDARDS["CODING_STANDARDS.md: Engineering & doc rules"]
        GLOSSARY["GLOSSARY.md: Canonical domain terms"]
        GEMINI[".gemini/GEMINI.md: Slim pointer only"]
        CONFIG["configs/config.yaml & .env.example: Config & env template"]
    end

    subgraph Docs["docs/ (Living Architecture, Ops, ADRs & Spec Framework)"]
        HUB["docs/README.md: Doc Hub & SSOT Matrix"]
        subgraph Arch["docs/architecture/"]
            C4["c4.md: C4 L1/L2/L3 & Deployment"]
            BPMN["business-process.md: BPMN Swimlane Flows"]
            CALL["call-diagrams.md: Mermaid Sequence Flows"]
            API["api-and-data.md: Endpoints, Schemas & Metrics"]
        end
        subgraph Ops["docs/operations/"]
            DEVOPS["development-and-deployment.md: Local Dev, Docker, Precompute & Monitoring"]
        end
        subgraph ADR["docs/adr/"]
            ADR_IDX["README.md & template.md"]
            ADR_FILES["0001..0005 Accepted ADRs"]
        end
        subgraph Specs["docs/specs/"]
            SPEC_IDX["README.md & templates/"]
            ARCHIVE["gh-47 Archive (Read-Only Historical)"]
        end
    end

    subgraph Verify["Automated Maintainability (CI)"]
        TEST["tests/docs/test_docs_integrity.py: Links, Mermaid, ADRs, AST Route Sync"]
        LINT["pymarkdown scan ."]
    end

    README --> HUB
    GEMINI --> AGENTS
    GEMINI --> STANDARDS
    GEMINI --> GLOSSARY
    GEMINI --> HUB
    AGENTS -.-> HUB
    HUB --> C4
    HUB --> BPMN
    HUB --> CALL
    HUB --> API
    HUB --> DEVOPS
    HUB --> ADR_IDX
    HUB --> SPEC_IDX
    DEVOPS -.-> CONFIG
    API -.-> GLOSSARY
    TEST -.-> Docs
    TEST -.-> Root
```

### Required Architecture Documentation Deliverables

Per the `coding` profile overlay and Work Item `gh-50`, this work introduces the repository's canonical living architecture documentation set from scratch:

- **`docs/architecture/c4.md`**: C4 Level 1 (`C4Context`), Level 2 (`C4Container`), Level 3 (`C4Component` for both **Game API & Web UI** and **Embedding Service & Embedding Store**), plus Docker Compose deployment topology.
- **`docs/architecture/business-process.md`**: BPMN 2.0-mapped Mermaid `flowchart` swimlane diagrams for (1) Solo Gameplay Lifecycle, (2) **PvP Challenge** & Score Sharing, and (3) Offline **Dictionary** & **Pre-Calculated Embeddings** Maintenance.
- **`docs/architecture/call-diagrams.md`**: Companion Mermaid `sequenceDiagram` call flows covering Service Startup & Asset Cache Stamping, Start **Game Session**, Play Round & Store-First Similarity Resolution, Session Controls (`shuffle`/`pause`/`resume`/`stop`), **Telegram Bot** Inline/Deep-Link Flows, and Prometheus Scrape / Health Probes.
- **`docs/architecture/api-and-data.md`**: Canonical HTTP endpoint tables, gameplay constants, data/artifact schemas, and Prometheus metric catalog.

### File-by-File Deliverable Map

| Path | Action | SSOT Responsibility & Contents |
| --- | --- | --- |
| `docs/README.md` | Create | Central documentation navigation hub, **SSOT Ownership Matrix** across root files and `docs/`, Mermaid authoring guidelines, and update checklist when code changes. |
| `docs/architecture/c4.md` | Create | Mermaid `C4Context`, `C4Container`, two `C4Component` diagrams, and Docker Compose deployment topology matching `src/`, `scripts/`, `configs/`, and `docker/`. |
| `docs/architecture/business-process.md` | Create | BPMN-to-Mermaid legend plus three swimlane `flowchart` diagrams: Solo Gameplay, **PvP Challenge** & Score Sharing, and Offline **Pre-Calculated Embeddings** Maintenance. |
| `docs/architecture/call-diagrams.md` | Create | Six Mermaid `sequenceDiagram` flows covering startup, game start, play round (store hit vs miss), session controls, **Telegram Bot** flows, and Prometheus/health probes. |
| `docs/architecture/api-and-data.md` | Create | Canonical reference for **Game API** & **Embedding Service** routes/models/errors, gameplay constants, **Dictionary** CSV & **Pre-Calculated Embeddings** schemas, Prometheus metrics, and factual runtime caveats. |
| `docs/operations/development-and-deployment.md` | Create | Canonical runbook for local `uv` workflows, Docker Compose startup, offline `scripts/precompute_embeddings.py` / `make precompute-embeddings`, `scripts/stamp_cache.py` & cache headers, env var usage (linking `.env.example` / `configs/config.yaml`), and Prometheus access. |
| `docs/adr/README.md` | Create | ADR index table, lifecycle statuses (`Proposed`, `Accepted`, `Deprecated`, `Superseded`), and immutability/supersession workflow. |
| `docs/adr/template.md` | Create | Reusable lightweight MADR template for future architectural decisions. |
| `docs/adr/0001-decoupled-embedding-microservice.md` | Create | `Accepted` ADR: dedicated FastAPI **Embedding Service** hosting CPU `google/embeddinggemma-300M` via `asyncio.to_thread` vs embedding PyTorch inside **Game API**. |
| `docs/adr/0002-deterministic-seeded-deck-pvp.md` | Create | `Accepted` ADR: stateless **PvP Challenge** synchronization via deterministic `random.Random(seed)` **Deck** + deep-link URL parameters vs stateful multiplayer rooms/WebSockets. |
| `docs/adr/0003-vanilla-js-web-app-and-cache-stamping.md` | Create | `Accepted` ADR: buildless vanilla HTML/CSS/JS frontend supporting Web & Telegram Mini App + MD5 `?h=<hash>` stamping (`scripts/stamp_cache.py`) vs Node/SPA bundler toolchain. |
| `docs/adr/0004-offline-precalculated-dictionary-embeddings.md` | Create | `Accepted` ADR: offline **Pre-Calculated Embeddings** (`<lang>.meta.json` + `<lang>.f32`) owned by **Embedding Service** with SHA-256 staleness checks and fallback flag (referencing `gh-47`). |
| `docs/adr/0005-in-memory-game-sessions-and-bounded-metrics.md` | Create | `Accepted` ADR: process-local `GameManager.games` dictionary and bounded-cardinality HTTP-Basic-protected Prometheus `/metrics` (404 path collapse, coarse `client_type`). |
| `docs/specs/README.md` | Create | Guide to future development specs (`docs/specs/<work-item>-<slug>/`), spec lifecycle vs living docs, GitHub Issues backlog boundary, and index of `gh-47` and `gh-50`. |
| `docs/specs/templates/outcome-spec.md` | Create | Reusable 5-section Outcome Spec template with valid YAML frontmatter. |
| `docs/specs/templates/design-plan.md` | Create | Reusable 3-section Design Plan template with valid YAML frontmatter. |
| `README.md` | Modify | Add concise `## Documentation` link hub; trim `## Pre-Calculated Embeddings` to a 1–2 line summary linking to `docs/operations/development-and-deployment.md`. |
| `.gemini/GEMINI.md` | Modify | Replace stale/duplicated rules with a ~15-line pointer to `AGENTS.md`, `CODING_STANDARDS.md`, `GLOSSARY.md`, and `docs/README.md` (or delete per Open Question 2). |
| `tests/docs/test_docs_integrity.py` | Create | Pure-stdlib `pytest` suite checking doc presence, relative links/anchors, Mermaid fence balance & diagram types, ADR numbering/index, orphan docs, SSOT guards, and AST FastAPI route coverage. |
| `AGENTS.md` & `CODING_STANDARDS.md` | Proposed (apply in `execute` after Sign-Off) | Add concise `docs/` pointers in `AGENTS.md` and `## Documentation & SSOT` rules in `CODING_STANDARDS.md`. |

## Key Trade-Offs & Decisions

1. **Native Mermaid C4 Diagrams (`C4Context`/`C4Container`/`C4Component`) vs Generic `flowchart`**:
   - *Choice*: Use Mermaid's native C4 diagram syntax (`C4Context`, `C4Container`, `C4Component`, and `C4Deployment` or `flowchart` for container/volume deployment) in `docs/architecture/c4.md`.
   - *Rationale*: Renders natively on GitHub Markdown, directly fulfills the C4 modeling requirement with semantic `Person`/`System`/`Container`/`Component`/`Rel` primitives, and stays compact and diff-friendly in Git.
   - *Trade-off*: Mermaid's C4 layout engine offers less granular visual layout tuning than `flowchart`; keeping each diagram focused (splitting Level 3 into two component diagrams — **Game API** and **Embedding Service**) prevents crowding.
2. **BPMN Representation in Mermaid (`flowchart` with Swimlane `subgraph` Pools & Shape Legend)**:
   - *Choice*: Represent BPMN 2.0 processes using Mermaid `flowchart` diagrams structured with `subgraph` pools/lanes, standardized BPMN node shapes (circles for start/end events, rounded boxes for tasks, diamonds for XOR gateways, dashed arrows for cross-pool messages), and an explicit notation legend at the top of `docs/architecture/business-process.md`.
   - *Rationale*: Mermaid has no native `bpmn` diagram keyword, and the work item specifies Markdown files with Mermaid as the primary tool. Standardized swimlane flowcharts render natively on GitHub without requiring external BPMN XML viewers or PNG exports that drift out of sync.
   - *Trade-off*: Not machine-importable into Camunda/BPMN 2.0 XML tools, which is acceptable since the goal is human- and agent-readable repository documentation.
3. **SSOT Boundary Between Root Project Constitution Files and `docs/`**:
   - *Choice*: Preserve `AGENTS.md`, `CODING_STANDARDS.md`, and `GLOSSARY.md` at repository root as concise, always-binding Project Constitution files; keep `README.md` as the user-facing entry point; replace `.gemini/GEMINI.md` with a slim pointer; place detailed diagrams, API/data schemas, operational runbooks, ADRs, and spec guides exclusively under `docs/`.
   - *Rationale*: Coding agents and Software Factory load root constitution files into every prompt, so bloating them with Mermaid diagrams or runbooks hurts signal-to-noise, whereas moving them would break Factory discovery. Linking from root files to `docs/` achieves strict SSOT with clear audience separation.
4. **Pure-Python CI Doc Integrity Tests (`tests/docs/test_docs_integrity.py`) vs External Doc/Mermaid Toolchains**:
   - *Choice*: Enforce link validity, anchor resolution, Mermaid fence balance, ADR indexing, orphan-doc detection, and FastAPI route sync via a fast pure-stdlib `pytest` module rather than introducing `mermaid-cli` (Node/Chromium), `lychee`, or MkDocs.
   - *Rationale*: Respects `CODING_STANDARDS.md` (no Node build pipelines), keeps `.github/workflows/ci.yml` untouched (Declared Tamper Watchlist), executes automatically under the existing CI `pytest` job in milliseconds, and directly catches the highest-probability documentation decay modes (broken links and undocumented API routes).
   - *Trade-off*: Pure-Python checks verify Mermaid fence integrity and diagram-type declarations rather than full JavaScript Mermaid AST parsing; careful manual review during `execute` (avoiding raw HTML tags inside labels and quoting special-character labels) mitigates syntax typos.
5. **Spec Framework & Templates vs Invented Future Feature Specs (`docs/specs/`)**:
   - *Choice*: Default to delivering `docs/specs/README.md` + reusable templates (`outcome-spec.md`, `design-plan.md`) and treating GitHub Issues as the backlog SSOT, while keeping `docs/specs/gh-*/` historical archives isolated from living-doc link checks.
   - *Rationale*: Prevents speculative unapproved specs from contradicting real future issues and protects historical archives from breaking CI when files they originally referenced evolve over time. (Open Question 1 lets the human opt into seeding concrete roadmap/draft specs at Sign-Off if desired.)

## Dependencies & Risk Notes

- **PyMarkdown Compliance (`pyproject.toml`)**: CI enforces `uv run pymarkdown scan .` across every `.md` file in the repository (`front-matter` extension is enabled, `MD013` line-length is disabled). Every new Markdown file — including `docs/specs/templates/*.md` and files containing Mermaid fences — MUST obey strict PyMarkdown rules (single `#` H1, incrementing heading levels, blank lines around headings/lists/tables/code fences, language specifier on every code block, no trailing punctuation in headings, no duplicate headings in the same file, no bare URLs, no raw HTML tags, single trailing newline).
- **Mermaid GitHub Rendering Hygiene**: Inside Mermaid blocks, avoid raw HTML tags (such as `<br/>` — note that PyMarkdown does not scan inside fenced code blocks, and GitHub Mermaid supports standard line breaks or concise single-line labels cleanly; prefer concise labels and quoted node strings `id["Label (Detail)"]` when labels contain parentheses, brackets, or colons so GitHub's Mermaid parser never trips).
- **Zero Impact on CI Watchlist & Coverage Floor**: `.github/workflows/ci.yml` is on the Declared Tamper Watchlist and MUST NOT be edited. `tests/docs/test_docs_integrity.py` runs under the existing `coverage run -m pytest -v tests --ignore=tests/embedding_service` command; keep all helper functions cleanly exercised by the tests so `coverage report --fail-under=80` remains well above 80%.
- **Accurate Current-State Representation**: Document real repository nuances truthfully rather than idealizing them (e.g., `WordManager.process_guess` default `threshold=0.5` overridden by `WordGame` `similarity_threshold=0.6`; `docker/game.Dockerfile` `EXPOSE 8001` vs `docker/docker-compose.yaml` `--port 8080`; `telegram-bot` `depends_on: embedding-service (service_healthy)` in Compose despite only serving WebApp links; retained `MessageManager` / `locales/messages.json` localization utility).
- **Historical Archive Boundary**: `docs/specs/gh-47-make-embeddings-pre-calculated-o/` is non-authoritative historical history and MUST NOT be modified; `tests/docs/test_docs_integrity.py` should verify its presence without enforcing living-doc cross-reference rules on archived specs under `docs/specs/gh-*/`.
