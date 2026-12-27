"""Run mutation testing on a temporary copy of the working tree.

Targets, test command and timeout are in ``configs/mutation.toml``. Exit codes:
0 score at or above the floor, 1 below it, 2 baseline failure or invalid run.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import traceback
from pathlib import Path

# Minimum mutation score in percent. Do not lower it without human approval.
FAIL_UNDER = 86

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path("configs/mutation.toml")
COPIED = ("src", "tests", "scripts", "configs", "pyproject.toml")

# Every mutant would seem to survive if the tests imported the targets from elsewhere.
IMPORT_CHECK = """
import importlib, pathlib, sys
for name in sys.argv[1:]:
    path = pathlib.Path(importlib.import_module(name).__file__).resolve()
    if not path.is_relative_to(pathlib.Path.cwd().resolve()):
        sys.exit(f"{name} resolves outside the temporary copy: {path}")
"""


class InvalidRun(Exception):
    """The run cannot produce a score."""


def copy_tree(source: Path, destination: Path) -> None:
    destination.mkdir()
    ignore = shutil.ignore_patterns("__pycache__", ".env", ".env.*")
    for name in COPIED:
        path = source / name
        if path.is_dir():
            shutil.copytree(path, destination / name, ignore=ignore)
        else:
            shutil.copy2(path, destination / name)


def run_step(command: list[str], cwd: Path, failure: str, **kwargs) -> str:
    completed = subprocess.run(command, cwd=cwd, text=True, **kwargs)
    if completed.returncode != 0:
        raise InvalidRun(f"{failure} (exit code {completed.returncode})")
    return completed.stdout


def collect_results(tree: Path, session: Path) -> list[list]:
    """Run the baseline and every mutant, and return ``[work_item, result]`` pairs."""
    config = tomllib.loads((tree / CONFIG).read_text(encoding="utf-8"))["cosmic-ray"]
    modules = [".".join(Path(path).with_suffix("").parts) for path in config["module-path"]]
    run_step(["python", "-c", IMPORT_CHECK, *modules], tree, "Import check failed")

    tool = [sys.executable, "-m", "cosmic_ray.cli"]
    run_step([*tool, "baseline", str(CONFIG)], tree, "Baseline tests failed")
    run_step([*tool, "init", str(CONFIG), str(session)], tree, "Could not create mutants")
    print("Testing mutants, this takes a while...", flush=True)
    run_step([*tool, "exec", str(CONFIG), str(session)], tree, "Mutant execution failed")
    dump = run_step(
        [*tool, "dump", str(session)], tree, "Could not read results", stdout=subprocess.PIPE
    )
    return [json.loads(line) for line in dump.splitlines()]


def report(results: list[list], floor: float) -> int:
    """Print the score and the survivors, and return the exit code."""
    if not results:
        raise InvalidRun("No mutants were generated")

    survivors = []
    for item, result in results:
        mutation = item["mutations"][0]
        where = f"{mutation['module_path']}:{mutation['start_pos'][0]}"
        if result is None:
            raise InvalidRun(f"Mutant at {where} has no result")
        if result["worker_outcome"] != "normal" or result["test_outcome"] not in (
            "killed",
            "survived",
        ):
            raise InvalidRun(f"Tool error for mutant at {where}:\n{result['output']}")
        if result["test_outcome"] == "survived":
            survivors.append((mutation["module_path"], mutation["start_pos"][0], result["diff"]))

    total = len(results)
    killed = total - len(survivors)
    score = 100 * killed / total

    for path, line, diff in sorted(survivors):
        print(f"\nSurvived: {path}:{line}\n{diff}")
    print(f"\nKilled: {killed}  Survived: {len(survivors)}  Total: {total}")
    print(f"Score: {score:.2f}%  Floor: {floor:g}%")
    return 0 if score >= floor else 1


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fail-under", type=float, default=FAIL_UNDER, help="score floor, percent")
    args = parser.parse_args(argv)

    try:
        with tempfile.TemporaryDirectory(prefix="mutation-") as workspace:
            tree = Path(workspace) / "tree"
            copy_tree(root, tree)
            results = collect_results(tree, Path(workspace) / "session.sqlite")
        return report(results, args.fail_under)
    except InvalidRun as error:
        print(f"Invalid run: {error}", file=sys.stderr)
    except KeyboardInterrupt:
        print("Invalid run: interrupted", file=sys.stderr)
    except Exception:
        # An uncaught error would exit 1, which means "score below the floor".
        traceback.print_exc()
        print("Invalid run: unexpected error", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
