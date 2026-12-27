"""Verdicts against the baseline and KPI floors."""

from pydantic import ValidationError
import pytest

from src.evaluation.compare import FloorCheck, KpiFloors, Verdict, check_floors, compare_models
from src.evaluation.dataset import Relation
from src.evaluation.kpis import Kpis, ScoredRow

ROWS_PER_RELATION = 40


def model(quality: float, hit_every: int = 2) -> list[ScoredRow]:
    """Score one language. Quality 1 orders every relation correctly, 0 mixes them completely.

    The board of every ``hit_every``-th close and related row is a miss.
    """
    levels = {
        Relation.CLOSE: 0.8,
        Relation.RELATED: 0.5,
        Relation.UNRELATED: 0.2,
        Relation.LOOKALIKE: 0.2,
        Relation.SAME_WORD: 1.0,
    }
    rows = []
    for relation, level in levels.items():
        for i in range(ROWS_PER_RELATION):
            noise = (i * 17 % ROWS_PER_RELATION) / ROWS_PER_RELATION
            score = quality * level + (1 - quality) * noise
            has_board = relation in (Relation.CLOSE, Relation.RELATED)
            rows.append(ScoredRow(relation, score, i % hit_every != 0 if has_board else None))
    return rows


def compare(baseline: dict, candidate: dict, seed: int = 56):
    return compare_models(baseline, candidate, seed=seed, samples=200)


def test_clearly_better_model_is_an_improvement() -> None:
    result = compare({"en": model(0.2), "de": model(0.2)}, {"en": model(0.9), "de": model(0.9)})

    assert result.verdict is Verdict.IMPROVEMENT
    assert result.macro.ordering_score.low > 0


def test_clearly_worse_model_is_a_regression() -> None:
    result = compare({"en": model(0.9), "de": model(0.9)}, {"en": model(0.2), "de": model(0.2)})

    assert result.verdict is Verdict.REGRESSION
    assert result.languages["en"].ordering_score.high < 0


def test_identical_model_has_no_clear_difference() -> None:
    result = compare({"en": model(0.4), "de": model(0.6)}, {"en": model(0.4), "de": model(0.6)})

    assert result.verdict is Verdict.NO_CLEAR_DIFFERENCE
    difference = result.macro.ordering_score
    assert (difference.value, difference.low, difference.high) == (0, 0, 0)


def test_one_regressed_language_outweighs_an_overall_improvement() -> None:
    result = compare(
        {"en": model(0.1), "de": model(0.1), "ru": model(0.6)},
        {"en": model(1.0), "de": model(1.0), "ru": model(0.2)},
    )

    assert result.macro.ordering_score.low > 0
    assert result.verdict is Verdict.REGRESSION


def test_fewer_board_hits_alone_are_a_regression() -> None:
    result = compare({"en": model(0.5, hit_every=40)}, {"en": model(0.5, hit_every=2)})

    assert result.languages["en"].ordering_score.high == 0
    assert result.languages["en"].board_hit_rate.high < 0
    assert result.verdict is Verdict.REGRESSION


def test_more_board_hits_alone_are_not_an_improvement() -> None:
    result = compare({"en": model(0.5, hit_every=2)}, {"en": model(0.5, hit_every=40)})

    assert result.languages["en"].board_hit_rate.low > 0
    assert result.verdict is Verdict.NO_CLEAR_DIFFERENCE


def test_same_rows_are_drawn_for_both_models() -> None:
    """A constant gain on every row stays constant in every resample."""
    baseline = [ScoredRow(r.relation, r.score, False) for r in model(0.5)]
    candidate = [ScoredRow(r.relation, r.score, True) for r in model(0.5)]

    difference = compare({"en": baseline}, {"en": candidate}).languages["en"].board_hit_rate

    assert (difference.value, difference.low, difference.high) == (1, 1, 1)


def test_intervals_depend_only_on_the_seed() -> None:
    models = {"en": model(0.3)}, {"en": model(0.35)}

    assert compare(*models, seed=1) == compare(*models, seed=1)
    assert compare(*models, seed=1) != compare(*models, seed=2)


def kpis(**values: float) -> Kpis:
    return Kpis(**{name: 0.5 for name in Kpis.model_fields} | values)


def test_floors_are_inclusive_minimums_and_a_maximum() -> None:
    floors = KpiFloors(min_ordering_score=0.8, min_clear_rate=0.5, max_false_clear_rate=0.1)

    checks = check_floors(kpis(ordering_score=0.79, false_clear_rate=0.1), floors)

    assert checks == [
        FloorCheck(kpi="ordering_score", bound="min", limit=0.8, value=0.79, passed=False),
        FloorCheck(kpi="clear_rate", bound="min", limit=0.5, value=0.5, passed=True),
        FloorCheck(kpi="false_clear_rate", bound="max", limit=0.1, value=0.1, passed=True),
    ]


def test_exceeded_maximum_and_missed_board_hit_rate_fail() -> None:
    floors = KpiFloors(min_board_hit_rate=0.9, max_false_clear_rate=0.4)

    assert [check.passed for check in check_floors(kpis(), floors)] == [False, False]


def test_unset_floors_check_nothing() -> None:
    assert check_floors(kpis(), KpiFloors()) == []


@pytest.mark.parametrize("floors", [{"min_latency": 1}, {"min_clear_rate": 1.5}])
def test_unknown_or_impossible_floors_are_rejected(floors: dict[str, float]) -> None:
    with pytest.raises(ValidationError):
        KpiFloors(**floors)
