"""Offline CLI that compares embedding models on the Embedding Benchmark.

Exit codes: 0 completed, 1 regression or missed KPI floor with ``--fail-on-regression``,
2 invalid input or a model failure (no report is written).
"""

import argparse
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
import gc
import importlib
import math
import os
from pathlib import Path
import random
import sys
import time
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.precompute_embeddings import (  # noqa: E402
    EncodeFn,
    build_sentence_transformer_encoder,
)
from src.data.embeddings import NORM_TOLERANCE  # noqa: E402
from src.data.loader import load_config, load_words  # noqa: E402
from src.evaluation.compare import (  # noqa: E402
    KpiFloors,
    Verdict,
    check_floors,
    compare_models,
)
from src.evaluation.dataset import (  # noqa: E402
    BenchmarkDataset,
    DatasetError,
    build_boards,
    load_dataset,
)
from src.evaluation.kpis import (  # noqa: E402
    ScoredRow,
    compute_kpis,
    lost_comparisons,
    macro_kpis,
    percentile,
    suggest_threshold,
)
from src.evaluation.report import (  # noqa: E402
    DatasetInfo,
    EvaluationReport,
    LatencyStats,
    ModelReport,
    RowResult,
    collect_environment,
    write_report,
)
from src.game.rules import SIMILARITY_THRESHOLD, TOO_SIMILAR_THRESHOLD  # noqa: E402
from src.utils.logger import get_logger  # noqa: E402

logger = get_logger(__name__)

BATCH_SIZE = 64
WARM_UP_CALLS = 3

# Called with (model_path, embedding_dim); returns the batched encoding function.
type EncoderFactory = Callable[[str, int], EncodeFn]
type Boards = Mapping[tuple[str, str], tuple[str, ...]]

# Reports identify models by name, so a name must not be an absolute path or break Markdown.
type ModelName = Annotated[str, Field(pattern=r"^\w[\w.@+/-]*$")]


class EvaluationError(ValueError):
    """Invalid input or a model that breaks the encoding contract."""


class ModelSpec(BaseModel):
    """One model to evaluate."""

    model_config = ConfigDict(extra="forbid")

    model_name: ModelName
    model_path: str = Field(min_length=1)
    dimension: int = Field(gt=0)


class EvaluationSettings(BaseModel):
    """The ``embedding_evaluation`` section of the configuration."""

    model_config = ConfigDict(extra="forbid")

    datasets: dict[str, str] = Field(min_length=1)
    output_dir: str = Field(min_length=1)
    seed: int
    bootstrap_samples: int = Field(gt=0)
    latency_samples: int = Field(gt=0)
    kpi_floors: KpiFloors = KpiFloors()
    candidates: list[ModelSpec] = []


@dataclass(frozen=True)
class Benchmark:
    """The validated benchmark of one language, with its boards."""

    dataset: BenchmarkDataset
    boards: Boards
    info: DatasetInfo


def parse_settings(config: Mapping[str, Any]) -> EvaluationSettings:
    """Validate the evaluation section and its languages."""
    try:
        settings = EvaluationSettings.model_validate(config.get("embedding_evaluation"))
    except ValidationError as exc:
        raise EvaluationError(f"Invalid 'embedding_evaluation' configuration: {exc}") from exc
    dictionaries = config["data"]["languages"]
    if settings.datasets.keys() != dictionaries.keys():
        raise EvaluationError(
            f"'embedding_evaluation.datasets' covers {sorted(settings.datasets)}, but the "
            f"configured dictionaries are {sorted(dictionaries)}"
        )
    return settings


def select_models(
    config: Mapping[str, Any],
    settings: EvaluationSettings,
    baseline_path: str | None,
    candidate_names: Sequence[str] | None,
) -> list[ModelSpec]:
    """Return the baseline followed by the requested candidates."""
    embeddings = config["embeddings"]
    try:
        baseline = ModelSpec(
            model_name=embeddings["model_name"],
            model_path=baseline_path or embeddings["model_name"],
            dimension=embeddings["dimension"],
        )
    except ValidationError as exc:
        raise EvaluationError(f"Invalid 'embeddings' configuration: {exc}") from exc

    names = [baseline.model_name, *(model.model_name for model in settings.candidates)]
    repeated = [name for name, count in Counter(names).items() if count > 1]
    if repeated:
        raise EvaluationError(f"Model names must be unique, repeated: {repeated}")
    if not candidate_names:
        return [baseline, *settings.candidates]
    unknown = sorted(set(candidate_names) - set(names[1:]))
    if unknown:
        raise EvaluationError(f"Unknown candidate(s) {unknown}, configured: {names[1:]}")
    return [baseline, *(m for m in settings.candidates if m.model_name in candidate_names)]


def load_benchmark(language: str, path: str, dictionary_path: str, seed: int) -> Benchmark:
    """Load one language, draw its boards and note targets missing from the Dictionary."""
    dataset = load_dataset(path, language)
    missing = dataset.missing_targets(set(load_words(dictionary_path).values()))
    if missing:
        logger.warning(f"Benchmark targets missing from the '{language}' Dictionary: {missing}")
    info = DatasetInfo(
        # A machine-local path must not reach the report.
        path=Path(path).name if Path(path).is_absolute() else Path(path).as_posix(),
        sha256=dataset.sha256,
        rows=Counter(row.relation for row in dataset.rows),
        missing_targets=missing,
    )
    return Benchmark(dataset, build_boards(dataset, seed), info)


def encode_checked(encode: EncodeFn, texts: list[str], dimension: int) -> list[list[float]]:
    """Encode one batch and verify that every vector is finite, unit-length and complete."""
    encoded: Any = encode(texts)
    raw_rows = encoded.tolist() if hasattr(encoded, "tolist") else encoded
    vectors = [[float(value) for value in row] for row in raw_rows]
    if len(vectors) != len(texts):
        raise EvaluationError(f"got {len(vectors)} vectors for {len(texts)} texts")
    for text, vector in zip(texts, vectors):
        if len(vector) != dimension:
            raise EvaluationError(
                f"vector for '{text}' has {len(vector)} dimensions, declared: {dimension}"
            )
        norm = math.hypot(*vector)
        if not math.isfinite(norm) or abs(norm - 1) > NORM_TOLERANCE:
            raise EvaluationError(f"vector for '{text}' is not finite and unit-length: {norm=}")
    return vectors


def measure_latency(encode: EncodeFn, guesses: Sequence[str]) -> LatencyStats:
    """Time single-guess encoding after a warm-up."""
    for _ in range(WARM_UP_CALLS):
        encode([guesses[0]])
    durations = []
    for guess in guesses:
        started = time.perf_counter()
        encode([guess])
        durations.append((time.perf_counter() - started) * 1000)
    return LatencyStats(
        samples=len(durations),
        p50_ms=percentile(durations, 0.5),
        p95_ms=percentile(durations, 0.95),
    )


def directory_size(path: str) -> int | None:
    """Return the bytes stored under a model directory, or None for anything else."""
    directory = Path(path)
    if not directory.is_dir():
        return None
    return sum(file.stat().st_size for file in directory.rglob("*") if file.is_file())


def score_rows(benchmark: Benchmark, vectors: Mapping[str, Sequence[float]]) -> list[RowResult]:
    """Score every benchmark row and play its board."""

    def similarity(guess: str, target: str) -> float:
        # Vectors are unit-length, so the dot product is the cosine similarity.
        return math.sumprod(vectors[guess], vectors[target])

    results = []
    for row in benchmark.dataset.rows:
        score = similarity(row.guess, row.target)
        distractors = benchmark.boards.get((row.target, row.guess))
        board = distractors and {word: similarity(row.guess, word) for word in distractors}
        results.append(
            RowResult(
                target=row.target,
                guess=row.guess,
                relation=row.relation,
                topic=row.topic,
                score=score,
                lost_comparisons=0,
                board=board,
                board_hit=score > max(board.values()) if board else None,
            )
        )
    for result, lost in zip(results, lost_comparisons(_scored(results))):
        result.lost_comparisons = lost
    return results


def _scored(rows: Sequence[RowResult]) -> list[ScoredRow]:
    return [ScoredRow(row.relation, row.score, row.board_hit) for row in rows]


def evaluate_model(
    spec: ModelSpec,
    is_baseline: bool,
    benchmarks: Mapping[str, Benchmark],
    settings: EvaluationSettings,
    encoder_factory: EncoderFactory,
) -> ModelReport:
    """Load one model, measure it and score the whole benchmark with it."""
    all_rows = [row for benchmark in benchmarks.values() for row in benchmark.dataset.rows]
    texts = list(dict.fromkeys(text for row in all_rows for text in (row.target, row.guess)))
    # The seed gives every model the same guesses to time.
    timed_guesses = random.Random(f"{settings.seed}:latency").choices(
        [row.guess for row in all_rows], k=settings.latency_samples
    )
    try:
        started = time.perf_counter()
        encode = encoder_factory(spec.model_path, spec.dimension)
        load_seconds = time.perf_counter() - started
        vectors: dict[str, list[float]] = {}
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start : start + BATCH_SIZE]
            vectors.update(zip(batch, encode_checked(encode, batch, spec.dimension)))
        latency = measure_latency(encode, timed_guesses)
        disk_bytes = directory_size(spec.model_path)
    except Exception as exc:
        raise EvaluationError(f"Model '{spec.model_name}' failed: {exc}") from exc

    rows = {language: score_rows(benchmark, vectors) for language, benchmark in benchmarks.items()}
    scored = [_scored(language_rows) for language_rows in rows.values()]
    languages = dict(zip(rows, map(compute_kpis, scored)))
    macro = macro_kpis(list(languages.values()))
    floors = settings.kpi_floors
    return ModelReport(
        model_name=spec.model_name,
        is_baseline=is_baseline,
        dimension=spec.dimension,
        macro=macro,
        languages=languages,
        suggested_threshold=suggest_threshold(scored),
        latency=latency,
        load_seconds=load_seconds,
        disk_bytes=disk_bytes,
        floors=check_floors(macro, floors) or None,
        comparison=None,
        rows=rows,
    )


def run_evaluation(
    config: Mapping[str, Any],
    encoder_factory: EncoderFactory,
    baseline_path: str | None = None,
    candidate_names: Sequence[str] | None = None,
) -> EvaluationReport:
    """Evaluate the baseline and its candidates without writing anything."""
    settings = parse_settings(config)
    models = select_models(config, settings, baseline_path, candidate_names)
    benchmarks = {
        language: load_benchmark(
            language, path, config["data"]["languages"][language], settings.seed
        )
        for language, path in settings.datasets.items()
    }

    reports: list[ModelReport] = []
    for spec in models:
        reports.append(
            evaluate_model(spec, not reports, benchmarks, settings, encoder_factory),
        )
        # Free the model before the next one is loaded.
        gc.collect()

    baseline, *candidates = reports
    baseline_rows = {language: _scored(rows) for language, rows in baseline.rows.items()}
    for candidate in candidates:
        candidate.comparison = compare_models(
            baseline_rows,
            {language: _scored(rows) for language, rows in candidate.rows.items()},
            seed=settings.seed,
            samples=settings.bootstrap_samples,
        )
    return EvaluationReport(
        created_at=datetime.now(UTC),
        seed=settings.seed,
        bootstrap_samples=settings.bootstrap_samples,
        match_threshold=SIMILARITY_THRESHOLD,
        too_similar_threshold=TOO_SIMILAR_THRESHOLD,
        kpi_floors=settings.kpi_floors if baseline.floors else None,
        datasets={language: benchmark.info for language, benchmark in benchmarks.items()},
        environment=collect_environment(),
        models=reports,
    )


def has_failures(report: EvaluationReport) -> bool:
    """Return True if a candidate regressed or any model missed a KPI floor."""
    return any(
        (model.comparison is not None and model.comparison.verdict is Verdict.REGRESSION)
        or any(not check.passed for check in model.floors or [])
        for model in report.models
    )


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Compare embedding models on the Embedding Benchmark of the game."
    )
    parser.add_argument(
        "--config",
        default="configs/config.yaml",
        help="Path to configuration YAML file (default: configs/config.yaml).",
    )
    parser.add_argument(
        "--baseline-path",
        default=None,
        help="Local directory of the configured model (defaults to MODEL_PATH or its model_name).",
    )
    parser.add_argument(
        "--candidate",
        action="append",
        default=None,
        metavar="MODEL_NAME",
        help="Evaluate only this configured candidate (repeatable, default: all).",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Override the report directory (default: embedding_evaluation.output_dir).",
    )
    parser.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Exit with 1 if a candidate regresses or any model misses a KPI floor.",
    )
    return parser


def main(argv: Sequence[str] | None = None, encoder_factory: EncoderFactory | None = None) -> int:
    """CLI entry point; tests inject ``encoder_factory`` to run without model weights."""
    args = build_arg_parser().parse_args(argv)
    try:
        if encoder_factory is None:
            # Import first, so that the import time is not counted as the baseline's load time.
            importlib.import_module("sentence_transformers")
            encoder_factory = build_sentence_transformer_encoder
        config = load_config(args.config)
        report = run_evaluation(
            config,
            encoder_factory,
            baseline_path=args.baseline_path or os.getenv("MODEL_PATH"),
            candidate_names=args.candidate,
        )
        output_dir = args.output_dir or config["embedding_evaluation"]["output_dir"]
        json_path, markdown_path = write_report(report, output_dir)
    except (EvaluationError, DatasetError, FileNotFoundError, ImportError) as exc:
        logger.error(f"Evaluation failed: {exc}")
        return 2
    except Exception:
        # An uncaught error would exit with 1, which means "regression".
        logger.exception("Evaluation failed")
        return 2

    for model in report.models:
        verdict = model.comparison.verdict if model.comparison else "baseline"
        logger.info(
            f"{model.model_name}: {verdict}, Ordering Score {model.macro.ordering_score:.3f}"
        )
    logger.info(f"Evaluation complete: {json_path} and {markdown_path}")
    return 1 if args.fail_on_regression and has_failures(report) else 0


if __name__ == "__main__":
    raise SystemExit(main())
