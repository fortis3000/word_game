---
work_item: gh-56
issue_url: https://github.com/fortis3000/word_game/issues/56
artifact: design_plan
created_at: "2026-12-27T17:20:02Z"
---

# Design Plan: Embedding Model Quality Evaluation (`gh-56`)

Requirements and KPI definitions live in the [Outcome Spec](outcome-spec.md). This plan covers structure and the reasons behind the main choices.

## Deliverable & Structural Map

### Execution Flow

```mermaid
flowchart LR
    Cfg["configs/config.yaml"] --> CLI["scripts/evaluate_embeddings.py"]
    Bench["benchmarks/embedding_quality/*.csv"] --> Dataset["dataset.py: validate rows, build boards"]
    CLI --> Dataset
    Dataset --> Encode["Encode unique texts, one model at a time"]
    Weights["Local model weights"] --> Encode
    Encode --> KPIs["kpis.py: per-language and macro KPIs"]
    Rules["src/game/rules.py: T and R"] --> KPIs
    KPIs --> Compare["compare.py: paired bootstrap, verdicts, floors"]
    Compare --> Report["report.py: JSON and Markdown"]
    Report --> Operator["Operator chooses a model"]
```

### File-by-File Deliverable Map

| Path | Action | Responsibility |
| --- | --- | --- |
| `benchmarks/embedding_quality/{en,de,ru}.csv` | Create | Labeled benchmark pairs |
| `src/game/rules.py` | Create | `SIMILARITY_THRESHOLD = 0.6` and `TOO_SIMILAR_THRESHOLD = 0.98`; no imports |
| `src/game/main.py` | Modify | Use the two constants. The separate `process_guess` default of `0.5` stays as is |
| `src/evaluation/dataset.py` | Create | Row model, CSV loading and validation, seeded board construction |
| `src/evaluation/kpis.py` | Create | Pure KPI functions over scores |
| `src/evaluation/compare.py` | Create | Paired bootstrap, verdicts and floor checks |
| `src/evaluation/report.py` | Create | Pydantic report schema, JSON and Markdown rendering |
| `scripts/evaluate_embeddings.py` | Create | CLI and `run_evaluation(config, encoder_factory, ...)`, the injectable seam used by tests |
| `configs/config.yaml` | Modify | Add `embedding_evaluation` |
| `Makefile` | Modify | Add `evaluate-embeddings`, using `uv run --extra embedding` like `precompute-embeddings` |
| `tests/evaluation/` | Create | Tests from the Outcome Spec; file names must be unique across `tests/` because its subfolders are not packages |

### Configuration Shape

```yaml
embedding_evaluation:
  datasets:
    en: "benchmarks/embedding_quality/en.csv"
    de: "benchmarks/embedding_quality/de.csv"
    ru: "benchmarks/embedding_quality/ru.csv"
  output_dir: "reports/embedding_evaluation"
  seed: 56
  bootstrap_samples: 1000
  latency_samples: 50
  kpi_floors: {}
  candidates: []
  # - model_name: "org/model"
  #   model_path: "models/model-dir"
  #   dimension: 768
```

CLI flags are `--config`, `--baseline-path` (default: `MODEL_PATH`, then `embeddings.model_name`), `--candidate` (repeatable filter by `model_name`), `--output-dir` and `--fail-on-regression`.

### Documentation Updates

| Path | Update |
| --- | --- |
| `docs/architecture/c4.md` | Add the evaluation CLI, benchmark files and reports to the Container diagram, and the evaluation modules to the data pipeline Component diagram |
| `docs/architecture/business-process.md` | Add "Process 4: Embedding Model Evaluation and Selection", from candidate to report to human decision to rollout |
| `docs/architecture/call-diagrams.md` | Add a sequence diagram of one evaluation run |
| `docs/architecture/api-and-data.md` | Document the benchmark CSV, config section, report schema and KPI definitions; point the two thresholds at `src/game/rules.py` |
| `docs/operations/development-and-deployment.md` | Add how to run an evaluation, read a report, and switch models (config, weights, precompute, threshold review) |
| `docs/adr/0006-offline-embedding-model-evaluation.md` | Record the decision; index it in `docs/adr/README.md` |
| `docs/README.md` | Add SSOT rows for the benchmark data and KPI definitions; update the ADR range |
| `docs/specs/README.md` | Add the `gh-56` index row |
| `GLOSSARY.md`, `AGENTS.md`, `CODING_STANDARDS.md` | Apply the Constitution updates approved at Spec Sign-Off |

## Key Trade-Offs & Decisions

1. **Game-specific benchmark instead of a public one**:
   - *Choice*: Write a small benchmark from real **Dictionary** words.
   - *Rationale*: Public word-similarity sets rarely match this game's inputs, such as German targets with articles against lowercase guesses. They also bring licensing and download concerns.
   - *Trade-off*: Labels reflect a few people's judgment, and results cannot be compared with published scores.
2. **Rank by ordering quality, not accuracy at `0.6`**:
   - *Choice*: The Ordering Score is primary. Rates at the current threshold are reported beside it.
   - *Rationale*: Each model spreads its scores differently, so a better model can look worse at a threshold tuned for another. Ordering is independent of the threshold, and the Suggested Threshold shows what a switch would need.
   - *Trade-off*: An `improvement` verdict does not mean the model works at `0.6`. The report shows both, and the runbook requires a threshold review before a switch.
3. **Confidence intervals instead of a fixed margin**:
   - *Choice*: Base verdicts on a paired bootstrap.
   - *Rationale*: With about 215 rows per language, small differences can be noise. Comparing both models on the same rows removes much of it.
   - *Trade-off*: Close candidates often end as `no_clear_difference`. Checking two KPIs in three languages also raises the chance of a false `regression`, which is the safer error here.
4. **Encode directly instead of calling the Embedding Service**:
   - *Choice*: Reuse the encoder builder from `scripts/precompute_embeddings.py`.
   - *Rationale*: It has the same model settings as the service and can evaluate several models without running containers.
   - *Trade-off*: HTTP overhead is not measured, and the settings remain duplicated between that builder and `EmbeddingService.load_model`, as they are today.
5. **Separate `src/game/rules.py`**:
   - *Choice*: Put the shared thresholds in a module with no imports.
   - *Rationale*: Importing `src/game/main.py` pulls in `httpx`, which the `embedding` extra does not declare. Copying the numbers would let the evaluator drift from the game.
   - *Trade-off*: One small edit to gameplay code, covered by existing tests.
6. **Standard library math**:
   - *Choice*: Implement ROC-AUC, percentiles and the bootstrap without NumPy or scikit-learn.
   - *Rationale*: This follows ADR-0004, keeps tests independent of the ML extra, and is fast enough for a few hundred rows.
   - *Trade-off*: More code to verify, hence the hand-computed fixtures.
7. **Reports can be committed**:
   - *Choice*: Write to the tracked `reports/` tree and let the operator decide which reports to commit.
   - *Rationale*: A committed report preserves the evidence behind a model choice.
   - *Trade-off*: Generated Markdown is covered by the repository-wide lint, so it must be lint-clean.

## Dependencies & Risk Notes

- **No real measurement yet**: Neither CI nor automated Workspaces have model weights. The merged work proves that the pipeline is correct, not that the current model is good. The first operator run provides that.
- **Label quality**: Wrong or debatable labels directly distort the ranking. Ambiguous pairs should be left out, and the "worst-scored rows" section helps reviewers find mistakes.
- **Overfitting to the benchmark**: The Suggested Threshold is chosen on the same rows used to report its accuracy, so that accuracy is optimistic. Label it as such in the report.
- **Silent dimension mismatch**: The encoder truncates to the declared `dimension`, so a model with fewer dimensions would return shorter vectors without an error. The explicit length check covers this.
- **Dictionary availability**: `data/dicts/` is gitignored but copied into Workspaces through `.worktreeinclude`, so the target-membership test runs in `execute` and skips in CI. Dictionary files use CRLF line endings; read them with `load_words()`.
- **Memory**: Load one model at a time and release it before loading the next.
- **Gated models**: Operators download weights and accept licenses themselves before a run.
- **Watchlist**: `.github/workflows/ci.yml` needs no change, because new tests run under the existing `pytest` command.
