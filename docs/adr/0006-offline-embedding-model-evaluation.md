# ADR-0006: Offline Embedding Model Evaluation on a First-Party Benchmark

## Status

Accepted

## Date

2026-12-27

## Context

The fairness of the game depends on how well the embedding model scores a **Guess** against **Target Words**. Nothing measured this, so choosing another model would have been a guess. CI has no model weights, and public word-similarity sets do not match the game's inputs, such as German targets with articles against lowercase guesses.

## Decision

Compare models offline with `scripts/evaluate_embeddings.py` on a versioned **Embedding Benchmark** (specified in [`docs/specs/gh-56-automated-quality-checks-for-emb/`](../specs/gh-56-automated-quality-checks-for-emb/outcome-spec.md)):

- **First-party benchmark**: labeled pairs of real **Dictionary** words in `benchmarks/embedding_quality/`, reviewed in pull requests.
- **Ranking by order, not by accuracy at the current threshold**: the **Ordering Score** is the primary KPI. Rates at the production threshold are reported beside it.
- **Verdicts from confidence intervals**: a seeded paired bootstrap compares each candidate with the configured model. A regression in one language outweighs an overall improvement.
- **Same encoding as production**: the encoder builder of `scripts/precompute_embeddings.py` is reused, one model at a time.
- **One source for the thresholds**: `src/game/rules.py` has no imports and serves both the game and the evaluation.
- **Advice only**: the tool changes no configuration, threshold, artifact or model file. A person decides.
- **Light logic**: datasets, KPIs, comparison and reports use the standard library and Pydantic, so CI tests them without model weights.

KPI and format definitions live in [API, Data, and Metrics Reference](../architecture/api-and-data.md#evaluation-kpis).

## Consequences

### Positive

- A model change can be backed by a repeatable report, which can be committed as evidence.
- Models with different score distributions can be compared fairly, and the Suggested Threshold shows what a switch would need.
- The pipeline is fully tested in CI.

### Negative and Trade-Offs

- Labels reflect the judgment of a few people, and results cannot be compared with published scores.
- An operator with local weights has to run the evaluation. CI cannot detect a worse model.
- An `improvement` verdict does not mean that a model works at the current threshold, so a switch needs a threshold review.
- With a few hundred rows per language, similar models often end as `no_clear_difference`. Checking two KPIs in three languages also raises the chance of a false `regression`, which is the safer error.
- HTTP overhead is not measured, and the model settings stay duplicated between the encoder builder and `EmbeddingService.load_model`.

## Alternatives Considered

- **Public word-similarity dataset**: Rejected because of licensing, and because its vocabulary and text format differ from the game.
- **Accuracy at the current threshold as the primary KPI**: Rejected because it favors the model for which the threshold was chosen.
- **Fixed margin instead of confidence intervals**: Rejected because a margin does not separate noise from a real difference.
- **Calling the running Embedding Service**: Rejected because comparing several models would need several deployments.
- **NumPy or scikit-learn for the statistics**: Rejected because the data is small, and tests would depend on the ML extra.

## References

- [`scripts/evaluate_embeddings.py`](../../scripts/evaluate_embeddings.py)
- [`src/evaluation/`](../../src/evaluation)
- [`src/game/rules.py`](../../src/game/rules.py)
- [ADR-0004](0004-offline-precalculated-dictionary-embeddings.md)
- [Development and Deployment Runbook](../operations/development-and-deployment.md#evaluating-embedding-models)
