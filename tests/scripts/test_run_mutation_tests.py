import json
import subprocess
from pathlib import Path

import pytest

from scripts import run_mutation_tests as runner


def mutant(test_outcome="killed", worker_outcome="normal", output="", line=7):
    item = {
        "job_id": "1",
        "mutations": [{"module_path": "src/game/main.py", "start_pos": [line, 0]}],
    }
    result = {
        "worker_outcome": worker_outcome,
        "test_outcome": test_outcome,
        "output": output,
        "diff": "-    x > 0\n+    x >= 0",
    }
    return [item, result]


def pending():
    item, _ = mutant()
    return [item, None]


class FakeTool:
    """Stands in for ``subprocess.run``: the import check and the Cosmic Ray commands."""

    def __init__(self, mutants=(), failing_step=None, raising_step=None):
        self.mutants = mutants
        self.failing_step = failing_step
        self.raising_step = raising_step
        self.steps = []
        self.copy = None

    def __call__(self, command, cwd, **kwargs):
        step = "import" if command[1] == "-c" else command[3]
        self.steps.append(step)
        self.copy = Path(cwd)
        assert (self.copy / "src" / "game" / "main.py").is_file()
        if step == self.raising_step:
            raise KeyboardInterrupt
        stdout = "\n".join(json.dumps(m) for m in self.mutants) if step == "dump" else ""
        return subprocess.CompletedProcess(command, int(step == self.failing_step), stdout=stdout)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    for name, text in {
        "src/game/main.py": "x = 1\n",
        "tests/test_x.py": "",
        "scripts/s.py": "",
        "configs/mutation.toml": '[cosmic-ray]\nmodule-path = ["src/game/main.py"]\n',
        "pyproject.toml": "",
        ".env": "SECRET=1",
        "data/big.csv": "",
    }.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def run(source, tool, monkeypatch, *args):
    monkeypatch.setattr(runner.subprocess, "run", tool)
    return runner.main(list(args), root=source)


@pytest.mark.parametrize(("floor", "exit_code"), [("50", 0), ("51", 1)])
def test_exit_code_compares_the_score_with_the_floor(source, monkeypatch, capsys, floor, exit_code):
    tool = FakeTool([mutant("killed"), mutant("survived", line=42)])

    assert run(source, tool, monkeypatch, "--fail-under", floor) == exit_code

    out = capsys.readouterr().out
    assert "Killed: 1  Survived: 1  Total: 2" in out
    assert f"Score: 50.00%  Floor: {floor}" in out
    assert "src/game/main.py:42" in out
    assert "+    x >= 0" in out


def test_a_timed_out_mutant_counts_as_killed(source, monkeypatch, capsys):
    tool = FakeTool([mutant("killed", output="timeout")])

    assert run(source, tool, monkeypatch, "--fail-under", "100") == 0
    assert "Score: 100.00%" in capsys.readouterr().out


@pytest.mark.parametrize(
    "mutants",
    [
        [],
        [mutant(), pending()],
        [mutant(), mutant("incompetent")],
        [mutant(), mutant(worker_outcome="exception")],
        [mutant(), mutant(worker_outcome="abnormal")],
    ],
    ids=["zero-mutants", "missing-result", "incompetent", "exception", "abnormal"],
)
def test_an_invalid_run_exits_2_without_a_score(source, monkeypatch, capsys, mutants):
    assert run(source, FakeTool(mutants), monkeypatch, "--fail-under", "0") == 2
    assert "Score:" not in capsys.readouterr().out


def test_a_failing_baseline_stops_before_any_mutant(source, monkeypatch):
    tool = FakeTool([mutant()], failing_step="baseline")

    assert run(source, tool, monkeypatch) == 2
    assert tool.steps == ["import", "baseline"]


@pytest.mark.parametrize("step", ["import", "init", "exec", "dump"])
def test_a_failing_tool_step_is_an_invalid_run(source, monkeypatch, step):
    assert run(source, FakeTool([mutant()], failing_step=step), monkeypatch) == 2


def test_the_copy_leaves_out_secrets_and_data(source, monkeypatch):
    seen = []

    class Inspecting(FakeTool):
        def __call__(self, command, cwd, **kwargs):
            seen.extend(snapshot(Path(cwd)))
            return super().__call__(command, cwd, **kwargs)

    run(source, Inspecting([mutant()]), monkeypatch)

    assert Path("configs/mutation.toml") in seen
    assert Path(".env") not in seen
    assert Path("data/big.csv") not in seen


def test_an_interrupted_run_leaves_the_source_alone_and_removes_the_copy(source, monkeypatch):
    before = snapshot(source)
    tool = FakeTool(raising_step="exec")

    assert run(source, tool, monkeypatch) == 2

    assert snapshot(source) == before
    assert not tool.copy.exists()


def test_an_unexpected_error_exits_2_and_removes_the_copy(source, monkeypatch, capsys):
    before = snapshot(source)
    copies = []

    def broken(command, cwd, **kwargs):
        copies.append(Path(cwd))
        raise OSError("no interpreter")

    monkeypatch.setattr(runner.subprocess, "run", broken)

    assert runner.main([], root=source) == 2

    assert "no interpreter" in capsys.readouterr().err
    assert snapshot(source) == before
    assert not copies[0].exists()
