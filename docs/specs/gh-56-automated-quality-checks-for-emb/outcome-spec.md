---
work_item: gh-56
issue_url: https://github.com/fortis3000/word_game/issues/56
artifact: outcome_spec
created_at: "2026-12-27T17:20:02Z"
---

# Outcome Spec: Embedding Model Quality Evaluation (`gh-56`)

## Goal & Context

The game's fairness depends on how well the embedding model scores a **Guess** against **Target Words**, yet nothing measures this, so a model change today would be a guess. This work adds an offline, repeatable evaluation that scores the configured model (the *baseline*) and any number of candidate models on a versioned word-pair benchmark in `en`, `de` and `ru`. It reports KPIs tied to gameplay and gives each candidate a verdict against the baseline, so an operator can choose a model from evidence.

## Desired Outcomes & Invariants

1. **Versioned in Git**: One UTF-8 CSV per configured language lives at `benchmarks/embedding_quality/<lang>.csv` with the header `target,guess,relation,topic`. It MUST NOT live under `/data/`, which is gitignored and absent in CI.
2. **Relation labels**: `relation` is exactly one of the values below. The first three levels follow the game's own tutorial image (OCEAN: SEA is a close match, WATER is related, APPLE is unrelated).

   | `relation` | Meaning | Expected game behavior |
   | --- | --- | --- |
   | `close` | Synonym or near-synonym | Clears the **Target Word** |
   | `related` | Same topic or a clear association | Either outcome is acceptable |
   | `unrelated` | No meaningful link | Does not clear |
   | `lookalike` | Similar spelling, unrelated meaning (house / mouse) | Does not clear |
   | `same_word` | The **Target Word** itself after lowercasing and, in German, dropping the article (`Die Zeit` / `zeit`) | Rejected as too similar |

3. **Runtime text parity**: `target` is an exact **Dictionary** string (case and German article preserved). `guess` equals `guess.strip().lower()`, as the **Game API** sends it, and has more than 2 letters.
4. **Minimum size per language**: at least 60 `close`, 60 `related`, 50 `unrelated`, 30 `lookalike` and 15 `same_word` rows, across at least 8 topics. Each `(target, guess)` pair is unique and each target has exactly one topic.
5. **Strict validation**: A malformed header, unknown label, empty field, duplicate pair, un-normalized guess or conflicting topic fails the run with the file and line number. Targets missing from the **Dictionary** produce a warning and are listed in the report, because dictionaries evolve separately.
6. **KPI definitions**: The pipeline computes exactly the KPIs below. "Negative" means `unrelated` plus `lookalike`, `T` is the production match threshold (`0.6`), and `R` is the too-similar limit (`0.98`). Score-based KPIs are reported per language and as an unweighted mean over languages (*macro*). Suggested Threshold, latency, load time and disk size are reported once per model.

   | KPI | Role | Definition |
   | --- | --- | --- |
   | Ordering Score | Primary, decides ranking | Mean of ROC-AUC(`close` over `related`) and ROC-AUC(`related` over negative); ties count 0.5 |
   | Board Hit Rate | Guardrail | Share of `close` and `related` rows where the intended target scores strictly highest on a 5-word board |
   | Clear Rate | Gameplay at `T` | Share of `close` rows with `T <= score <= R` |
   | False Clear Rate | Gameplay at `T` | Share of negative rows with `score >= T`; also reported for `lookalike` alone |
   | Related Clear Rate | Informational | Share of `related` rows with `T <= score <= R` |
   | Too-Similar Error Rate | Informational | Share of `close` and `related` rows with `score > R` |
   | Same-Word Rejection Rate | Informational | Share of `same_word` rows with `score > R` |
   | Suggested Threshold | Informational | Single threshold for all languages, from `0.00` to `0.98` in steps of `0.01`, that maximizes macro balanced accuracy, `(Clear Rate + 1 - False Clear Rate) / 2`; ties pick the lowest. Balanced accuracy is reported at both this value and `T` |
   | Guess Latency | Informational | p50 and p95 milliseconds to encode one guess on CPU, after warm-up |
   | Load Time, Disk Size | Informational | Seconds to load the model; bytes on disk, or `null` when the path is not a directory |

7. **Boards are reproducible**: Each board holds the intended target plus 4 targets from other topics, none labeled `close`, `related` or `same_word` for that guess. Selection uses the configured seed, and every model sees identical boards.
8. **Rules have one source**: `T` and `R` are named constants in a dependency-free module used by both `src/game/main.py` and the evaluator. Gameplay behavior does not change.
9. **Verdict per candidate**: Differences from the baseline carry a 95% confidence interval from a seeded paired bootstrap: both models are scored on the same resampled rows, drawn within each language and `relation`. The first matching rule applies.
   1. `regression`: in any language, the interval for Ordering Score or Board Hit Rate lies entirely below 0.
   2. `improvement`: the interval for macro Ordering Score lies entirely above 0.
   3. `no_clear_difference`: anything else.
10. **Optional KPI floors**: `kpi_floors` in the config may set minimum macro values for Ordering Score, Board Hit Rate and Clear Rate, and a maximum for False Clear Rate. Floors apply to every model, including the baseline, and are reported separately from the verdict. When unset, the report says "not configured".
11. **Advisory only**: The tool never edits config, thresholds, **Pre-Calculated Embeddings** or model files.
12. **Same encoding as production**: Models load through the existing `build_sentence_transformer_encoder` (CPU, `float32`, normalized, no prompt, `local_files_only=True`). The tool never downloads a model. A vector that is not finite and unit-length, or whose length differs from the declared `dimension`, fails the run.
13. **Configuration**: A new `embedding_evaluation` section in `configs/config.yaml` holds dataset paths, output directory, seed, bootstrap and latency sample counts, floors and `candidates` (`model_name`, `model_path`, `dimension`). The baseline always comes from the existing `embeddings` section. With no candidates, the run produces a baseline-only report.
14. **CLI**: `scripts/evaluate_embeddings.py` and `make evaluate-embeddings` run the evaluation. Exit codes are `0` for a completed run, `1` when `--fail-on-regression` is set and any candidate regresses or any floor is missed, and `2` for invalid input or a model failure. On exit code `2`, no report is written.
15. **Reports**: Each completed run writes a JSON and a Markdown report under `reports/embedding_evaluation/`, named by UTC timestamp. The JSON includes per-row scores, dataset SHA-256 digests, seed, thresholds, library versions and platform. The Markdown opens with a table of models sorted by macro Ordering Score, showing verdicts, followed by per-language KPIs and the 10 worst-scored rows per model and language. Reports identify models by `model_name` and contain no absolute local paths. The Markdown passes `pymarkdown`.
16. **Deterministic**: The same vectors, datasets and config give identical KPIs, boards, intervals and verdicts. Only timestamps, latency, load time and environment details may differ.
17. **Light dependencies**: Dataset, KPI and report code uses only the standard library, Pydantic and existing project modules, with no new dependency in `pyproject.toml`. Heavy ML imports stay lazy, so all logic is tested in CI without model weights.

## Scope & Non-Goals

### In Scope

- Benchmark CSVs for `en`, `de` and `ru`.
- Evaluation modules under `src/evaluation/`, the CLI, the Make target and the config section.
- Extraction of the two threshold constants, with no behavior change.
- Tests under `tests/evaluation/`.
- The living docs and new ADR listed in the [Design Plan](design-plan.md), and the Constitution updates below.

### Proposed Constitution Updates

To be applied by `execute` once approved at Spec Sign-Off:

- `GLOSSARY.md`: add **Embedding Benchmark** (the versioned word pairs labeled by relation, used to compare embedding models offline) and **Ordering Score** (the primary model-selection KPI: how reliably a model ranks close pairs above related pairs, and related pairs above unrelated ones).
- `AGENTS.md`: add `src/evaluation/`, `scripts/evaluate_embeddings.py` and `benchmarks/embedding_quality/` to the component map.
- `CODING_STANDARDS.md`: add `tests/evaluation/` to the mirrored test folders, and require an evaluation report before the configured embedding model changes.

### Non-Goals

- Switching the production model or changing the `0.6` or `0.98` thresholds.
- Running real model weights in CI, or editing `.github/workflows/ci.yml`.
- Model-specific prompts or prefixes. Models are judged as drop-in replacements; one that needs a prompt would first need an **Embedding Service** change.
- Fine-tuning, GPU benchmarks, hosted embedding APIs, or load tests of the running service.
- Collecting player guesses as evaluation data.

## Acceptance & Verification

### Deterministic Checks

```bash
uv run --no-sync ruff format --check .
uv run --no-sync ruff check .
uv run --no-sync pymarkdown scan .
uv run --no-sync python -m coverage run -m pytest -v tests --ignore=tests/embedding_service
uv run --no-sync python -m coverage report -m --fail-under=80
```

### Behavioral Test Cases

All tests use injected fake encoders and need no model weights.

1. **Shipped datasets (1-4)**: every configured language has a valid CSV that meets the minimum counts. A separate test checks targets against the **Dictionary** and skips only when `data/dicts/` is absent. It MUST run, not skip, in the `execute` Workspace.
2. **Validation errors (5)**: one parametrized case per malformed input, each asserting the file and line number.
3. **KPI values (6)**: hand-computed fixtures cover perfect, reversed and tied orderings, and scores exactly at `0.6` and `0.98`.
4. **Boards (7)**: the same seed gives the same boards; no distractor shares the target's topic or is a labeled match for the guess.
5. **Threshold constants (8)**: `WordGame` defaults to the shared `T`, `process_guess` accepts `0.98` and rejects a score just above it, and existing game tests pass unmodified.
6. **Verdicts (9)**: a clearly better, a clearly worse and an identical fake model yield `improvement`, `regression` and `no_clear_difference`. A model that improves overall but regresses in one language yields `regression`.
7. **Floors and exit codes (10, 14)**: exit codes `0`, `1` and `2` are each exercised, including a baseline that misses a floor, and exit code `2` leaves no report behind.
8. **Encoder contract (12)**: wrong dimension, non-unit and non-finite vectors each fail the run.
9. **Reports (15, 16)**: two runs match after removing the permitted fields; no absolute path appears; the generated Markdown passes `pymarkdown`.
10. **Light imports (17)**: importing the evaluation modules and the CLI in a fresh interpreter does not import `torch`, `numpy` or `sentence_transformers`.

### Human Review

- A reader of each language reviews the benchmark labels in the pull request. The files are first-party judgments, and the docs MUST say so rather than imply human-rated survey data.
- After merge, an operator with local weights runs `make evaluate-embeddings` to produce the first real baseline report. Automated Runs have no model weights, so `execute` MUST state that this step is outstanding and MUST NOT present fake-encoder results as model quality.

## Open Questions / Assumptions

1. **Should merely related words count as correct matches?** (blocking) The tutorial image marks WATER as only "Related" to OCEAN, while the written rules invite any word that "relates to" a target.
   - **Proposed default**: No. `close` words must clear, and `related` words may go either way but must rank between `close` and `unrelated`.
2. **Who writes and approves the benchmark labels?** (blocking) About 215 pairs per language are needed.
   - **Proposed default**: `execute` drafts all three files, and you or another reader of each language approve them in the pull request. No third-party dataset is imported, which avoids licensing questions and vocabulary that is not in the game.
3. **How automated should real-model runs be?** (blocking) CI has no model weights.
   - **Proposed default**: One command run by an operator, with `--fail-on-regression` available for scripts. CI tests the pipeline and datasets only.
4. **Which candidate models should be configured first?** (non-blocking)
   - **Proposed default**: None. `candidates` ships empty, with a documented example.
5. **What minimum KPI values are acceptable?** (non-blocking) No model has been measured yet, so any number now would be arbitrary.
   - **Proposed default**: Ship without floors and set them after the first baseline report.
