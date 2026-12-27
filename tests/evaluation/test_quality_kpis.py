"""KPI values checked against hand-computed examples."""

import pytest

from src.evaluation.dataset import Relation
from src.evaluation.kpis import (
    ScoredRow,
    balanced_accuracy,
    compute_kpis,
    lost_comparisons,
    macro_kpis,
    percentile,
    suggest_threshold,
)


def scored(
    close=(0.8,), related=(0.5,), unrelated=(0.2,), lookalike=(0.1,), same_word=(1.0,), hits=None
) -> list[ScoredRow]:
    """Build rows from plain scores; ``hits`` are the board results of close, then related."""
    board_hits = iter(hits if hits is not None else [True] * (len(close) + len(related)))
    rows = [ScoredRow(Relation.CLOSE, score, next(board_hits)) for score in close]
    rows += [ScoredRow(Relation.RELATED, score, next(board_hits)) for score in related]
    rows += [ScoredRow(Relation.UNRELATED, score) for score in unrelated]
    rows += [ScoredRow(Relation.LOOKALIKE, score) for score in lookalike]
    rows += [ScoredRow(Relation.SAME_WORD, score) for score in same_word]
    return rows


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        pytest.param(scored(), 1.0, id="perfect"),
        pytest.param(scored((0.1,), (0.5,), (0.8,), (0.9,)), 0.0, id="reversed"),
        pytest.param(scored((0.5,), (0.5,), (0.5,), (0.5,)), 0.5, id="all-tied"),
        # close over related: 0.9 beats both, 0.5 ties one and beats one -> 3.5 / 4
        # related over negative: 0.5 beats 0.3 and loses to 0.6, 0.3 ties and loses -> 1.5 / 4
        pytest.param(scored((0.9, 0.5), (0.5, 0.3), (0.3,), (0.6,)), 0.625, id="mixed"),
        # The size of the classes must not matter: 1.0 and 0 / 3
        pytest.param(scored((0.9,), (0.1,), (0.2, 0.3), (0.4,)), 0.5, id="unequal-sizes"),
    ],
)
def test_ordering_score(rows: list[ScoredRow], expected: float) -> None:
    assert compute_kpis(rows).ordering_score == pytest.approx(expected)


def test_rates_include_and_exclude_the_exact_thresholds() -> None:
    kpis = compute_kpis(
        scored(
            close=(0.6, 0.98, 0.5999, 0.9801),
            related=(0.6, 0.98, 0.99, 0.2, 0.1),
            unrelated=(0.6, 0.5999, 0.1),
            lookalike=(0.99, 0.2),
            same_word=(0.98, 0.9801, 1.0, 0.5),
            hits=[True, True, False, True, True, False, False, True, True],
        )
    )

    assert kpis.clear_rate == pytest.approx(2 / 4)
    assert kpis.related_clear_rate == pytest.approx(2 / 5)
    assert kpis.false_clear_rate == pytest.approx(2 / 5)
    assert kpis.lookalike_false_clear_rate == pytest.approx(1 / 2)
    assert kpis.too_similar_error_rate == pytest.approx(2 / 9)
    assert kpis.same_word_rejection_rate == pytest.approx(2 / 4)
    assert kpis.board_hit_rate == pytest.approx(6 / 9)


def test_macro_is_the_unweighted_mean_over_languages() -> None:
    small = compute_kpis(scored(close=(0.7,)))
    large = compute_kpis(scored(close=(0.1, 0.2, 0.3, 0.7), related=(0.05,)))

    macro = macro_kpis([small, large])

    assert macro.clear_rate == pytest.approx((1.0 + 0.25) / 2)


def test_balanced_accuracy_at_a_threshold() -> None:
    rows = scored(close=(0.7, 0.5), unrelated=(0.65, 0.2), lookalike=(0.1, 0.0))
    # Clear Rate 1/2, False Clear Rate 1/4
    assert float(balanced_accuracy([rows], 0.6)) == pytest.approx(0.625)


def test_suggested_threshold_is_the_lowest_of_the_best() -> None:
    # Every threshold in (0.30, 0.42] separates both languages perfectly.
    english = scored(close=(0.42, 0.9), unrelated=(0.1,), lookalike=(0.3,))
    german = scored(close=(0.5, 0.8), unrelated=(0.25,), lookalike=(0.2,))

    suggestion = suggest_threshold([english, german])

    assert suggestion.threshold == 0.31
    assert suggestion.balanced_accuracy == 1.0
    # At 0.6 each language clears one of two close rows and no negative row.
    assert suggestion.balanced_accuracy_at_match_threshold == pytest.approx(0.75)


def test_suggested_threshold_stays_within_zero_and_the_too_similar_limit() -> None:
    bottom = suggest_threshold([scored(close=(0.0,), unrelated=(-0.5,), lookalike=(-0.1,))])
    assert bottom.threshold == 0.0
    top = suggest_threshold([scored(close=(0.98,), unrelated=(0.975,), lookalike=(0.971,))])
    assert top.threshold == 0.98


@pytest.mark.parametrize(
    ("values", "quantile", "expected"),
    [
        ([7.0], 0.95, 7.0),
        ([3.0, 1.0, 2.0], 0.5, 2.0),
        ([1.0, 2.0, 3.0, 4.0], 0.5, 2.5),
        ([float(v) for v in range(101)], 0.95, 95.0),
        ([0.0, 10.0], 0.025, 0.25),
    ],
)
def test_percentile_interpolates_between_ranks(
    values: list[float], quantile: float, expected: float
) -> None:
    assert percentile(values, quantile) == pytest.approx(expected)


def test_lost_comparisons_point_at_the_rows_that_break_the_ordering() -> None:
    rows = scored(close=(0.9, 0.3), related=(0.5, 0.3), unrelated=(0.4,), lookalike=(0.1,))

    lost = lost_comparisons(rows)

    # close 0.9 beats both related rows; close 0.3 loses one and ties one.
    # related 0.5 loses to 1 of 2 close rows and 0 of 2 negatives; related 0.3 ties one close row,
    # and loses to 1 of 2 negatives. Negative 0.4 beats one of two related rows, 0.1 none.
    assert lost == pytest.approx([0.0, 0.75, 0.25, 0.375, 0.5, 0.0, 0.0])
