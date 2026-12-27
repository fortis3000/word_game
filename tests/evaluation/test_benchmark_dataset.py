"""Loading, validation and board construction of the Embedding Benchmark."""

import hashlib
from pathlib import Path

import pytest

from src.evaluation.dataset import DatasetError, Relation, build_boards, load_dataset

HEADER = "target,guess,relation,topic\n"
VALID_ROWS = (
    "Die Zeit,dauer,close,time\n"
    "Die Zeit,uhr,related,time\n"
    "Die Zeit,banane,unrelated,time\n"
    "Die Zeit,seit,lookalike,time\n"
    "Die Zeit,zeit,same_word,time\n"
)


def _write(tmp_path: Path, content: str | bytes) -> Path:
    path = tmp_path / "de.csv"
    path.write_bytes(content.encode("utf-8") if isinstance(content, str) else content)
    return path


def test_valid_file_is_loaded_in_order_with_its_digest(tmp_path: Path) -> None:
    path = _write(tmp_path, HEADER + VALID_ROWS)

    dataset = load_dataset(path, "de")

    assert dataset.language == "de"
    assert dataset.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert [row.guess for row in dataset.rows] == ["dauer", "uhr", "banane", "seit", "zeit"]
    assert [row.relation for row in dataset.rows] == list(Relation)
    assert {(row.target, row.topic) for row in dataset.rows} == {("Die Zeit", "time")}


@pytest.mark.parametrize(
    ("content", "line", "message"),
    [
        pytest.param("", 1, "header", id="empty-file"),
        pytest.param("target,guess,relation\n", 1, "header", id="missing-column"),
        pytest.param("\ufeff" + HEADER + VALID_ROWS, 1, "header", id="byte-order-mark"),
        pytest.param(HEADER + "Die Zeit,dauer,synonym,time\n", 2, "synonym", id="unknown-label"),
        pytest.param(HEADER + VALID_ROWS + ",uhr,close,time\n", 7, "target", id="empty-target"),
        pytest.param(HEADER + "Die Zeit, ,close,time\n", 2, "guess", id="blank-guess"),
        pytest.param(HEADER + "Die Zeit,dauer,,time\n", 2, "relation", id="empty-relation"),
        pytest.param(HEADER + "Die Zeit,dauer,close,\n", 2, "topic", id="empty-topic"),
        pytest.param(HEADER + "Die Zeit,dauer,close\n", 2, "4 fields", id="too-few-fields"),
        pytest.param(HEADER + "Die Zeit,a,close,time,x\n", 2, "4 fields", id="too-many-fields"),
        pytest.param(HEADER + "\n" + VALID_ROWS, 2, "4 fields", id="blank-line"),
        pytest.param(HEADER + VALID_ROWS + "Die Zeit,uhr,close,time\n", 7, "uplicate", id="pair"),
        pytest.param(HEADER + "Die Zeit,Dauer,close,time\n", 2, "Dauer", id="uppercase-guess"),
        pytest.param(HEADER + "Die Zeit,dauer ,close,time\n", 2, "dauer ", id="padded-guess"),
        pytest.param(HEADER + "Die Zeit,ab,close,time\n", 2, "2 letters", id="short-guess"),
        pytest.param(HEADER + VALID_ROWS + "Die Zeit,ära,close,era\n", 7, "topic", id="topics"),
        pytest.param(HEADER + 'Die Zeit,"dauer,close,time\n', 2, "CSV", id="unclosed-quote"),
        pytest.param((HEADER + "Die Zeit,").encode() + b"\xff\n", 2, "UTF-8", id="encoding"),
    ],
)
def test_malformed_input_is_reported_with_file_and_line(
    tmp_path: Path, content: str | bytes, line: int, message: str
) -> None:
    path = _write(tmp_path, content)

    with pytest.raises(DatasetError) as error:
        load_dataset(path, "de")

    assert f"{path}:{line}: " in str(error.value)
    assert message in str(error.value)


def test_every_relation_is_required(tmp_path: Path) -> None:
    rows = "".join(line for line in VALID_ROWS.splitlines(True) if "lookalike" not in line)
    path = _write(tmp_path, HEADER + rows)

    with pytest.raises(DatasetError, match="lookalike"):
        load_dataset(path, "de")


def test_missing_file_is_a_dataset_error(tmp_path: Path) -> None:
    with pytest.raises(DatasetError, match="absent.csv"):
        load_dataset(tmp_path / "absent.csv", "en")


def _board_dataset(tmp_path: Path):
    rows = [f"{topic}{i},guess{topic}{i},close,{topic}" for topic in "abc" for i in range(5)]
    rows += [
        "a0,shared,related,a",
        "b0,shared,close,b",
        "b1,shared,related,b",
        "c0,shared,same_word,c",
        "c1,shared,unrelated,c",
        "c2,shape,lookalike,c",
    ]
    return load_dataset(_write(tmp_path, HEADER + "\n".join(rows) + "\n"), "de")


def test_boards_avoid_the_topic_and_every_labeled_match(tmp_path: Path) -> None:
    dataset = _board_dataset(tmp_path)
    topics = {row.target: row.topic for row in dataset.rows}
    seen_for_shared: set[str] = set()

    for seed in range(50):
        boards = build_boards(dataset, seed)
        played = {
            (row.target, row.guess)
            for row in dataset.rows
            if row.relation in (Relation.CLOSE, Relation.RELATED)
        }
        assert boards.keys() == played
        for (target, _), distractors in boards.items():
            assert len(set(distractors)) == 4
            assert topics[target] not in {topics[word] for word in distractors}
        seen_for_shared.update(boards["a0", "shared"])

    assert not seen_for_shared & {"b0", "b1", "c0"}
    # A pair labeled as no match is a fair distractor.
    assert "c1" in seen_for_shared


def test_boards_depend_only_on_the_seed(tmp_path: Path) -> None:
    dataset = _board_dataset(tmp_path)

    assert build_boards(dataset, 56) == build_boards(dataset, 56)
    assert build_boards(dataset, 56) != build_boards(dataset, 57)


def test_board_without_enough_distractors_is_a_dataset_error(tmp_path: Path) -> None:
    dataset = load_dataset(_write(tmp_path, HEADER + VALID_ROWS), "de")

    with pytest.raises(DatasetError, match="Die Zeit"):
        build_boards(dataset, 56)
