"""Pure KPI functions over Similarity Scores (standard library only)."""

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
import math
from statistics import fmean

from pydantic import BaseModel

from src.evaluation.dataset import BOARD_RELATIONS, Relation
from src.game.rules import SIMILARITY_THRESHOLD, TOO_SIMILAR_THRESHOLD

NEGATIVE_RELATIONS = frozenset({Relation.UNRELATED, Relation.LOOKALIKE})


@dataclass(frozen=True, slots=True)
class ScoredRow:
    """The result of one benchmark row; ``board_hit`` is None for rows without a board."""

    relation: Relation
    score: float
    board_hit: bool | None = None


class Kpis(BaseModel):
    """Score-based KPIs of one language, or their mean over languages (macro)."""

    ordering_score: float
    board_hit_rate: float
    clear_rate: float
    false_clear_rate: float
    lookalike_false_clear_rate: float
    related_clear_rate: float
    too_similar_error_rate: float
    same_word_rejection_rate: float


class ThresholdSuggestion(BaseModel):
    """The match threshold that would suit this model best on the benchmark."""

    threshold: float
    balanced_accuracy: float
    balanced_accuracy_at_match_threshold: float


def _wins(score: float, ordered: Sequence[float]) -> float:
    """Count the values in a sorted sequence that ``score`` beats; ties count 0.5."""
    return (bisect_left(ordered, score) + bisect_right(ordered, score)) / 2


def roc_auc(higher: Sequence[float], lower: Sequence[float]) -> float:
    """Return how often a value of ``higher`` exceeds one of ``lower``; ties count 0.5."""
    ordered = sorted(lower)
    return sum(_wins(score, ordered) for score in higher) / (len(higher) * len(ordered))


def ordering_score(
    close: Sequence[float], related: Sequence[float], negative: Sequence[float]
) -> float:
    """Mean ROC-AUC of close over related and of related over negative."""
    return (roc_auc(close, related) + roc_auc(related, negative)) / 2


def _scores(rows: Iterable[ScoredRow], relations: Iterable[Relation]) -> list[float]:
    wanted = frozenset(relations)
    return [row.score for row in rows if row.relation in wanted]


def _share(scores: Sequence[float], condition: Callable[[float], bool]) -> Fraction:
    return Fraction(sum(1 for score in scores if condition(score)), len(scores))


def _clears(score: float, threshold: float = SIMILARITY_THRESHOLD) -> bool:
    return threshold <= score <= TOO_SIMILAR_THRESHOLD


def _is_too_similar(score: float) -> bool:
    return score > TOO_SIMILAR_THRESHOLD


def _reaches_match_threshold(score: float) -> bool:
    return score >= SIMILARITY_THRESHOLD


def compute_kpis(rows: Sequence[ScoredRow]) -> Kpis:
    """Compute the KPIs of one language; every relation must be present."""
    close = _scores(rows, {Relation.CLOSE})
    related = _scores(rows, {Relation.RELATED})
    negative = _scores(rows, NEGATIVE_RELATIONS)
    lookalike = _scores(rows, {Relation.LOOKALIKE})
    same_word = _scores(rows, {Relation.SAME_WORD})
    hits = [row.board_hit for row in rows if row.relation in BOARD_RELATIONS]
    return Kpis(
        ordering_score=ordering_score(close, related, negative),
        board_hit_rate=sum(map(bool, hits)) / len(hits),
        clear_rate=float(_share(close, _clears)),
        false_clear_rate=float(_share(negative, _reaches_match_threshold)),
        lookalike_false_clear_rate=float(_share(lookalike, _reaches_match_threshold)),
        related_clear_rate=float(_share(related, _clears)),
        too_similar_error_rate=float(_share(close + related, _is_too_similar)),
        same_word_rejection_rate=float(_share(same_word, _is_too_similar)),
    )


def macro_kpis(per_language: Sequence[Kpis]) -> Kpis:
    """Unweighted mean of every KPI over languages."""
    return Kpis(
        **{name: fmean(getattr(kpis, name) for kpis in per_language) for name in Kpis.model_fields}
    )


def balanced_accuracy(languages: Sequence[Sequence[ScoredRow]], threshold: float) -> Fraction:
    """Macro mean of ``(Clear Rate + 1 - False Clear Rate) / 2`` at a threshold.

    Exact fractions keep mathematically equal thresholds equal, so ties are resolved reliably.
    """
    total = Fraction(0)
    for rows in languages:
        clear_rate = _share(_scores(rows, {Relation.CLOSE}), lambda s: _clears(s, threshold))
        false_clears = _share(_scores(rows, NEGATIVE_RELATIONS), lambda s: s >= threshold)
        total += (clear_rate + 1 - false_clears) / 2
    return total / len(languages)


def suggest_threshold(languages: Sequence[Sequence[ScoredRow]]) -> ThresholdSuggestion:
    """Find the lowest threshold with the best macro balanced accuracy."""
    candidates = [step / 100 for step in range(round(TOO_SIMILAR_THRESHOLD * 100) + 1)]
    accuracies = [balanced_accuracy(languages, threshold) for threshold in candidates]
    best = max(accuracies)
    return ThresholdSuggestion(
        threshold=candidates[accuracies.index(best)],
        balanced_accuracy=float(best),
        balanced_accuracy_at_match_threshold=float(
            balanced_accuracy(languages, SIMILARITY_THRESHOLD)
        ),
    )


def percentile(values: Sequence[float], quantile: float) -> float:
    """Return a quantile between 0 and 1, interpolating linearly between ranks."""
    ordered = sorted(values)
    position = quantile * (len(ordered) - 1)
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def lost_comparisons(rows: Sequence[ScoredRow]) -> list[float]:
    """Return, per row, the share of its Ordering Score comparisons that it loses.

    ``related`` rows take part in both comparisons, so theirs is the mean of the two shares.
    ``same_word`` rows take part in none and get 0.
    """
    close = sorted(_scores(rows, {Relation.CLOSE}))
    related = sorted(_scores(rows, {Relation.RELATED}))
    negative = sorted(_scores(rows, NEGATIVE_RELATIONS))

    def above(score: float, ordered: Sequence[float]) -> float:
        return _wins(score, ordered) / len(ordered)

    def lost(row: ScoredRow) -> float:
        if row.relation is Relation.CLOSE:
            return 1 - above(row.score, related)
        if row.relation is Relation.RELATED:
            return (above(row.score, close) + 1 - above(row.score, negative)) / 2
        if row.relation in NEGATIVE_RELATIONS:
            return above(row.score, related)
        return 0.0

    return [lost(row) for row in rows]
