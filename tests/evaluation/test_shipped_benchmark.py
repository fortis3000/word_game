"""The Embedding Benchmark files in Git meet the rules of the benchmark."""

from collections import Counter
from pathlib import Path
import unicodedata

import pytest

from src.data.loader import load_config, load_words
from src.evaluation.dataset import BenchmarkDataset, Relation, build_boards, load_dataset

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG = load_config(REPO_ROOT / "configs/config.yaml")
DICTIONARIES = CONFIG["data"]["languages"]
MINIMUM_ROWS = {
    Relation.CLOSE: 60,
    Relation.RELATED: 60,
    Relation.UNRELATED: 50,
    Relation.LOOKALIKE: 30,
    Relation.SAME_WORD: 15,
}
MINIMUM_TOPICS = 8


def _load(language: str) -> BenchmarkDataset:
    path = CONFIG["embedding_evaluation"]["datasets"][language]
    assert path == f"benchmarks/embedding_quality/{language}.csv"
    return load_dataset(REPO_ROOT / path, language)


def _bare_word(target: str, language: str) -> str:
    """Lowercase a target and drop the German article."""
    word = target.lower()
    if language != "de":
        return word
    article, _, noun = word.partition(" ")
    return noun if article in {"der", "die", "das"} else word


@pytest.mark.parametrize("language", DICTIONARIES)
def test_benchmark_is_valid_and_large_enough(language: str) -> None:
    dataset = _load(language)

    counts = Counter(row.relation for row in dataset.rows)
    too_small = {name: counts[name] for name, low in MINIMUM_ROWS.items() if counts[name] < low}
    assert not too_small
    assert len({row.topic for row in dataset.rows}) >= MINIMUM_TOPICS
    assert build_boards(dataset, CONFIG["embedding_evaluation"]["seed"])


@pytest.mark.parametrize("language", DICTIONARIES)
def test_same_word_label_marks_exactly_the_target_itself(language: str) -> None:
    mislabeled = [
        (row.target, row.guess, row.relation.value)
        for row in _load(language).rows
        if (row.guess == _bare_word(row.target, language)) != (row.relation is Relation.SAME_WORD)
    ]
    assert not mislabeled


@pytest.mark.parametrize("language", DICTIONARIES)
def test_text_uses_composed_characters(language: str) -> None:
    """A decomposed letter looks the same but is a different string for the model."""
    texts = [text for row in _load(language).rows for text in (row.target, row.guess)]
    assert [text for text in texts if not unicodedata.is_normalized("NFC", text)] == []


@pytest.mark.skipif(
    not (REPO_ROOT / "data/dicts").is_dir(), reason="data/dicts/ is not in Git, so not in CI"
)
@pytest.mark.parametrize("language", DICTIONARIES)
def test_every_target_is_an_exact_dictionary_word(language: str) -> None:
    words = set(load_words(REPO_ROOT / DICTIONARIES[language]).values())
    assert _load(language).missing_targets(words) == []
