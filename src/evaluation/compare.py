"""Comparison of a candidate model with the baseline, and optional KPI floors."""

from collections.abc import Mapping, Sequence
from enum import StrEnum
import random
from statistics import fmean
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.evaluation.dataset import BOARD_RELATIONS, Relation
from src.evaluation.kpis import (
    NEGATIVE_RELATIONS,
    Kpis,
    ScoredRow,
    ordering_score,
    percentile,
)

LOWER_QUANTILE = 0.025
UPPER_QUANTILE = 0.975
# Rounding keeps float noise from turning a zero difference into a verdict.
DIFFERENCE_DIGITS = 12

type LanguageRows = Mapping[str, Sequence[ScoredRow]]
type RowPairs = Mapping[Relation, Sequence[tuple[ScoredRow, ScoredRow]]]


class Verdict(StrEnum):
    """Outcome of comparing a candidate with the baseline."""

    REGRESSION = "regression"
    IMPROVEMENT = "improvement"
    NO_CLEAR_DIFFERENCE = "no_clear_difference"


class Difference(BaseModel):
    """Candidate minus baseline, with its 95% confidence interval."""

    value: float
    low: float
    high: float


class KpiDifferences(BaseModel):
    """Differences of the KPIs that decide the verdict."""

    ordering_score: Difference
    board_hit_rate: Difference


class Comparison(BaseModel):
    """A candidate judged against the baseline."""

    verdict: Verdict
    macro: KpiDifferences
    languages: dict[str, KpiDifferences]


type Share = Annotated[float, Field(ge=0, le=1)]


class KpiFloors(BaseModel):
    """Optional limits for macro KPIs; unset limits are not checked."""

    model_config = ConfigDict(extra="forbid")

    min_ordering_score: Share | None = None
    min_board_hit_rate: Share | None = None
    min_clear_rate: Share | None = None
    max_false_clear_rate: Share | None = None


class FloorCheck(BaseModel):
    """One configured limit applied to one model."""

    kpi: str
    bound: Literal["min", "max"]
    limit: float
    value: float
    passed: bool


def check_floors(macro: Kpis, floors: KpiFloors) -> list[FloorCheck]:
    """Check the macro KPIs against every configured limit."""
    checks = []
    for name, limit in floors.model_dump(exclude_none=True).items():
        bound, _, kpi = name.partition("_")
        value = getattr(macro, kpi)
        passed = value >= limit if bound == "min" else value <= limit
        checks.append(FloorCheck(kpi=kpi, bound=bound, limit=limit, value=value, passed=passed))
    return checks


def _pair_rows(baseline: Sequence[ScoredRow], candidate: Sequence[ScoredRow]) -> RowPairs:
    """Group the results of both models for the same benchmark rows by relation."""
    pairs: dict[Relation, list[tuple[ScoredRow, ScoredRow]]] = {}
    for base_row, candidate_row in zip(baseline, candidate, strict=True):
        pairs.setdefault(base_row.relation, []).append((base_row, candidate_row))
    return pairs


def _ordering_score_of(pairs: RowPairs, model: int) -> float:
    def scores(*relations: Relation) -> list[float]:
        return [pair[model].score for relation in relations for pair in pairs[relation]]

    return ordering_score(
        scores(Relation.CLOSE), scores(Relation.RELATED), scores(*NEGATIVE_RELATIONS)
    )


def _differences(pairs: RowPairs) -> tuple[float, float]:
    """Return candidate minus baseline for the Ordering Score and the Board Hit Rate."""
    boards = [pair for relation in BOARD_RELATIONS for pair in pairs[relation]]
    gained_hits = sum(bool(new.board_hit) - bool(old.board_hit) for old, new in boards)
    return (
        _ordering_score_of(pairs, 1) - _ordering_score_of(pairs, 0),
        gained_hits / len(boards),
    )


def _with_interval(value: float, resampled: Sequence[float]) -> Difference:
    return Difference(
        value=round(value, DIFFERENCE_DIGITS),
        low=round(percentile(resampled, LOWER_QUANTILE), DIFFERENCE_DIGITS),
        high=round(percentile(resampled, UPPER_QUANTILE), DIFFERENCE_DIGITS),
    )


def _decide(macro: KpiDifferences, languages: Mapping[str, KpiDifferences]) -> Verdict:
    """Apply the verdict rules in order; the first match wins."""
    guarded = [d for kpis in languages.values() for d in (kpis.ordering_score, kpis.board_hit_rate)]
    if any(difference.high < 0 for difference in guarded):
        return Verdict.REGRESSION
    if macro.ordering_score.low > 0:
        return Verdict.IMPROVEMENT
    return Verdict.NO_CLEAR_DIFFERENCE


def compare_models(
    baseline: LanguageRows, candidate: LanguageRows, *, seed: int, samples: int
) -> Comparison:
    """Compare two models with a paired bootstrap.

    Every resample draws the same rows for both models, within each language and relation.
    """
    rng = random.Random(f"{seed}:bootstrap")
    pairs = {language: _pair_rows(baseline[language], candidate[language]) for language in baseline}
    observed = {language: _differences(pairs[language]) for language in pairs}
    resampled: dict[str, list[tuple[float, float]]] = {language: [] for language in pairs}
    for _ in range(samples):
        for language, groups in pairs.items():
            draw = {name: rng.choices(rows, k=len(rows)) for name, rows in groups.items()}
            resampled[language].append(_differences(draw))

    def summarize(
        value: tuple[float, float], draws: Sequence[tuple[float, float]]
    ) -> KpiDifferences:
        ordering, hits = zip(*draws)
        return KpiDifferences(
            ordering_score=_with_interval(value[0], ordering),
            board_hit_rate=_with_interval(value[1], hits),
        )

    def macro_of(values: Sequence[tuple[float, float]]) -> tuple[float, float]:
        ordering, hits = zip(*values)
        return fmean(ordering), fmean(hits)

    languages = {language: summarize(observed[language], resampled[language]) for language in pairs}
    macro = summarize(
        macro_of(list(observed.values())),
        [macro_of(draws) for draws in zip(*resampled.values(), strict=True)],
    )
    return Comparison(verdict=_decide(macro, languages), macro=macro, languages=languages)
