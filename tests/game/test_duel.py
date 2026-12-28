"""Live Duel rules, tested through DuelManager with fake connections and short timers."""

import asyncio
import json
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
import pytest_asyncio
from prometheus_client import REGISTRY

from src.game.duel import (
    CloseCode,
    Duel,
    DuelCapacityError,
    DuelConfig,
    DuelManager,
    ErrorMessage,
    GuessCommand,
    InvalidTokenError,
    LeaveCommand,
    PerkCommand,
    PlayCommand,
    PlayerLink,
    SeatUnavailableError,
    ShuffleCommand,
    UnsupportedLanguageError,
    parse_command,
)
from src.game.main import WordManager
from src.game.perks import PerkConfig
from src.shared.embedding_client import EmbeddingClient

pytestmark = pytest.mark.asyncio

WORDS = {i: f"card{i:02d}" for i in range(40)}
SOON = 0.05  # a short timer that a test waits for
NEVER = 60  # a timer that must not fire during a test
WAIT_LIMIT = 5  # upper bound for anything expected to happen


class Scores:
    """Embedding answers chosen by the Guess. ``hold`` blocks Guesses until ``release``."""

    def __init__(self) -> None:
        self.released = asyncio.Event()
        self.seen: list[str] = []
        self._arrived = asyncio.Event()

    async def wait_for_guess(self) -> None:
        await asyncio.wait_for(self._arrived.wait(), WAIT_LIMIT)
        self._arrived.clear()

    async def answer(self, guess: str, targets: list[str]) -> list[float]:
        self.seen.append(guess)
        if guess.startswith("hold "):
            self._arrived.set()
            await self.released.wait()
            guess = guess.removeprefix("hold ")
        if guess == "servicefail":
            raise RuntimeError("secret upstream detail")
        if guess == "same":
            return [1.0] + [0.1] * (len(targets) - 1)
        if guess.startswith("match at "):
            positions = {int(position) for position in guess.removeprefix("match at ").split()}
            return [0.9 if i in positions else 0.1 for i in range(len(targets))]
        matches = {"matchone": 1, "matchthree": 3}.get(guess, 0)
        return [0.9 if i < matches else 0.1 for i in range(len(targets))]


class Player:
    """One player's client: a fake connection that records everything it receives."""

    def __init__(self, duel: Duel, token: str):
        self.duel = duel
        self.token = token
        self.messages: list[dict[str, Any]] = []
        self.close_code: int | None = None
        self.link: PlayerLink | None = None
        self._news = asyncio.Event()
        self._next_id = 0

    def send(self, message: dict[str, Any]) -> None:
        self.messages.append(message)
        self._news.set()

    def close(self, code: int) -> None:
        self.close_code = code
        self._news.set()

    def connect(self) -> "Player":
        self.link = self.duel.connect(self.token, self, "unknown")
        return self

    def disconnect(self) -> None:
        self.link.disconnect()

    async def leave(self) -> None:
        await self.link.handle(LeaveCommand(type="leave"))

    async def guess(self, word: str) -> dict[str, Any]:
        """Submit a Guess and return the answer to it."""
        self._next_id += 1
        return await self._run(GuessCommand(type="guess", id=self._next_id, word=word))

    async def shuffle(self) -> dict[str, Any]:
        self._next_id += 1
        return await self._run(ShuffleCommand(type="shuffle", id=self._next_id))

    async def use(self, perk: str) -> dict[str, Any]:
        self._next_id += 1
        return await self._run(PerkCommand(type="perk", id=self._next_id, perk=perk))

    async def _run(self, command: PlayCommand) -> dict[str, Any]:
        await self.link.handle(command)
        return next(m for m in reversed(self.messages) if m["reply_to"] == command.id)

    async def lose_all_lives(self) -> None:
        for _ in range(5):
            await self.guess("nothing")

    @property
    def state(self) -> dict[str, Any]:
        return next(m for m in reversed(self.messages) if m["type"] == "state")

    @property
    def perks(self) -> dict[str, Any] | None:
        return self.state["you"]["perks"]

    @property
    def perk_events(self) -> list[dict[str, Any]]:
        return [m["perk_event"] for m in self.messages if m.get("perk_event")]

    @property
    def result(self) -> dict[str, Any] | None:
        return self.state["result"]

    async def until(self, condition: Callable[[], Any]) -> None:
        async with asyncio.timeout(WAIT_LIMIT):
            while not condition():
                self._news.clear()
                await self._news.wait()

    async def until_result(self) -> dict[str, Any]:
        await self.until(lambda: self.result)
        return self.result


@pytest.fixture
def scores() -> Scores:
    return Scores()


@pytest_asyncio.fixture
async def make_manager(scores):
    managers: list[DuelManager] = []

    def _make(words: dict[int, str] = WORDS, **limits: float | PerkConfig) -> DuelManager:
        config = DuelConfig(**{"countdown_seconds": 0, "grace_seconds": NEVER, **limits})
        client = AsyncMock(spec=EmbeddingClient)
        client.get_similarities.side_effect = scores.answer
        managers.append(DuelManager({"en": words}, client, config))
        return managers[-1]

    yield _make
    for manager in managers:
        await manager.shut_down()


@pytest.fixture
def play(make_manager):
    """Start a Live Duel and return both connected players."""

    async def _play(**limits: Any) -> tuple[Player, Player]:
        duel = make_manager(**limits).create("en")
        first = Player(duel, duel.creator_token).connect()
        second = Player(duel, duel.join()).connect()
        for player in (first, second):
            await player.until(lambda: player.state["status"] == "active")
        return first, second

    return _play


def duel_events(event: str) -> float:
    return REGISTRY.get_sample_value("game_duels_total", {"event": event}) or 0.0


async def ended(duel: Duel) -> None:
    """Wait for the result while no player is connected to receive it."""
    async with asyncio.timeout(WAIT_LIMIT):
        while duel.status != "finished":
            await asyncio.sleep(0)


async def removed(manager: DuelManager, duel: Duel) -> None:
    async with asyncio.timeout(WAIT_LIMIT):
        while manager.get(duel.id):
            await asyncio.sleep(0)


# --- Same words ---


async def test_dealt_words_follow_one_common_deck_whatever_each_player_does(play):
    first, second = await play()

    # Clearing one word at a time reveals the Deck order card by card.
    deck = list(first.state["you"]["game"]["current_words"])
    for _ in range(25):
        deck += (await first.guess("matchone"))["you"]["game"]["added_words"]
    assert len(set(deck)) == 30

    dealt = set(second.state["you"]["game"]["current_words"])
    assert dealt == set(deck[:5])
    for action in ("matchthree", "nothing", "shuffle", "matchone", "matchthree", "shuffle"):
        answer = await (second.shuffle() if action == "shuffle" else second.guess(action))
        dealt |= set(answer["you"]["game"]["added_words"])
        assert dealt == set(deck[: len(dealt)])
    assert len(dealt) == 5 + 3 + 5 + 1 + 3 + 5


async def test_one_players_actions_leave_the_other_board_unchanged(play):
    first, second = await play()
    before = second.state["you"]["game"]

    await first.guess("matchthree")
    await first.shuffle()
    await first.guess("nothing")

    after = second.state["you"]["game"]
    for field in ("current_words", "total_score", "lives"):
        assert after[field] == before[field]


# --- Start ---


async def test_no_words_are_sent_before_both_boards_are_dealt_together(make_manager):
    duel = make_manager(countdown_seconds=SOON).create("en")
    first = Player(duel, duel.creator_token).connect()
    assert first.state["status"] == "waiting"
    second = Player(duel, duel.join()).connect()

    assert first.state["status"] == second.state["status"] == "countdown"
    assert 0 < first.state["countdown_remaining"] <= SOON
    for player in (first, second):
        await player.until(lambda: player.state["status"] == "active")
        early = [m for m in player.messages if m["status"] != "active"]
        assert early and all(m["you"]["game"] is None for m in early)
        assert "card" not in json.dumps(early)

    boards = [player.state["you"]["game"] for player in (first, second)]
    assert boards[0]["current_words"] == boards[1]["current_words"]
    assert len(boards[0]["current_words"]) == 5
    for board in boards:
        assert board["time_remaining"] == pytest.approx(120, abs=1)
        assert board["lives"] == 5
        assert board["total_score"] == 0


async def test_joining_without_connecting_does_not_start_the_duel(make_manager):
    duel = make_manager().create("en")
    first = Player(duel, duel.creator_token).connect()

    duel.join()

    assert first.state["status"] == "waiting"
    assert first.state["opponent"]["joined"] is True
    assert first.state["opponent"]["connected"] is False


# --- Secrecy and live updates ---


async def test_opponent_words_guesses_seed_and_token_are_never_sent(play):
    first, second = await play()
    await first.guess("matchthree")
    await first.shuffle()
    await first.guess("nothing at all")
    own_words = set(second.state["you"]["game"]["current_words"])
    opponent_words = set(first.state["you"]["game"]["current_words"]) - own_words
    assert opponent_words

    await first.leave()

    received = json.dumps(second.messages)
    for secret in (*opponent_words, "matchthree", "nothing at all", first.token):
        assert secret not in received
    assert first.duel._seed not in received
    # Nothing beyond the agreed fields can slip in unnoticed.
    assert set(second.state["opponent"]) == {
        "joined",
        "connected",
        "finished",
        "total_score",
        "lives",
        "time_remaining",
    }


async def test_a_guess_updates_the_opponent_without_any_request(play):
    first, second = await play()
    count = len(second.messages)

    await first.guess("matchone")

    assert len(second.messages) == count + 1
    update = second.state
    assert update["opponent"]["total_score"] == 90
    assert update["opponent"]["lives"] == 5
    assert update["opponent"]["time_remaining"] == pytest.approx(122, abs=1)
    assert update["reply_to"] is None
    assert update["you"]["game"]["similarities"] == {}
    assert update["you"]["game"]["added_words"] == []


async def test_only_the_answer_carries_round_details(play):
    first, _ = await play()

    answer = await first.guess("matchone")

    game = answer["you"]["game"]
    assert game["round_score"] == 90
    assert len(game["removed_words"]) == len(game["added_words"]) == 1
    assert len(game["similarities"]) == 5


# --- Independence ---


async def test_a_blocked_guess_does_not_delay_the_opponent(play, scores):
    first, second = await play()
    blocked = asyncio.create_task(first.guess("hold matchone"))
    await scores.wait_for_guess()

    answer = await second.guess("matchone")

    assert answer["you"]["game"]["total_score"] == 90
    assert not blocked.done()
    scores.released.set()
    assert (await blocked)["you"]["game"]["total_score"] == 90


async def test_commands_of_one_player_run_in_order(play, scores):
    first, _ = await play()
    await first.guess("matchthree")
    board = set(first.state["you"]["game"]["current_words"])

    guess = asyncio.create_task(first.guess("hold matchone"))
    await scores.wait_for_guess()
    shuffle = asyncio.create_task(first.shuffle())
    await asyncio.sleep(0)
    assert set(first.state["you"]["game"]["current_words"]) == board  # Shuffle is waiting
    scores.released.set()

    # The Guess is scored against the board it was made for.
    assert set((await guess)["you"]["game"]["removed_words"]) <= board
    assert (await shuffle)["you"]["game"]["total_score"] == 270 + 90 - 200


# --- Rejected commands ---


async def test_embedding_failure_costs_nothing_and_hides_the_cause(play):
    first, second = await play()
    before = first.state["you"]["game"]

    answer = await first.guess("servicefail")

    assert answer == {"type": "error", "reply_to": 1, "code": "internal_error"}
    assert "secret upstream detail" not in json.dumps(first.messages + second.messages)
    first.connect()
    after = first.state["you"]["game"]
    for field in ("current_words", "total_score", "lives"):
        assert after[field] == before[field]


async def test_too_similar_guess_and_unaffordable_shuffle_are_rejected(play):
    first, _ = await play()

    assert (await first.guess("same"))["code"] == "too_similar"
    assert (await first.shuffle())["code"] == "not_enough_score"
    assert (await first.guess("nothing"))["you"]["game"]["lives"] == 4  # only this miss


async def test_commands_before_the_start_are_rejected(make_manager, scores):
    duel = make_manager().create("en")
    first = Player(duel, duel.creator_token).connect()

    assert (await first.guess("matchone"))["code"] == "not_active"
    assert scores.seen == []


async def test_guess_is_trimmed_and_lowercased(play, scores):
    first, _ = await play()

    await first.guess("  MatchOne ")

    assert scores.seen == ["matchone"]


@pytest.mark.parametrize(
    ("text", "reply_to"),
    [
        (None, None),
        ("not json", None),
        ("[]", None),
        ('{"type": "pause", "id": 3}', 3),
        ('{"type": "guess", "id": 4}', 4),
        ('{"type": "guess", "id": 5, "word": ""}', 5),
        ('{"type": "guess", "id": 6, "word": "   "}', 6),
        (json.dumps({"type": "guess", "id": 7, "word": "a" * 101}), 7),
        ('{"type": "guess", "id": "8", "word": "cat"}', None),
        ('{"type": "perk", "id": 10, "perk": "freeze"}', 10),
        ('{"type": "perk", "id": 11}', 11),
        (json.dumps({"type": "guess", "id": 9, "word": "a" * 10_000}), None),
    ],
)
async def test_malformed_messages_are_answered_with_a_fixed_error(text, reply_to):
    assert parse_command(text) == ErrorMessage(reply_to=reply_to, code="bad_message")


async def test_longest_allowed_guess_is_accepted():
    text = json.dumps({"type": "guess", "id": 1, "word": "ж" * 100})
    assert parse_command(text) == GuessCommand(type="guess", id=1, word="ж" * 100)


# --- Joining and waiting ---


async def test_only_one_player_can_join(make_manager):
    duel = make_manager().create("en")
    assert duel.joinable

    duel.join()

    assert not duel.joinable
    with pytest.raises(SeatUnavailableError):
        duel.join()


async def test_unsupported_language_is_refused(make_manager):
    with pytest.raises(UnsupportedLanguageError):
        make_manager().create("fr")


async def test_invitation_survives_a_creator_disconnect(make_manager):
    duel = make_manager(grace_seconds=0).create("en")
    first = Player(duel, duel.creator_token).connect()
    first.disconnect()
    await asyncio.sleep(0)

    second = Player(duel, duel.join()).connect()
    assert second.state["status"] == "waiting"
    first.connect()

    await first.until(lambda: first.state["status"] == "active")


@pytest.mark.parametrize("connected", [True, False])
async def test_invitation_expires_and_the_duel_is_removed(make_manager, connected):
    manager = make_manager(invitation_seconds=SOON, retention_seconds=NEVER)
    expired = duel_events("expired")
    duel = manager.create("en")
    first = Player(duel, duel.creator_token).connect()
    if not connected:
        first.disconnect()

    await removed(manager, duel)

    assert duel_events("expired") == expired + 1
    if connected:
        assert first.result["outcome"] == "none"
        assert first.result["reason"] == "expired"
        assert first.close_code == CloseCode.NORMAL


# --- Finishing ---


async def test_expired_clocks_end_the_duel_without_client_traffic(play, monkeypatch):
    monkeypatch.setattr(WordManager, "GAME_DURATION", SOON)
    first, second = await play()

    for player in (first, second):
        result = await player.until_result()
        assert result == {
            "outcome": "draw",
            "reason": "score",
            "your_score": 0,
            "opponent_score": 0,
        }
        assert player.state["you"]["game"]["time_remaining"] == 0


async def test_higher_score_wins_and_both_players_get_the_same_result(play):
    first, second = await play()
    await first.guess("matchone")
    await second.guess("matchthree")

    await first.lose_all_lives()
    assert first.state["you"]["finished"] is True
    assert second.state["opponent"]["finished"] is True
    assert first.result is None

    await second.guess("matchone")
    assert first.state["opponent"]["total_score"] == 360  # still live for the finished player
    await second.lose_all_lives()

    assert first.result == {
        "outcome": "loss",
        "reason": "score",
        "your_score": 90,
        "opponent_score": 360,
    }
    assert second.result == {
        "outcome": "win",
        "reason": "score",
        "your_score": 360,
        "opponent_score": 90,
    }


async def test_finished_player_cannot_play_on(play):
    first, _ = await play()
    await first.lose_all_lives()

    assert (await first.guess("matchone"))["code"] == "not_active"
    assert first.state["you"]["game"]["total_score"] == 0


async def test_clearing_every_word_finishes_a_player(make_manager):
    duel = make_manager(words={i: WORDS[i] for i in range(3)}).create("en")
    first = Player(duel, duel.creator_token).connect()
    Player(duel, duel.join()).connect()
    await first.until(lambda: first.state["status"] == "active")

    await first.guess("matchthree")

    assert first.state["you"]["finished"] is True


async def test_guess_scored_after_the_end_does_not_change_the_result(play, scores):
    first, second = await play()
    late = asyncio.create_task(first.guess("hold matchthree"))
    await scores.wait_for_guess()
    await second.leave()
    assert first.result["your_score"] == 0

    scores.released.set()

    assert (await late)["code"] == "not_active"
    first.connect()
    assert first.result["your_score"] == 0
    assert first.state["you"]["game"]["total_score"] == 0


# --- Leaving and disconnecting ---


async def test_leaving_while_waiting_cancels_and_removes_the_duel(make_manager):
    manager = make_manager(retention_seconds=NEVER)
    duel = manager.create("en")
    first = Player(duel, duel.creator_token).connect()

    await first.leave()

    assert first.result["outcome"] == "none"
    assert first.result["reason"] == "cancelled"
    await removed(manager, duel)


async def test_leaving_during_the_countdown_cancels_without_a_winner(make_manager):
    duel = make_manager(countdown_seconds=NEVER).create("en")
    first = Player(duel, duel.creator_token).connect()
    second = Player(duel, duel.join()).connect()

    await second.leave()

    for player in (first, second):
        assert (player.result["outcome"], player.result["reason"]) == ("none", "cancelled")


async def test_disconnect_during_the_countdown_starts_the_grace_period(make_manager):
    duel = make_manager(countdown_seconds=SOON, grace_seconds=2 * SOON).create("en")
    first = Player(duel, duel.creator_token).connect()
    second = Player(duel, duel.join()).connect()

    second.disconnect()

    await first.until(lambda: first.state["status"] == "active")
    result = await first.until_result()
    assert (result["outcome"], result["reason"]) == ("win", "forfeit")


async def test_leaving_an_active_duel_forfeits_whatever_the_score(play):
    first, second = await play()
    await first.guess("matchthree")

    await first.leave()

    assert first.result == {
        "outcome": "loss",
        "reason": "forfeit",
        "your_score": 270,
        "opponent_score": 0,
    }
    assert second.result["outcome"] == "win"


async def test_leaving_after_finishing_keeps_the_score(play):
    first, second = await play()
    await first.guess("matchone")
    await first.lose_all_lives()

    await first.leave()
    first.disconnect()

    assert second.result is None
    assert second.state["opponent"]["connected"] is False
    await second.lose_all_lives()
    assert (second.result["outcome"], second.result["opponent_score"]) == ("loss", 90)


async def test_staying_away_past_the_grace_period_forfeits(play):
    first, second = await play(grace_seconds=SOON)

    first.disconnect()

    assert second.state["opponent"]["connected"] is False
    assert second.result is None
    result = await second.until_result()
    assert (result["outcome"], result["reason"]) == ("win", "forfeit")


async def test_disconnecting_after_finishing_is_not_a_forfeit(play):
    first, second = await play(grace_seconds=0)
    await first.guess("matchone")
    await first.lose_all_lives()

    first.disconnect()
    await second.guess("nothing")  # gives the supervisor its turn
    await asyncio.sleep(0)

    assert second.result is None


async def test_absent_player_forfeits_to_an_absent_player_who_already_finished(play):
    first, second = await play(grace_seconds=SOON)
    await first.lose_all_lives()
    first.disconnect()

    second.disconnect()
    await ended(first.duel)
    first.connect()

    assert (first.result["outcome"], first.result["reason"]) == ("win", "forfeit")


async def test_duel_is_abandoned_when_both_players_stay_away(play):
    abandoned = duel_events("abandoned")
    first, second = await play(grace_seconds=SOON)

    first.disconnect()
    second.disconnect()

    await ended(first.duel)
    first.connect()
    assert (first.result["outcome"], first.result["reason"]) == ("none", "abandoned")
    assert duel_events("abandoned") == abandoned + 1


async def test_absent_player_whose_clock_runs_out_first_finishes_normally(play, monkeypatch):
    monkeypatch.setattr(WordManager, "GAME_DURATION", SOON)
    first, second = await play(grace_seconds=NEVER)

    first.disconnect()

    assert (await second.until_result())["reason"] == "score"


# --- Reconnecting ---


async def test_reconnecting_restores_the_complete_state(play):
    first, second = await play()
    await first.guess("matchone")
    await first.guess("nothing")
    await second.guess("matchthree")
    before = first.state
    first.disconnect()
    assert second.state["opponent"]["connected"] is False
    first.messages.clear()

    first.connect()

    after = first.state
    assert after["status"] == "active"
    for field in ("current_words", "total_score", "lives"):
        assert after["you"]["game"][field] == before["you"]["game"][field]
    assert after["you"]["game"]["time_remaining"] == pytest.approx(122, abs=1)
    assert after["opponent"]["total_score"] == 270
    assert second.state["opponent"]["connected"] is True


async def test_reconnecting_in_time_prevents_the_forfeit(play):
    first, second = await play(grace_seconds=SOON)
    first.disconnect()
    first.connect()

    second.disconnect()  # its grace period ends later than the first one would have

    assert (await first.until_result())["outcome"] == "win"


async def test_newest_connection_replaces_the_older_one(play):
    first, second = await play()
    newer = Player(first.duel, first.token).connect()

    assert first.close_code == CloseCode.REPLACED
    count = len(first.messages)
    first.disconnect()  # the old connection going away changes nothing
    await first.leave()
    await first.link.handle(GuessCommand(type="guess", id=99, word="matchone"))

    assert len(first.messages) == count
    assert second.state["opponent"]["connected"] is True
    assert second.result is None
    assert (await newer.guess("matchone"))["you"]["game"]["total_score"] == 90


@pytest.mark.parametrize("token", ["", "wrong", "ключ"])
async def test_wrong_token_is_refused(make_manager, token):
    duel = make_manager().create("en")

    with pytest.raises(InvalidTokenError):
        Player(duel, token).connect()


# --- Limits and failures ---


async def test_completed_duel_is_removed_after_its_retention_time(make_manager):
    manager = make_manager(retention_seconds=SOON)
    duel = manager.create("en")
    first = Player(duel, duel.creator_token).connect()
    Player(duel, duel.join()).connect()
    await first.until(lambda: first.state["status"] == "active")

    await first.leave()

    assert manager.get(duel.id) is duel
    await removed(manager, duel)
    assert first.close_code == CloseCode.NORMAL


async def test_completed_duel_stays_readable_until_then(make_manager):
    manager = make_manager(retention_seconds=NEVER)
    duel = manager.create("en")
    first = Player(duel, duel.creator_token).connect()
    second = Player(duel, duel.join()).connect()
    await first.until(lambda: first.state["status"] == "active")
    second.disconnect()
    await first.leave()
    for _ in range(10):  # let the supervisor act on the end of the duel
        await asyncio.sleep(0)

    assert manager.get(duel.id) is duel
    second.connect()
    assert second.result["outcome"] == "win"


async def test_creation_is_refused_at_the_limit_and_works_again_after_removal(make_manager):
    manager = make_manager(max_duels=1)
    duel = manager.create("en")
    with pytest.raises(DuelCapacityError):
        manager.create("en")

    await Player(duel, duel.creator_token).connect().leave()
    await removed(manager, duel)

    assert manager.create("en").joinable


async def test_unexpected_failure_abandons_the_duel_instead_of_leaking_it(
    make_manager, monkeypatch
):
    manager = make_manager(retention_seconds=0)
    monkeypatch.setattr(WordManager, "init_game", Mock(side_effect=RuntimeError("boom")))
    duel = manager.create("en")
    first = Player(duel, duel.creator_token).connect()
    Player(duel, duel.join()).connect()

    assert (await first.until_result())["reason"] == "abandoned"
    await removed(manager, duel)


async def test_lifecycle_is_counted_with_fixed_labels(play):
    before = {event: duel_events(event) for event in ("created", "started", "forfeit")}

    first, _ = await play()
    await first.leave()

    for event, count in before.items():
        assert duel_events(event) == count + 1


# --- Perks: use and payment ---

HINDERING = ["block_word", "knock_out"]


def free_perks(**values: float) -> PerkConfig:
    """Perks that need neither points nor credits."""
    return PerkConfig(**{"block_word_cost": 0, "knock_out_cost": 0, "extra_time_cost": 0, **values})


def board_of(player: Player) -> dict[str, Any]:
    game = player.state["you"]["game"]
    return {field: game[field] for field in ("current_words", "total_score", "lives")}


async def test_perks_are_offered_only_while_playing(make_manager):
    duel = make_manager(countdown_seconds=SOON).create("en")
    first = Player(duel, duel.creator_token).connect()
    second = Player(duel, duel.join()).connect()
    assert first.state["status"] == "countdown"
    assert first.perks is None

    await first.until(lambda: first.state["status"] == "active")
    assert first.perks == {
        "credits": 0,
        "gold_positions": [],
        "blocked": None,
        "knocked_out_seconds": None,
        "offers": {
            "block_word": {"cost": 200, "seconds": 10, "available_in": 0},
            "knock_out": {"cost": 200, "seconds": 5, "available_in": 0},
            "extra_time": {"cost": 200, "seconds": 10, "available_in": 0},
        },
    }

    await first.lose_all_lives()
    assert first.perks is None
    assert second.perks is not None


@pytest.mark.parametrize(("perk", "seconds"), [("block_word", 10), ("knock_out", 5)])
async def test_a_hindering_perk_costs_points_and_both_players_are_told_once(play, perk, seconds):
    first, second = await play()
    await first.guess("matchthree")
    before = board_of(second)

    answer = await first.use(perk)

    assert answer["type"] == "state"
    assert answer["you"]["game"]["total_score"] == 70
    assert answer["you"]["game"]["round_score"] == 0
    assert answer["you"]["perks"]["offers"][perk]["available_in"] == pytest.approx(
        seconds + 10, abs=1
    )
    assert board_of(second) == before
    assert second.state["opponent"]["total_score"] == 70
    await first.guess("nothing")
    assert first.perk_events == [{"perk": perk, "by": "you", "seconds": seconds}]
    assert second.perk_events == [{"perk": perk, "by": "opponent", "seconds": seconds}]


async def test_extra_time_is_visible_to_both_players(play):
    first, second = await play()
    await first.guess("matchthree")

    await first.use("extra_time")

    assert first.state["you"]["game"]["time_remaining"] == pytest.approx(136, abs=1)
    assert second.state["opponent"]["time_remaining"] == pytest.approx(136, abs=1)
    assert second.state["you"]["game"]["time_remaining"] == pytest.approx(120, abs=1)
    assert second.perk_events == [{"perk": "extra_time", "by": "opponent", "seconds": 10}]


async def test_extra_time_moves_the_end_without_client_traffic(play, monkeypatch):
    monkeypatch.setattr(WordManager, "GAME_DURATION", 4 * SOON)
    first, second = await play(perks=free_perks(extra_time_seconds=4 * SOON))

    await first.use("extra_time")

    await second.until(lambda: second.state["you"]["finished"])
    assert first.state["you"]["finished"] is False
    assert (await first.until_result())["reason"] == "score"
    assert first.state["you"]["game"]["time_remaining"] == 0


@pytest.mark.parametrize("perk", [*HINDERING, "extra_time"])
async def test_a_perk_the_player_cannot_pay_changes_nothing(play, perk):
    first, second = await play()
    await first.guess("matchone")
    before = board_of(first), board_of(second), first.perks["credits"]

    assert (await first.use(perk))["code"] == "not_enough_score"

    first.connect()
    second.connect()
    assert (board_of(first), board_of(second), first.perks["credits"]) == before
    assert second.perks["blocked"] is None
    assert second.perks["knocked_out_seconds"] is None
    assert second.perk_events == []


async def test_perk_use_is_counted_by_perk_and_payment(play):
    def count(payment: str) -> float:
        labels = {"perk": "extra_time", "payment": payment}
        return REGISTRY.get_sample_value("game_perks_total", labels) or 0.0

    before = {payment: count(payment) for payment in ("credit", "points")}
    first, _ = await play(perks=PerkConfig(gold_word_every=1))
    await first.guess("matchthree")
    gold = first.perks["gold_positions"]
    await first.guess(f"match at {gold[0]}")
    assert first.perks["credits"] == 1
    score = first.state["you"]["game"]["total_score"]

    await first.use("extra_time")
    assert first.perks["credits"] == 0
    assert first.state["you"]["game"]["total_score"] == score
    await first.use("extra_time")
    assert first.state["you"]["game"]["total_score"] == score - 200
    assert (await first.use("extra_time"))["code"] == "not_enough_score"

    assert {payment: count(payment) - before[payment] for payment in before} == {
        "credit": 1,
        "points": 1,
    }


# --- Perks: Gold Words ---


async def test_both_players_get_the_same_gold_words_after_different_play(play):
    async def gold_words(player: Player, guesses: list[str]) -> set[str]:
        found = set()
        for guess in guesses:
            await player.guess(guess)
            words = player.state["you"]["game"]["current_words"]
            found |= {words[position] for position in player.perks["gold_positions"]}
        return found

    first, second = await play()

    one_by_one = await gold_words(first, ["matchone"] * 24)
    in_threes = await gold_words(second, ["nothing"] + ["matchthree"] * 8)

    assert len(one_by_one) == 3
    assert in_threes == one_by_one


async def test_shuffling_a_gold_word_away_earns_nothing(play):
    first, _ = await play(perks=PerkConfig(gold_word_every=1))
    await first.guess("matchthree")
    assert len(first.perks["gold_positions"]) == 3

    await first.shuffle()

    assert first.perks["credits"] == 0
    assert len(first.perks["gold_positions"]) == 5


async def test_clearing_several_gold_words_earns_a_credit_for_each(play):
    first, second = await play(perks=PerkConfig(gold_word_every=1))
    await first.guess("matchthree")
    gold = " ".join(str(position) for position in first.perks["gold_positions"])

    answer = await first.guess(f"match at {gold}")

    assert answer["you"]["perks"]["credits"] == 3
    assert answer["you"]["game"]["total_score"] == 540
    assert second.perks["credits"] == 0


# --- Perks: Block Word ---


async def test_a_blocked_word_cannot_be_cleared_while_others_can(play):
    first, second = await play(perks=free_perks())
    await first.use("block_word")
    blocked = second.perks["blocked"]
    position, words = blocked["position"], second.state["you"]["game"]["current_words"]
    assert blocked["seconds_remaining"] == pytest.approx(10, abs=1)

    refused = await second.guess(f"match at {position}")
    assert refused["code"] == "word_blocked"
    assert second.state["you"]["game"]["lives"] == 5

    other = (position + 1) % 5
    answer = await second.guess(f"match at {position} {other}")
    game = answer["you"]["game"]
    assert game["removed_words"] == [words[other]]
    assert game["round_score"] == 90
    still_blocked = answer["you"]["perks"]["blocked"]["position"]
    assert game["current_words"][still_blocked] == words[position]


async def test_shuffle_ends_a_block_and_the_opponent_cannot_tell(play):
    first, second = await play(perks=free_perks())
    await second.guess("matchthree")
    await first.use("block_word")

    answer = await second.shuffle()

    assert answer["you"]["perks"]["blocked"] is None
    offer = first.perks["offers"]["block_word"]
    assert offer["available_in"] == pytest.approx(20, abs=1)


async def test_block_word_reveals_nothing_about_the_opponent(play):
    first, second = await play(perks=free_perks(gold_word_every=1))
    await second.guess("matchthree")
    await second.guess("match at 0 1 2 3 4")  # the boards now differ, and Gold Words were cleared
    assert second.perks["credits"] > 0
    own_words = set(first.state["you"]["game"]["current_words"])
    opponent_words = set(second.state["you"]["game"]["current_words"]) - own_words
    assert opponent_words

    answer = await first.use("block_word")
    await second.guess(f"match at {second.perks['blocked']['position']}")

    received = json.dumps(first.messages)
    assert not [word for word in opponent_words if word in received]
    assert answer["perk_event"] == {"perk": "block_word", "by": "you", "seconds": 10}
    assert answer["you"]["perks"]["blocked"] is None
    assert first.perks["credits"] == 0
    assert set(answer["opponent"]) == {
        "joined",
        "connected",
        "finished",
        "total_score",
        "lives",
        "time_remaining",
    }


# --- Perks: Knock-Out ---


async def test_a_knocked_out_player_can_only_leave(play, scores):
    first, second = await play(perks=free_perks())
    await second.guess("matchthree")
    before = board_of(second)

    await first.use("knock_out")

    assert second.perks["knocked_out_seconds"] == pytest.approx(5, abs=1)
    seen = len(scores.seen)
    refused = [await second.guess("matchone"), await second.shuffle()]
    refused += [await second.use(perk) for perk in (*HINDERING, "extra_time")]
    assert [answer["code"] for answer in refused] == ["knocked_out"] * 5
    assert len(scores.seen) == seen
    second.connect()
    assert board_of(second) == before
    assert first.perks["blocked"] is None

    await second.leave()
    assert first.result["outcome"] == "win"


async def test_the_clock_runs_on_during_a_knock_out(play, monkeypatch):
    monkeypatch.setattr(WordManager, "GAME_DURATION", 2 * SOON)
    first, second = await play(perks=free_perks(knock_out_seconds=NEVER))

    await first.use("knock_out")

    assert (await second.until_result())["reason"] == "score"
    assert second.perks is None


# --- Perks: refusals ---


async def test_perks_are_refused_before_the_start_and_after_finishing(make_manager, play):
    duel = make_manager().create("en")
    waiting = Player(duel, duel.creator_token).connect()
    assert (await waiting.use("extra_time"))["code"] == "not_active"

    first, _ = await play(perks=free_perks())
    await first.lose_all_lives()
    assert (await first.use("extra_time"))["code"] == "not_active"


@pytest.mark.parametrize("perk", HINDERING)
@pytest.mark.parametrize("reason", ["disconnected", "finished", "same effect"])
async def test_hindering_perks_are_refused_when_they_cannot_hit(play, perk, reason):
    first, second = await play(perks=free_perks(**{f"{perk}_cost": 90}))
    await first.guess("matchthree")
    points = 270
    if reason == "disconnected":
        second.disconnect()
    elif reason == "finished":
        await second.lose_all_lives()
    else:
        await first.use(perk)
        points -= 90

    assert (await first.use(perk))["code"] == "perk_unavailable"

    assert first.state["you"]["game"]["total_score"] == points
    assert (await first.use("extra_time"))["type"] == "state"


async def test_a_perk_can_be_used_again_after_the_recovery(play):
    config = free_perks(knock_out_seconds=SOON, recovery_seconds=2 * SOON)
    first, second = await play(perks=config)
    await first.use("knock_out")

    await first.until(lambda: first.perks["offers"]["knock_out"]["available_in"] <= 2 * SOON)
    assert second.perks["knocked_out_seconds"] is None
    assert (await first.use("knock_out"))["code"] == "perk_unavailable"

    async with asyncio.timeout(WAIT_LIMIT):
        while (await first.use("knock_out"))["type"] == "error":
            await asyncio.sleep(0)
    assert second.perks["knocked_out_seconds"] > 0


# --- Perks: timing ---


@pytest.mark.parametrize(
    ("perk", "field"), [("block_word", "blocked"), ("knock_out", "knocked_out_seconds")]
)
async def test_an_effect_ends_by_itself_and_the_duel_goes_quiet(play, monkeypatch, perk, field):
    first, second = await play(perks=free_perks(**{f"{perk}_seconds": SOON}))
    await first.use(perk)
    assert second.perks[field] is not None
    told = len(first.messages)

    await second.until(lambda: second.perks[field] is None)

    assert len(first.messages) == told + 1
    # Every turn of the supervisor reads the clocks, so a busy loop would show up here.
    reads = []
    read_clock = WordManager.get_time_remaining
    monkeypatch.setattr(
        WordManager, "get_time_remaining", lambda self: reads.append(1) or read_clock(self)
    )
    for _ in range(5):
        await asyncio.sleep(0)
    reads.clear()
    for _ in range(100):
        await asyncio.sleep(0)
    assert reads == []
    assert len(first.messages) == told + 1
    assert (await second.guess("matchone"))["you"]["game"]["total_score"] == 90


async def test_effects_hit_at_once_while_a_guess_is_being_scored(play, scores):
    first, second = await play(perks=free_perks())
    held = asyncio.create_task(second.guess("hold match at 0 1 2"))
    await scores.wait_for_guess()

    # Without waiting: the opponent's Guess still holds its lock.
    async with asyncio.timeout(WAIT_LIMIT):
        await first.use("block_word")
        await first.use("knock_out")

    assert second.perks["blocked"] is not None
    assert second.perks["knocked_out_seconds"] > 0
    assert not held.done()
    scores.released.set()
    answer = await held
    assert answer["you"]["game"]["total_score"] == 270
    assert len(answer["you"]["game"]["removed_words"]) == 3
    assert answer["you"]["perks"]["knocked_out_seconds"] > 0
    assert (await second.guess("matchone"))["code"] == "knocked_out"


async def test_a_held_guess_clears_a_word_that_was_blocked_meanwhile(play, scores, monkeypatch):
    monkeypatch.setattr("src.game.perks.random.choice", lambda cards: cards[0])
    first, second = await play(perks=free_perks())
    held = asyncio.create_task(second.guess("hold matchone"))
    await scores.wait_for_guess()
    await first.use("block_word")
    assert second.perks["blocked"]["position"] == 0

    scores.released.set()

    answer = await held
    assert answer["you"]["game"]["total_score"] == 90
    assert answer["you"]["perks"]["blocked"] is None


# --- Perks: reconnecting and settings ---


@pytest.mark.parametrize(
    ("lasting", "short"), [("knock_out", "block_word"), ("block_word", "knock_out")]
)
async def test_reconnecting_restores_a_running_effect_without_the_message(play, lasting, short):
    def seconds_left(perk: str) -> float | None:
        if perk == "knock_out":
            return second.perks["knocked_out_seconds"]
        blocked = second.perks["blocked"]
        return blocked and blocked["seconds_remaining"]

    config = free_perks(**{f"{lasting}_seconds": 10, f"{short}_seconds": SOON})
    first, second = await play(perks=config)
    await first.use(lasting)
    await first.use(short)
    before = second.perks
    before_left = seconds_left(lasting)
    second.disconnect()
    second.messages.clear()
    # The end of the short effect shows that time has passed.
    told = len(first.messages)
    await first.until(lambda: len(first.messages) > told)

    second.connect()

    assert before_left - 1 < seconds_left(lasting) < before_left - SOON / 2
    assert seconds_left(short) is None
    assert second.perk_events == []
    if lasting == "block_word":
        assert second.perks["blocked"]["position"] == before["blocked"]["position"]


async def test_an_effect_ends_while_its_player_is_away(play):
    first, second = await play(perks=free_perks(knock_out_seconds=SOON))
    await first.use("knock_out")
    second.disconnect()
    told = len(first.messages)
    await first.until(lambda: len(first.messages) > told)

    second.connect()

    assert second.perks["knocked_out_seconds"] is None


async def test_changed_settings_reach_the_client(play):
    config = PerkConfig(
        block_word_cost=10,
        block_word_seconds=11,
        knock_out_cost=20,
        knock_out_seconds=21,
        extra_time_cost=30,
        extra_time_seconds=31,
        recovery_seconds=40,
    )
    first, second = await play(perks=config)
    await first.guess("matchone")

    for perk in (*HINDERING, "extra_time"):
        await first.use(perk)

    assert first.state["you"]["game"]["total_score"] == 90 - 10 - 20 - 30
    offers = first.perks["offers"]
    assert {perk: (o["cost"], o["seconds"]) for perk, o in offers.items()} == {
        "block_word": (10, 11),
        "knock_out": (20, 21),
        "extra_time": (30, 31),
    }
    assert offers["knock_out"]["available_in"] == pytest.approx(61, abs=1)
    assert [event["seconds"] for event in second.perk_events] == [11, 21, 31]
