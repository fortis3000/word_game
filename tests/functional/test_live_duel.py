"""Live Duel journeys over HTTP and WebSocket against the started Game API."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from starlette.websockets import WebSocketDisconnect
from uvicorn.protocols.websockets.auto import AutoWebSocketsProtocol

from src.game.duel import DuelConfig
from tests.support.game_app import LANGUAGES, fixture_words


@pytest.fixture(autouse=True)
def short_timers(monkeypatch):
    """Start duels at once. Runs before the ``client`` fixture starts the app."""
    config = DuelConfig(countdown_seconds=0, hello_timeout_seconds=0.05, max_duels=3)
    monkeypatch.setattr("src.game.api.DuelConfig", lambda: config)


@pytest.fixture
def create(client):
    def _create(lang: str = "en") -> tuple[str, str]:
        response = client.post("/api/duel", params={"lang": lang})
        assert response.status_code == 200
        return response.json()["duel_id"], response.json()["player_token"]

    return _create


def join(client, duel_id: str) -> str:
    response = client.post(f"/api/duel/{duel_id}/join")
    assert response.status_code == 200
    return response.json()["player_token"]


def ws_path(duel_id: str) -> str:
    return f"/api/duel/{duel_id}/ws"


def receive_until(socket, condition) -> dict:
    while True:
        message = socket.receive_json()
        if condition(message):
            return message


def is_active(message: dict) -> bool:
    return message["status"] == "active"


def close_code(socket) -> int:
    """Read until the server closes the connection."""
    with pytest.raises(WebSocketDisconnect) as closed:
        while True:
            socket.receive_json()
    return closed.value.code


def test_the_server_can_accept_websockets_in_production():
    # TestClient needs no WebSocket library, so only this test notices a missing one.
    assert AutoWebSocketsProtocol is not None


@pytest.mark.parametrize("lang", LANGUAGES)
def test_two_players_share_a_deck_and_see_each_other_live(client, create, lang):
    duel_id, first_token = create(lang)
    second_token = join(client, duel_id)

    with (
        client.websocket_connect(ws_path(duel_id)) as first,
        client.websocket_connect(ws_path(duel_id)) as second,
    ):
        first.send_json({"type": "hello", "token": first_token})
        second.send_json({"type": "hello", "token": second_token})
        first_board = receive_until(first, is_active)["you"]["game"]["current_words"]
        second_start = receive_until(second, is_active)
        assert second_start["lang"] == lang
        assert first_board == second_start["you"]["game"]["current_words"]
        assert len(set(first_board)) == 5
        assert set(first_board) <= fixture_words(lang)

        first.send_json({"type": "guess", "id": 7, "word": " MatchOne "})
        assert first.receive_json()["you"]["game"]["round_score"] == 90
        update = second.receive_json()
        assert update["opponent"]["total_score"] == 90
        assert "matchone" not in json.dumps(update)

        second.send_json({"type": "leave"})
        assert first.receive_json()["result"] == {
            "outcome": "win",
            "reason": "forfeit",
            "your_score": 90,
            "opponent_score": 0,
        }
        assert second.receive_json()["result"]["outcome"] == "loss"


def test_rejected_commands_are_answered_and_the_connection_stays_open(client, create):
    duel_id, first_token = create()
    second_token = join(client, duel_id)

    with (
        client.websocket_connect(ws_path(duel_id)) as first,
        client.websocket_connect(ws_path(duel_id)) as second,
    ):
        first.send_json({"type": "hello", "token": first_token})
        second.send_json({"type": "hello", "token": second_token})
        receive_until(first, is_active)

        first.send_text("not json")
        assert first.receive_json() == {"type": "error", "reply_to": None, "code": "bad_message"}
        first.send_bytes(b"\x00")
        assert first.receive_json()["code"] == "bad_message"
        first.send_json({"type": "guess", "id": 1, "word": "servicefail"})
        assert first.receive_json() == {"type": "error", "reply_to": 1, "code": "internal_error"}
        first.send_json({"type": "shuffle", "id": 2})
        assert first.receive_json()["code"] == "not_enough_score"
        first.send_json({"type": "guess", "id": 3, "word": "nothing"})
        assert first.receive_json()["you"]["game"]["lives"] == 4


def test_a_perk_bought_with_points_is_announced_to_both_players(client, create):
    duel_id, first_token = create()
    second_token = join(client, duel_id)

    with (
        client.websocket_connect(ws_path(duel_id)) as first,
        client.websocket_connect(ws_path(duel_id)) as second,
    ):
        first.send_json({"type": "hello", "token": first_token})
        second.send_json({"type": "hello", "token": second_token})
        receive_until(first, is_active)
        receive_until(second, is_active)
        first.send_json({"type": "guess", "id": 1, "word": "matchthree"})
        assert first.receive_json()["you"]["game"]["total_score"] == 270
        assert second.receive_json()["perk_event"] is None

        first.send_json({"type": "perk", "id": 2, "perk": "freeze"})
        assert first.receive_json() == {"type": "error", "reply_to": 2, "code": "bad_message"}
        first.send_json({"type": "perk", "id": 3, "perk": "knock_out"})

        answer = first.receive_json()
        assert answer["reply_to"] == 3
        assert answer["you"]["game"]["total_score"] == 70
        assert answer["perk_event"] == {"perk": "knock_out", "by": "you", "seconds": 5}
        update = second.receive_json()
        assert update["perk_event"] == {"perk": "knock_out", "by": "opponent", "seconds": 5}
        second.send_json({"type": "guess", "id": 1, "word": "matchone"})
        assert second.receive_json()["code"] == "knocked_out"


def test_reconnecting_with_the_same_token_restores_the_seat(client, create):
    duel_id, first_token = create()
    second_token = join(client, duel_id)

    with client.websocket_connect(ws_path(duel_id)) as second:
        second.send_json({"type": "hello", "token": second_token})
        with client.websocket_connect(ws_path(duel_id)) as first:
            first.send_json({"type": "hello", "token": first_token})
            receive_until(first, is_active)
            first.send_json({"type": "guess", "id": 1, "word": "matchthree"})
            board = receive_until(first, lambda m: m["reply_to"] == 1)["you"]["game"]
        receive_until(second, lambda m: is_active(m) and not m["opponent"]["connected"])

        with client.websocket_connect(ws_path(duel_id)) as again:
            again.send_json({"type": "hello", "token": first_token})
            restored = again.receive_json()["you"]["game"]
            assert restored["current_words"] == board["current_words"]
            assert restored["total_score"] == 270
            assert second.receive_json()["opponent"]["connected"] is True


def test_newest_connection_closes_the_older_one(client, create):
    duel_id, token = create()
    with (
        client.websocket_connect(ws_path(duel_id)) as older,
        client.websocket_connect(ws_path(duel_id)) as newer,
    ):
        older.send_json({"type": "hello", "token": token})
        assert older.receive_json()["status"] == "waiting"
        newer.send_json({"type": "hello", "token": token})

        assert close_code(older) == 4409
        assert newer.receive_json()["status"] == "waiting"


@pytest.mark.parametrize(
    "first_message",
    ['{"type": "hello", "token": "wrong"}', '{"type": "shuffle", "id": 1}', "not json", None],
)
def test_connection_without_a_valid_token_is_closed(client, create, first_message):
    duel_id, _ = create()
    with client.websocket_connect(ws_path(duel_id)) as socket:
        if first_message:
            socket.send_text(first_message)
        assert close_code(socket) == 4401


def test_connection_to_an_unknown_duel_is_closed(client):
    with client.websocket_connect(ws_path("unknown")) as socket:
        socket.send_json({"type": "hello", "token": "any"})
        assert close_code(socket) == 4404


def test_reading_the_status_takes_no_seat(client, create):
    duel_id, _ = create("de")

    for _ in range(3):
        response = client.get(f"/api/duel/{duel_id}")
        assert response.json() == {"status": "waiting", "lang": "de", "joinable": True}

    join(client, duel_id)
    assert client.get(f"/api/duel/{duel_id}").json()["joinable"] is False
    assert client.post(f"/api/duel/{duel_id}/join").status_code == 409


def test_only_one_of_two_simultaneous_joins_succeeds(client, create):
    duel_id, _ = create()

    with ThreadPoolExecutor(2) as pool:
        joins = pool.map(lambda _: client.post(f"/api/duel/{duel_id}/join"), range(2))

    assert sorted(response.status_code for response in joins) == [200, 409]


def test_unknown_duel_and_unsupported_language_are_refused(client):
    assert client.get("/api/duel/unknown").status_code == 404
    assert client.post("/api/duel/unknown/join").status_code == 404
    assert client.post("/api/duel", params={"lang": "fr"}).status_code == 400


def test_creation_is_refused_at_the_limit(client, create):
    for _ in range(3):
        create()

    assert client.post("/api/duel").status_code == 503


@pytest.mark.parametrize("action", ["play", "shuffle", "pause", "resume", "stop"])
def test_solo_endpoints_cannot_reach_a_duel(client, create, action):
    duel_id, _ = create()

    response = client.post(f"/api/game/{duel_id}/{action}", json={"word": "matchone"})

    assert response.status_code == 404
    assert client.app.state.game_manager.games == {}
