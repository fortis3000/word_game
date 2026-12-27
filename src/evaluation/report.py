"""Evaluation report: schema, Markdown rendering and writing to disk."""

from collections.abc import Iterator, Sequence
from datetime import datetime
from importlib import metadata
from pathlib import Path
import platform
import re

from pydantic import BaseModel

from src.evaluation.compare import Comparison, Difference, FloorCheck, KpiDifferences, KpiFloors
from src.evaluation.dataset import Relation
from src.evaluation.kpis import Kpis, ThresholdSuggestion

FORMAT_VERSION = 1
WORST_ROWS = 10
REPORTED_LIBRARIES = ("sentence-transformers", "transformers", "torch", "numpy", "pydantic")
MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]<>|#])")


class DatasetInfo(BaseModel):
    """Identity and size of one benchmark file."""

    path: str
    sha256: str
    rows: dict[Relation, int]
    missing_targets: list[str]


class Environment(BaseModel):
    """Where the evaluation ran; None marks a library that is not installed."""

    python: str
    platform: str
    libraries: dict[str, str | None]


class RowResult(BaseModel):
    """The score of one benchmark row, with its board for close and related rows."""

    target: str
    guess: str
    relation: Relation
    topic: str
    score: float
    lost_comparisons: float
    board: dict[str, float] | None
    board_hit: bool | None


class LatencyStats(BaseModel):
    """Milliseconds to encode one guess on CPU."""

    samples: int
    p50_ms: float
    p95_ms: float


class ModelReport(BaseModel):
    """Everything measured for one model."""

    model_name: str
    is_baseline: bool
    dimension: int
    macro: Kpis
    languages: dict[str, Kpis]
    suggested_threshold: ThresholdSuggestion
    latency: LatencyStats
    load_seconds: float
    disk_bytes: int | None
    floors: list[FloorCheck] | None
    comparison: Comparison | None
    rows: dict[str, list[RowResult]]


class EvaluationReport(BaseModel):
    """One completed evaluation run."""

    format_version: int = FORMAT_VERSION
    created_at: datetime
    seed: int
    bootstrap_samples: int
    match_threshold: float
    too_similar_threshold: float
    kpi_floors: KpiFloors | None
    datasets: dict[str, DatasetInfo]
    environment: Environment
    models: list[ModelReport]


def collect_environment() -> Environment:
    """Describe the interpreter, platform and ML libraries without importing them."""

    def version(library: str) -> str | None:
        try:
            return metadata.version(library)
        except metadata.PackageNotFoundError:
            return None

    return Environment(
        python=platform.python_version(),
        platform=platform.platform(),
        libraries={library: version(library) for library in REPORTED_LIBRARIES},
    )


def _text(value: str) -> str:
    """Escape text from data files for a Markdown table cell."""
    return MARKDOWN_SPECIAL.sub(r"\\\1", " ".join(value.split()))


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> Iterator[str]:
    yield f"| {' | '.join(header)} |"
    yield f"| {' | '.join('---' for _ in header)} |"
    for row in rows:
        yield f"| {' | '.join(row)} |"
    yield ""


def _number(value: float) -> str:
    return f"{value:.3f}"


def _difference(value: Difference) -> str:
    return f"{value.value:+.3f} ({value.low:+.3f} to {value.high:+.3f})"


def _verdict(model: ModelReport) -> str:
    return "baseline" if model.comparison is None else f"`{model.comparison.verdict}`"


def _floors(model: ModelReport) -> str:
    if model.floors is None:
        return "not configured"
    missed = [f"`{check.kpi}`" for check in model.floors if not check.passed]
    return f"missed: {', '.join(missed)}" if missed else "met"


def _summary(models: Sequence[ModelReport]) -> Iterator[str]:
    yield from _table(
        [
            "Model",
            "Verdict",
            "Ordering Score",
            "Board Hit Rate",
            "Clear Rate",
            "False Clear Rate",
            "KPI floors",
        ],
        [
            [
                f"`{model.model_name}`",
                _verdict(model),
                _number(model.macro.ordering_score),
                _number(model.macro.board_hit_rate),
                _number(model.macro.clear_rate),
                _number(model.macro.false_clear_rate),
                _floors(model),
            ]
            for model in models
        ],
    )


def _reading_notes(report: EvaluationReport) -> Iterator[str]:
    yield (
        "Values are macro means over languages. Models are sorted by Ordering Score, which does "
        "not depend on a threshold. The Clear Rate and False Clear Rate use the game's current "
        f"match threshold of {report.match_threshold}."
    )
    yield ""
    yield "- This report is advice for a person. It changes no configuration."
    yield (
        "- An `improvement` verdict does not mean that a model works at the current threshold. "
        "Review the threshold before switching."
    )
    yield (
        "- The Suggested Threshold is chosen on the same rows that measure it, so its balanced "
        "accuracy is optimistic."
    )
    yield (
        "- The benchmark labels are first-party judgments of this project, not human-rated "
        "survey data."
    )
    yield ""


def _comparisons(models: Sequence[ModelReport]) -> Iterator[str]:
    yield "## Differences from the baseline"
    yield ""
    compared = [(model, model.comparison) for model in models if model.comparison is not None]
    if not compared:
        yield "No candidates were evaluated."
        yield ""
        return
    yield "Candidate minus baseline, with the 95% confidence interval in parentheses."
    yield ""

    def row(name: str, scope: str, kpis: KpiDifferences) -> list[str]:
        return [name, scope, _difference(kpis.ordering_score), _difference(kpis.board_hit_rate)]

    yield from _table(
        ["Model", "Language", "Ordering Score", "Board Hit Rate"],
        [
            row(f"`{model.model_name}`", scope, kpis)
            for model, comparison in compared
            for scope, kpis in [("macro", comparison.macro), *comparison.languages.items()]
        ],
    )


def _language_kpis(models: Sequence[ModelReport]) -> Iterator[str]:
    yield "## KPIs by language"
    yield ""
    names = list(Kpis.model_fields)
    header = ["Language", *(name.replace("_", " ").capitalize() for name in names)]
    for model in models:
        yield f"### KPIs of `{model.model_name}`"
        yield ""
        yield from _table(
            header,
            [
                [scope, *(_number(getattr(kpis, name)) for name in names)]
                for scope, kpis in [*model.languages.items(), ("macro", model.macro)]
            ],
        )


def _thresholds_and_cost(models: Sequence[ModelReport], report: EvaluationReport) -> Iterator[str]:
    yield "## Suggested thresholds"
    yield ""
    yield from _table(
        [
            "Model",
            "Suggested Threshold",
            "Balanced accuracy there",
            f"Balanced accuracy at {report.match_threshold}",
        ],
        [
            [
                f"`{model.model_name}`",
                f"{model.suggested_threshold.threshold:.2f}",
                _number(model.suggested_threshold.balanced_accuracy),
                _number(model.suggested_threshold.balanced_accuracy_at_match_threshold),
            ]
            for model in models
        ],
    )
    yield "## Runtime cost"
    yield ""
    yield from _table(
        ["Model", "Dimension", "Latency p50 (ms)", "Latency p95 (ms)", "Load (s)", "Disk (MB)"],
        [
            [
                f"`{model.model_name}`",
                str(model.dimension),
                f"{model.latency.p50_ms:.1f}",
                f"{model.latency.p95_ms:.1f}",
                f"{model.load_seconds:.1f}",
                "unknown" if model.disk_bytes is None else f"{model.disk_bytes / 1e6:.1f}",
            ]
            for model in models
        ],
    )


def _floor_details(models: Sequence[ModelReport]) -> Iterator[str]:
    yield "## KPI floors"
    yield ""
    rows = [
        [
            f"`{model.model_name}`",
            f"`{check.kpi}`",
            f"{'at least' if check.bound == 'min' else 'at most'} {check.limit}",
            _number(check.value),
            "met" if check.passed else "missed",
        ]
        for model in models
        for check in model.floors or []
    ]
    if not rows:
        yield "KPI floors are not configured."
        yield ""
        return
    yield from _table(["Model", "KPI", "Limit", "Macro value", "Result"], rows)


def _worst_rows(models: Sequence[ModelReport]) -> Iterator[str]:
    yield "## Worst-scored rows"
    yield ""
    yield (
        "Rows that lose the largest share of their Ordering Score comparisons. "
        "Check their labels before blaming the model."
    )
    yield ""
    for model in models:
        for language, rows in model.rows.items():
            yield f"### Worst rows of `{model.model_name}` in {language}"
            yield ""
            worst = sorted(rows, key=lambda row: -row.lost_comparisons)[:WORST_ROWS]
            yield from _table(
                ["Target", "Guess", "Relation", "Score", "Lost comparisons"],
                [
                    [
                        _text(row.target),
                        _text(row.guess),
                        f"`{row.relation}`",
                        _number(row.score),
                        f"{row.lost_comparisons:.0%}",
                    ]
                    for row in worst
                ],
            )


def _run_details(report: EvaluationReport) -> Iterator[str]:
    yield "## Benchmark data"
    yield ""
    yield from _table(
        ["Language", "File", "SHA-256", "Rows", "Targets missing from the Dictionary"],
        [
            [
                language,
                f"`{info.path}`",
                f"`{info.sha256}`",
                str(sum(info.rows.values())),
                ", ".join(map(_text, info.missing_targets)) or "none",
            ]
            for language, info in report.datasets.items()
        ],
    )
    yield "## Run details"
    yield ""
    yield f"- Seed: {report.seed}"
    yield f"- Bootstrap samples: {report.bootstrap_samples}"
    yield f"- Too-similar limit: {report.too_similar_threshold}"
    yield f"- Python: {report.environment.python}"
    yield f"- Platform: `{report.environment.platform}`"
    for library, version in report.environment.libraries.items():
        yield f"- {library}: {version or 'not installed'}"


def render_markdown(report: EvaluationReport) -> str:
    """Render the report for people, with the best Ordering Score first."""
    models = sorted(report.models, key=lambda model: -model.macro.ordering_score)
    lines = [
        f"# Embedding model evaluation {report.created_at:%Y-%m-%d %H:%M:%S} UTC",
        "",
        *_summary(models),
        *_reading_notes(report),
        *_comparisons(models),
        *_language_kpis(models),
        *_thresholds_and_cost(models, report),
        *_floor_details(models),
        *_worst_rows(models),
        *_run_details(report),
    ]
    return "\n".join(lines) + "\n"


def write_report(report: EvaluationReport, output_dir: str | Path) -> tuple[Path, Path]:
    """Write the JSON and Markdown files together, or leave neither behind."""
    contents = {
        ".json": report.model_dump_json(indent=2) + "\n",
        ".md": render_markdown(report),
    }
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{report.created_at:%Y%m%dT%H%M%SZ}"
    written: list[Path] = []
    try:
        for suffix, content in contents.items():
            path = directory / f"{stem}{suffix}"
            with path.open("x", encoding="utf-8", newline="\n") as handle:
                written.append(path)
                handle.write(content)
    except OSError:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    json_path, markdown_path = written
    return json_path, markdown_path
