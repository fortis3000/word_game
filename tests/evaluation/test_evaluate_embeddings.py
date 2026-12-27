"""Evaluation runs through the CLI and ``run_evaluation``, with fake encoders."""

from collections.abc import Callable
import json
import math
from pathlib import Path
import subprocess
import sys
from types import ModuleType

import pytest
import yaml

from scripts import evaluate_embeddings
from scripts.evaluate_embeddings import main, run_evaluation

REPO_ROOT = Path(__file__).resolve().parents[2]
BASELINE = "org/baseline"
LANGUAGES = ("en", "de")
TOPICS = ("sea", "food", "home")
TARGETS_PER_TOPIC = 4
RELATIONS = ("close", "related", "unrelated", "lookalike", "same_word")

# Scores that a fake model gives to every row of a relation.
GOOD = {"close": 0.8, "related": 0.5, "unrelated": 0.2, "lookalike": 0.1, "same_word": 1.0}
BAD = {"close": 0.2, "related": 0.5, "unrelated": 0.8, "lookalike": 0.7, "same_word": 0.9}
MIXED = {"close": 0.5, "related": 0.5, "unrelated": 0.5, "lookalike": 0.5, "same_word": 1.0}

type Row = tuple[str, str, str, str]


def benchmark_rows(language: str) -> list[Row]:
    """Label one guess per relation for every target; one target needs Markdown escaping."""
    return [
        (f"{language} {topic}*|{i}", f"{language} {topic} {i} {relation}", relation, topic)
        for topic in TOPICS
        for i in range(TARGETS_PER_TOPIC)
        for relation in RELATIONS
    ]


ROWS = {language: benchmark_rows(language) for language in LANGUAGES}
TARGET_AXES = {
    target: axis
    for axis, target in enumerate(dict.fromkeys(r[0] for v in ROWS.values() for r in v))
}
DIMENSION = len(TARGET_AXES) + 1


def fake_encoder(scores: dict[str, dict[str, float]]) -> Callable:
    """Give each target its own axis, and each guess the wanted cosine with its target."""
    vectors = {}
    for language, rows in ROWS.items():
        for target, guess, relation, _ in rows:
            axis = TARGET_AXES[target]
            score = scores[language][relation]
            vectors[target] = [float(i == axis) for i in range(DIMENSION)]
            vectors[guess] = [score * v for v in vectors[target]]
            vectors[guess][-1] = math.sqrt(1 - score**2)
    return lambda batch: [vectors[text] for text in batch]


class Workspace:
    """A temporary configuration with its dictionaries, benchmark and model directories."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.reports = root / "reports"
        self.encoders = {}
        self.loaded: list[tuple[str, int]] = []
        self.config = {
            "data": {"languages": {}},
            "embeddings": {"model_name": BASELINE, "dimension": DIMENSION},
            "embedding_evaluation": {
                "datasets": {},
                "output_dir": str(self.reports),
                "seed": 56,
                "bootstrap_samples": 50,
                "latency_samples": 3,
                "kpi_floors": {},
                "candidates": [],
            },
        }
        for language, rows in ROWS.items():
            dictionary = root / f"dictionary_{language}.csv"
            words = dict.fromkeys(row[0] for row in rows)
            lines = [f"{i},{word}" for i, word in enumerate(words)]
            dictionary.write_bytes("\r\n".join(["id,word", *lines, ""]).encode())
            self.config["data"]["languages"][language] = str(dictionary)

            benchmark = root / f"{language}.csv"
            lines = [",".join(row) for row in rows]
            benchmark.write_text("\n".join(["target,guess,relation,topic", *lines, ""]))
            self.settings["datasets"][language] = str(benchmark)
        self.baseline_path = self._add_encoder("baseline", dict.fromkeys(LANGUAGES, MIXED))

    @property
    def settings(self) -> dict:
        return self.config["embedding_evaluation"]

    def _add_encoder(self, name: str, scores: dict[str, dict[str, float]]) -> str:
        path = self.root / "models" / name
        (path / "weights").mkdir(parents=True)
        (path / "config.json").write_bytes(b"12345")
        (path / "weights" / "model.bin").write_bytes(b"1234567")
        self.encoders[str(path)] = fake_encoder(scores)
        return str(path)

    def add_candidate(self, name: str, scores: dict, german: dict | None = None) -> str:
        """Configure a candidate and return its logical model name."""
        path = self._add_encoder(name, {"en": scores, "de": german or scores})
        entry = {"model_name": f"org/{name}", "model_path": path, "dimension": DIMENSION}
        self.settings["candidates"].append(entry)
        return entry["model_name"]

    def factory(self, model_path: str, dimension: int) -> Callable:
        self.loaded.append((model_path, dimension))
        return self.encoders[model_path]

    def evaluate(self):
        return run_evaluation(self.config, self.factory, baseline_path=self.baseline_path)

    def run_cli(self, *arguments: str) -> int:
        config_path = self.root / "config.yaml"
        config_path.write_text(yaml.safe_dump(self.config), encoding="utf-8")
        defaults = ["--config", str(config_path), "--baseline-path", self.baseline_path]
        return main([*defaults, *arguments], encoder_factory=self.factory)

    def written(self) -> list[Path]:
        return sorted(self.reports.rglob("*")) if self.reports.exists() else []

    def read_report(self) -> tuple[dict, str]:
        json_path, markdown_path = self.written()
        assert (json_path.suffix, markdown_path.suffix) == (".json", ".md")
        assert json_path.stem == markdown_path.stem
        return json.loads(json_path.read_text("utf-8")), markdown_path.read_text("utf-8")


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path)


def test_baseline_only_run_writes_both_reports(workspace: Workspace) -> None:
    assert workspace.run_cli("--fail-on-regression") == 0

    report, markdown = workspace.read_report()
    (model,) = report["models"]
    assert (model["model_name"], model["is_baseline"]) == (BASELINE, True)
    assert model["comparison"] is None
    assert model["floors"] is None
    assert "not configured" in markdown
    assert "No candidates were evaluated." in markdown


def test_candidates_get_a_verdict_and_are_ranked_by_ordering_score(workspace: Workspace) -> None:
    workspace.add_candidate("worse", BAD)
    workspace.add_candidate("better", GOOD)
    workspace.add_candidate("same", MIXED)
    workspace.add_candidate("uneven", GOOD, german=BAD)

    assert workspace.run_cli() == 0

    report, markdown = workspace.read_report()
    verdicts = {
        model["model_name"]: model["comparison"] and model["comparison"]["verdict"]
        for model in report["models"]
    }
    assert verdicts == {
        BASELINE: None,
        "org/worse": "regression",
        "org/better": "improvement",
        "org/same": "no_clear_difference",
        "org/uneven": "regression",
    }
    first_table = [line for line in markdown.split("## ")[0].splitlines() if line.startswith("| `")]
    ranked = [line.split("`")[1] for line in first_table]
    assert ranked[0] == "org/better"
    assert ranked[-1] == "org/worse"
    # Models are loaded one after another, each with its own path and dimension.
    assert len(workspace.loaded) == 5
    assert {dimension for _, dimension in workspace.loaded} == {DIMENSION}


def test_report_holds_the_evidence_behind_the_kpis(workspace: Workspace) -> None:
    workspace.add_candidate("better", GOOD)

    assert workspace.run_cli() == 0

    report, markdown = workspace.read_report()
    assert (report["seed"], report["bootstrap_samples"]) == (56, 50)
    assert (report["match_threshold"], report["too_similar_threshold"]) == (0.6, 0.98)
    assert len(report["datasets"]["en"]["sha256"]) == 64
    assert report["environment"]["libraries"]["pydantic"]

    better = report["models"][1]
    assert better["macro"]["ordering_score"] == 1.0
    assert better["macro"]["clear_rate"] == 1.0
    assert better["macro"]["false_clear_rate"] == 0.0
    # Close rows score 0.8 and the best negative row 0.2, so 0.21 is the lowest perfect value.
    assert better["suggested_threshold"]["threshold"] == 0.21
    assert better["latency"]["samples"] == 3
    assert better["disk_bytes"] == 12

    row = next(row for row in better["rows"]["de"] if row["relation"] == "close")
    assert row["score"] == pytest.approx(0.8)
    assert len(row["board"]) == 4
    assert row["board_hit"] is True

    for language in LANGUAGES:
        section = markdown.split(f"### Worst rows of `org/better` in {language}\n")[1]
        table = section.split("\n#")[0].strip().splitlines()
        assert len(table) == 2 + 10


def test_disk_size_is_unknown_when_the_path_is_not_a_directory(workspace: Workspace) -> None:
    workspace.encoders["org/cached-model"] = workspace.encoders[workspace.baseline_path]
    workspace.baseline_path = "org/cached-model"

    assert workspace.run_cli() == 0

    report, markdown = workspace.read_report()
    assert report["models"][0]["disk_bytes"] is None
    assert "| unknown |" in markdown


def test_every_model_plays_the_same_boards(workspace: Workspace) -> None:
    workspace.add_candidate("better", GOOD)

    baseline, candidate = workspace.evaluate().models

    for language in LANGUAGES:
        boards = [
            [row.board and list(row.board) for row in model.rows[language]]
            for model in (baseline, candidate)
        ]
        assert boards[0] == boards[1]


def test_runs_differ_only_in_time_and_cost(workspace: Workspace) -> None:
    workspace.add_candidate("better", GOOD)
    permitted = {"created_at": True, "environment": True}
    permitted["models"] = {"__all__": {"latency", "load_seconds"}}

    first, second = workspace.evaluate(), workspace.evaluate()

    assert first.model_dump(exclude=permitted) == second.model_dump(exclude=permitted)


def test_reports_contain_no_absolute_path(workspace: Workspace) -> None:
    workspace.add_candidate("better", GOOD)

    assert workspace.run_cli() == 0

    report, markdown = workspace.read_report()
    for content in (json.dumps(report), markdown):
        assert str(workspace.root) not in content
        assert str(REPO_ROOT) not in content
        assert str(Path.home()) not in content


def test_generated_markdown_passes_pymarkdown(workspace: Workspace) -> None:
    workspace.add_candidate("better", GOOD)
    workspace.add_candidate("worse", BAD)
    workspace.settings["kpi_floors"] = {"min_clear_rate": 0.9, "max_false_clear_rate": 0.1}
    Path(workspace.config["data"]["languages"]["en"]).write_text("id,word\n1,other\n")

    assert workspace.run_cli() == 0

    _, markdown_path = workspace.written()
    completed = subprocess.run(
        [sys.executable, "-m", "pymarkdown", "scan", str(markdown_path)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_missing_dictionary_targets_are_reported_but_do_not_fail(workspace: Workspace) -> None:
    dictionary = Path(workspace.config["data"]["languages"]["en"])
    removed = ROWS["en"][0][0]
    dictionary.write_text(dictionary.read_text("utf-8").replace(removed, "other"), "utf-8")

    assert workspace.run_cli() == 0

    report, markdown = workspace.read_report()
    assert report["datasets"]["en"]["missing_targets"] == [removed]
    assert report["datasets"]["de"]["missing_targets"] == []
    assert r"en sea\*\|0" in markdown


@pytest.mark.parametrize(("arguments", "code"), [((), 0), (("--fail-on-regression",), 1)])
def test_regression_fails_the_run_only_on_request(
    workspace: Workspace, arguments: tuple[str, ...], code: int
) -> None:
    workspace.add_candidate("worse", BAD)

    assert workspace.run_cli(*arguments) == code
    assert len(workspace.written()) == 2


@pytest.mark.parametrize(("arguments", "code"), [((), 0), (("--fail-on-regression",), 1)])
def test_baseline_that_misses_a_floor_fails_the_run_only_on_request(
    workspace: Workspace, arguments: tuple[str, ...], code: int
) -> None:
    workspace.settings["kpi_floors"] = {"min_ordering_score": 0.9}

    assert workspace.run_cli(*arguments) == code

    report, markdown = workspace.read_report()
    (check,) = report["models"][0]["floors"]
    assert (check["kpi"], check["passed"]) == ("ordering_score", False)
    assert "missed: `ordering_score`" in markdown


def test_candidate_filter_and_output_directory(workspace: Workspace, tmp_path: Path) -> None:
    workspace.add_candidate("worse", BAD)
    better = workspace.add_candidate("better", GOOD)
    other = tmp_path / "elsewhere"

    assert workspace.run_cli("--candidate", better, "--output-dir", str(other)) == 0

    assert workspace.written() == []
    report = json.loads(next(other.glob("*.json")).read_text("utf-8"))
    assert [model["model_name"] for model in report["models"]] == [BASELINE, better]


def _set(section: str, key: str, value: object) -> Callable[[Workspace], None]:
    return lambda workspace: workspace.config[section].__setitem__(key, value)


def _break_benchmark(workspace: Workspace) -> None:
    Path(workspace.settings["datasets"]["en"]).write_text("target,guess\n")


def _candidate_named(name: str) -> Callable[[Workspace], None]:
    entry = {"model_name": name, "model_path": "models/x", "dimension": 8}
    return _set("embedding_evaluation", "candidates", [entry])


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(_break_benchmark, id="malformed-benchmark"),
        pytest.param(lambda w: w.config.pop("embedding_evaluation"), id="missing-section"),
        pytest.param(_set("embedding_evaluation", "typo", 1), id="unknown-setting"),
        pytest.param(_set("embedding_evaluation", "kpi_floors", {"min": 1}), id="unknown-floor"),
        pytest.param(_set("embedding_evaluation", "bootstrap_samples", 0), id="no-samples"),
        pytest.param(lambda w: w.settings["datasets"].pop("de"), id="language-not-covered"),
        pytest.param(_set("embeddings", "dimension", 0), id="invalid-baseline"),
        pytest.param(_candidate_named(BASELINE), id="repeated-model-name"),
        pytest.param(_candidate_named("/home/me/model"), id="absolute-path-as-name"),
        pytest.param(lambda w: w.encoders.clear(), id="model-does-not-load"),
    ],
)
def test_invalid_input_exits_with_2_and_leaves_no_report(
    workspace: Workspace, damage: Callable[[Workspace], None]
) -> None:
    damage(workspace)

    assert workspace.run_cli() == 2
    assert workspace.written() == []


def test_unknown_candidate_filter_exits_with_2(workspace: Workspace) -> None:
    assert workspace.run_cli("--candidate", "org/absent") == 2
    assert workspace.written() == []


@pytest.mark.parametrize(
    "transform",
    [
        pytest.param(lambda vectors: [v[:-1] for v in vectors], id="wrong-dimension"),
        pytest.param(lambda vectors: [[x * 1.01 for x in v] for v in vectors], id="non-unit"),
        pytest.param(lambda vectors: [[math.nan, *v[1:]] for v in vectors], id="nan"),
        pytest.param(lambda vectors: [[math.inf, *v[1:]] for v in vectors], id="infinite"),
        pytest.param(lambda vectors: vectors[1:], id="missing-vector"),
    ],
)
def test_vectors_that_break_the_encoder_contract_fail_the_run(
    workspace: Workspace, transform: Callable
) -> None:
    """A broken candidate also discards the finished baseline."""
    workspace.add_candidate("broken", GOOD)
    path = workspace.settings["candidates"][0]["model_path"]
    encode = workspace.encoders[path]
    workspace.encoders[path] = lambda batch: transform(encode(batch))

    assert workspace.run_cli() == 2
    assert workspace.written() == []


def test_failed_write_leaves_no_partial_report(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_file = Path.open

    def fail_on_markdown(self: Path, *args, **kwargs):
        if self.suffix == ".md":
            raise OSError("disk full")
        return open_file(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_on_markdown)

    assert workspace.run_cli() == 2
    assert workspace.written() == []


def test_default_encoder_is_the_production_one_at_model_path(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without an injected factory the CLI uses the shared builder and MODEL_PATH."""
    config_path = workspace.root / "config.yaml"
    config_path.write_text(yaml.safe_dump(workspace.config), encoding="utf-8")
    monkeypatch.setitem(sys.modules, "sentence_transformers", ModuleType("sentence_transformers"))
    monkeypatch.setattr(
        evaluate_embeddings, "build_sentence_transformer_encoder", workspace.factory
    )
    monkeypatch.setenv("MODEL_PATH", workspace.baseline_path)

    assert main(["--config", str(config_path)]) == 0
    assert workspace.loaded == [(workspace.baseline_path, DIMENSION)]


def test_importing_the_evaluation_does_not_load_ml_libraries() -> None:
    code = (
        "import sys\n"
        "import scripts.evaluate_embeddings, src.evaluation.report, src.evaluation.compare\n"
        "print(sorted({'torch', 'numpy', 'sentence_transformers'} & sys.modules.keys()))"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True, check=True
    )
    assert completed.stdout.strip() == "[]"
