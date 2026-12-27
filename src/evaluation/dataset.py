"""Embedding Benchmark rows: loading, strict validation and reproducible boards."""

import csv
from dataclasses import dataclass
from enum import StrEnum
import hashlib
import io
from pathlib import Path
import random

HEADER = ["target", "guess", "relation", "topic"]
MIN_GUESS_LETTERS = 3
DISTRACTORS_PER_BOARD = 4


class DatasetError(ValueError):
    """The benchmark file cannot be used for an evaluation."""


class Relation(StrEnum):
    """How a Guess relates to its Target Word."""

    CLOSE = "close"
    RELATED = "related"
    UNRELATED = "unrelated"
    LOOKALIKE = "lookalike"
    SAME_WORD = "same_word"


BOARD_RELATIONS = frozenset({Relation.CLOSE, Relation.RELATED})
MATCH_RELATIONS = BOARD_RELATIONS | {Relation.SAME_WORD}


@dataclass(frozen=True, slots=True)
class BenchmarkRow:
    """One labeled (Target Word, Guess) pair."""

    target: str
    guess: str
    relation: Relation
    topic: str


@dataclass(frozen=True, slots=True)
class BenchmarkDataset:
    """The validated benchmark of one language."""

    language: str
    sha256: str
    rows: tuple[BenchmarkRow, ...]

    def missing_targets(self, dictionary_words: set[str]) -> list[str]:
        """Return the targets that are not exact Dictionary strings, in file order."""
        targets = dict.fromkeys(row.target for row in self.rows)
        return [target for target in targets if target not in dictionary_words]


def _parse_row(fields: list[str]) -> BenchmarkRow:
    """Validate the fields of one line on their own."""
    if len(fields) != len(HEADER):
        raise ValueError(f"expected {len(HEADER)} fields, got {len(fields)}")
    for name, value in zip(HEADER, fields):
        if not value.strip():
            raise ValueError(f"empty {name}")

    target, guess, relation, topic = fields
    if relation not in list(Relation):
        raise ValueError(f"unknown relation '{relation}'")
    if guess != guess.strip().lower():
        raise ValueError(f"guess '{guess}' is not trimmed and lowercased")
    if sum(char.isalpha() for char in guess) < MIN_GUESS_LETTERS:
        raise ValueError(f"guess '{guess}' must have more than 2 letters")
    return BenchmarkRow(target, guess, Relation(relation), topic)


def load_dataset(path: str | Path, language: str) -> BenchmarkDataset:
    """Load one benchmark CSV, or raise DatasetError naming the file and line."""
    file_path = Path(path)
    try:
        raw = file_path.read_bytes()
    except OSError as exc:
        raise DatasetError(f"{file_path}: cannot read the benchmark ({exc.strerror})") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        line = raw[: exc.start].count(b"\n") + 1
        raise DatasetError(f"{file_path}:{line}: not valid UTF-8") from exc

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    rows: list[BenchmarkRow] = []
    pairs: set[tuple[str, str]] = set()
    topics: dict[str, str] = {}
    try:
        if next(reader, None) != HEADER:
            raise ValueError(f"the header must be '{','.join(HEADER)}'")
        for fields in reader:
            row = _parse_row(fields)
            if (row.target, row.guess) in pairs:
                raise ValueError(f"duplicate pair '{row.target}' / '{row.guess}'")
            topic = topics.setdefault(row.target, row.topic)
            if topic != row.topic:
                raise ValueError(
                    f"'{row.target}' has conflicting topic '{row.topic}', expected '{topic}'"
                )
            pairs.add((row.target, row.guess))
            rows.append(row)
    except csv.Error as exc:
        raise DatasetError(f"{file_path}:{reader.line_num}: malformed CSV ({exc})") from exc
    except ValueError as exc:
        raise DatasetError(f"{file_path}:{max(reader.line_num, 1)}: {exc}") from exc

    # Every KPI needs at least one row to be defined.
    absent = [relation.value for relation in Relation if relation not in {r.relation for r in rows}]
    if absent:
        raise DatasetError(f"{file_path}: no rows labeled {', '.join(absent)}")
    return BenchmarkDataset(language, hashlib.sha256(raw).hexdigest(), tuple(rows))


def build_boards(dataset: BenchmarkDataset, seed: int) -> dict[tuple[str, str], tuple[str, ...]]:
    """Draw the other Target Words of the board for every close and related row.

    They come from other topics and are never labeled as a match for the guess.
    """
    rng = random.Random(f"{seed}:boards:{dataset.language}")
    topics = {row.target: row.topic for row in dataset.rows}
    matches: dict[str, set[str]] = {}
    for row in dataset.rows:
        if row.relation in MATCH_RELATIONS:
            matches.setdefault(row.guess, set()).add(row.target)

    boards: dict[tuple[str, str], tuple[str, ...]] = {}
    for row in dataset.rows:
        if row.relation not in BOARD_RELATIONS:
            continue
        eligible = [
            target
            for target, topic in topics.items()
            if topic != row.topic and target not in matches[row.guess]
        ]
        if len(eligible) < DISTRACTORS_PER_BOARD:
            raise DatasetError(
                f"{dataset.language}: not enough targets from other topics to build a board "
                f"for '{row.target}' / '{row.guess}'"
            )
        boards[row.target, row.guess] = tuple(rng.sample(eligible, DISTRACTORS_PER_BOARD))
    return boards
