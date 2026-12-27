"""The assembled Game API, with only the Embedding Service replaced."""

from collections.abc import Callable, Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.support.clock import FakeClock
from tests.support.fake_embedding import app as fake_embedding_app
from tests.support.game_app import hermetic_game_app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    real_async_client = httpx.AsyncClient

    def in_process_client(**kwargs) -> httpx.AsyncClient:
        transport = httpx.ASGITransport(app=fake_embedding_app)
        return real_async_client(transport=transport, **kwargs)

    # The real EmbeddingClient opens its httpx client during app startup.
    monkeypatch.setattr(httpx, "AsyncClient", in_process_client)
    with hermetic_game_app() as app, TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """Control the time seen by Game Sessions."""
    fake = FakeClock()
    monkeypatch.setattr("src.game.main.time", fake)
    return fake


@pytest.fixture
def start(client: TestClient) -> Callable[..., tuple[str, dict]]:
    """Start a Game Session and return its ``session_id`` and game state."""

    def _start(**params: str) -> tuple[str, dict]:
        response = client.post("/api/game/start", params=params)
        assert response.status_code == 200
        body = response.json()
        return body["session_id"], body["game_state"]

    return _start


@pytest.fixture
def guess(client: TestClient) -> Callable[[str, str], httpx.Response]:
    def _guess(session_id: str, word: str) -> httpx.Response:
        return client.post(f"/api/game/{session_id}/play", json={"word": word})

    return _guess
