"""The "Release" workflow and its script.

The script runs in a temporary repository. ``gh`` and ``date`` are stubs, so nothing is published.
"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from tests.support.git import GitRepository, create_repository, git_environment

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"

# Like the real command: runs are listed newest first, and an unfinished run has no conclusion
GH_STUB = """\
import argparse, json, os, sys

with open(os.environ["STUB_CALLS"], "a") as calls:
    calls.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:3] == ["run", "list"]:
    parser = argparse.ArgumentParser()
    for name in ("workflow", "commit", "event", "limit", "json", "jq"):
        parser.add_argument(f"--{name}", required=True)
    wanted = parser.parse_args(sys.argv[3:])
    assert (wanted.json, wanted.jq) == ("conclusion", ".[0].conclusion")
    runs = [
        run["conclusion"]
        for run in json.loads(os.environ["STUB_RUNS"])
        if all(run[name] == getattr(wanted, name) for name in ("workflow", "commit", "event"))
    ]
    print(runs[0] if runs else "")
elif sys.argv[1:3] != ["release", "create"]:
    sys.exit(f"unexpected call: {sys.argv[1:]}")
"""


@dataclass
class ReleaseScript:
    """Runs the release script for the last commit of a repository."""

    directory: Path
    repository: GitRepository
    runs: list[dict[str, str]] = field(default_factory=list)

    def add_run(
        self, workflow: str, conclusion: str, event: str = "push", commit: str = ""
    ) -> None:
        """Add a run that is newer than all others."""
        run = {
            "workflow": workflow,
            "conclusion": conclusion,
            "event": event,
            "commit": commit or self.repository.git("rev-parse", "HEAD"),
        }
        self.runs.insert(0, run)

    def pass_checks(self) -> None:
        self.add_run("ci.yml", "success")
        self.add_run("test-extended.yml", "success")

    def run(self, ref: str = "refs/heads/master", commit: str = "") -> tuple[int, str]:
        """Return the exit code and the output."""
        self._write_stub("gh", f"#!{sys.executable}\n{GH_STUB}")
        self._write_stub("date", '#!/bin/sh\n[ "$*" = "-u +%Y.%m.%d" ] && echo 2026.12.28\n')
        env = git_environment() | {
            "PATH": f"{self.directory}{os.pathsep}{os.environ['PATH']}",
            "GITHUB_REF": ref,
            "GITHUB_SHA": commit or self.repository.git("rev-parse", "HEAD"),
            "STUB_CALLS": str(self.directory / "calls.jsonl"),
            "STUB_RUNS": json.dumps(self.runs),
        }
        result = subprocess.run(
            ["bash", str(REPO_ROOT / "scripts" / "release.sh")],
            cwd=self.repository.path,
            env=env,
            capture_output=True,
            text=True,
        )
        return result.returncode, result.stdout + result.stderr

    def _write_stub(self, name: str, content: str) -> None:
        (self.directory / name).write_text(content)
        (self.directory / name).chmod(0o755)

    @property
    def published(self) -> list[list[str]]:
        """Arguments of each ``gh release create``."""
        log = self.directory / "calls.jsonl"
        calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        return [call[2:] for call in calls if call[:2] == ["release", "create"]]


@pytest.fixture
def release(tmp_path) -> ReleaseScript:
    (tmp_path / "stubs").mkdir()
    repository = create_repository(tmp_path / "repository")
    repository.commit()
    return ReleaseScript(tmp_path / "stubs", repository)


# Publishing


def test_first_release_has_generated_notes_and_the_tested_commit(release):
    release.pass_checks()

    exit_code, output = release.run()

    assert exit_code == 0, output
    assert release.published == [
        [
            "v2026.12.28",
            "--target",
            release.repository.git("rev-parse", "HEAD"),
            "--title",
            "v2026.12.28",
            "--latest",
            "--generate-notes",
        ]
    ]


def test_notes_start_at_the_previous_release(release):
    release.repository.git("tag", "v2026.12.20")
    release.repository.commit()
    release.repository.git("tag", "v2026.12.27.2")
    release.repository.commit()
    release.repository.git("tag", "not-a-release")
    release.repository.commit()
    release.pass_checks()

    release.run()

    [arguments] = release.published
    assert arguments[arguments.index("--notes-start-tag") + 1] == "v2026.12.27.2"


@pytest.mark.parametrize(
    ("existing", "expected"),
    [
        (["v2026.12.27", "v2026.12.27.4"], "v2026.12.28"),
        (["v2026.12.28"], "v2026.12.28.2"),
        (["v2026.12.28", "v2026.12.28.2"], "v2026.12.28.3"),
        ([f"v2026.12.28.{n}" for n in (2, 9, 10)], "v2026.12.28.11"),
        (["v2026.12.28", "v2026.12.28.test"], "v2026.12.28.2"),
    ],
)
def test_version_is_the_date_and_the_next_free_number(release, existing, expected):
    for tag in existing:
        release.repository.git("tag", tag)
    release.repository.commit()
    release.pass_checks()

    exit_code, output = release.run()

    assert exit_code == 0, output
    assert [arguments[0] for arguments in release.published] == [expected]


# Refusals


@pytest.mark.parametrize("ref", ["refs/heads/feature", "refs/tags/master"])
def test_nothing_is_released_from_another_branch_or_tag(release, ref):
    release.pass_checks()

    exit_code, output = release.run(ref=ref)

    assert exit_code != 0
    assert "master" in output
    assert release.published == []


def test_a_commit_is_released_only_once(release):
    release.repository.git("tag", "v2026.12.27")
    release.pass_checks()

    exit_code, output = release.run()

    assert exit_code != 0
    assert "v2026.12.27" in output
    assert release.published == []


def test_a_commit_older_than_a_release_is_not_released(release):
    """Otherwise re-running an old workflow run would publish old code as the latest release."""
    release.pass_checks()
    old_commit = release.repository.git("rev-parse", "HEAD")
    release.repository.commit()
    release.repository.git("tag", "v2026.12.27")

    exit_code, output = release.run(commit=old_commit)

    assert exit_code != 0
    assert "v2026.12.27" in output
    assert release.published == []


@pytest.mark.parametrize("workflow", ["ci.yml", "test-extended.yml"])
@pytest.mark.parametrize("conclusion", ["failure", "cancelled", ""])
def test_the_latest_run_of_both_workflows_must_have_succeeded(release, workflow, conclusion):
    release.pass_checks()
    release.add_run(workflow, conclusion)

    exit_code, output = release.run()

    assert exit_code != 0
    assert workflow in output
    assert release.published == []


@pytest.mark.parametrize("workflow", ["ci.yml", "test-extended.yml"])
def test_runs_of_other_commits_and_events_do_not_count(release, workflow):
    other_commit = release.repository.git("rev-parse", "HEAD")
    release.repository.commit()
    release.pass_checks()
    release.runs = [run for run in release.runs if run["workflow"] != workflow]
    release.add_run(workflow, "success", commit=other_commit)
    release.add_run(workflow, "success", event="pull_request")

    exit_code, output = release.run()

    assert exit_code != 0
    assert workflow in output
    assert release.published == []


# Workflow


def load_workflow(name: str) -> dict:
    # BaseLoader keeps the key "on" as text instead of reading it as true
    return yaml.load((WORKFLOWS / name).read_text(), Loader=yaml.BaseLoader)


def test_workflow_starts_only_by_hand_with_two_permissions():
    workflow = load_workflow("release.yml")

    assert workflow["name"] == "Release"
    assert workflow["on"] in ("workflow_dispatch", {"workflow_dispatch": ""})
    assert workflow["permissions"] == {"contents": "write", "actions": "read"}
    assert not [job for job in workflow["jobs"].values() if "permissions" in job]


def test_workflow_uses_the_full_history_and_only_the_builtin_token():
    [job] = load_workflow("release.yml")["jobs"].values()
    checkout, publish = job["steps"]

    # Without all tags, the script could release a commit twice or reuse a version
    assert checkout["with"]["fetch-depth"] == "0"
    assert publish["run"] == "bash scripts/release.sh"
    assert publish["env"] == {"GH_TOKEN": "${{ github.token }}"}
    assert "secrets." not in (WORKFLOWS / "release.yml").read_text()


@pytest.mark.parametrize(
    ("file", "name"), [("ci.yml", "CI"), ("test-extended.yml", "Extended tests")]
)
def test_required_workflows_run_for_every_commit_on_master(file, name):
    workflow = load_workflow(file)

    assert workflow["name"] == name
    assert workflow["on"]["push"] == {"branches": ["master"]}
