"""The local Theme Workbench server around the assembled Game API."""

import pytest
from fastapi.testclient import TestClient

from tests.support.game_app import hermetic_game_app
from tests.support.theme import THEME_CSS
from tools.theme_workbench.serve import workbench_app


@pytest.fixture
def workbench():
    with hermetic_game_app() as game, TestClient(workbench_app(game)) as client:
        yield client


@pytest.mark.parametrize(
    "path",
    [
        "/workbench",
        "/workbench/",
        "/workbench/workbench.js",
        "/workbench/workbench.css",
        "/workbench/presets.json",
        "/workbench/contrast_pairs.json",
    ],
)
def test_the_workbench_page_is_served(workbench, path):
    assert workbench.get(path).status_code == 200


def test_the_real_game_runs_behind_it(workbench):
    assert "game-area" in workbench.get("/").text
    # Needs the Dictionaries that the game loads in its own lifespan.
    assert len(workbench.post("/api/game/start").json()["game_state"]["current_words"]) == 5


@pytest.mark.parametrize("path", ["/", "/css/theme.css?h=0123abcd", "/workbench/"])
def test_nothing_is_cached(workbench, path):
    assert workbench.get(path).headers["Cache-Control"] == "no-store"


def test_nothing_can_be_written(workbench):
    before = THEME_CSS.read_bytes()

    for method in ("PUT", "POST", "DELETE"):
        assert workbench.request(method, "/css/theme.css", content=b"x").status_code == 405
        assert workbench.request(method, "/workbench/presets.json").status_code == 405

    assert THEME_CSS.read_bytes() == before
