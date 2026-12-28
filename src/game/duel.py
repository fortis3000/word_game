"""Live Duel engine: two players, identical Decks, one server-decided result.

This module knows nothing about HTTP or WebSockets. It reaches players through the small
``Connection`` interface, so transport concerns stay in ``src/game/duel_socket.py``.

All state changes happen on one event loop. Only scoring a Guess awaits, and it holds the
seat's lock, so every other method runs without interruption. A Perk therefore pays and takes
effect in one step, and never waits for the lock of the opponent's seat.
"""

import asyncio
import json
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Any, Literal, Protocol

from pydantic import (
    BaseModel,
    Field,
    StrictInt,
    TypeAdapter,
    ValidationError,
    field_validator,
)

from src.game.main import BlockedWordError, GameState, WordGame, WordManager
from src.game.metrics import (
    game_duels_total,
    game_errors_total,
    game_perks_total,
    game_words_submitted_total,
)
from src.game.perks import Perk, PerkConfig, PerkUnavailableError, PlayerPerks
from src.shared.embedding_client import EmbeddingClient
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class DuelConfig:
    """Every timing and capacity limit of a Live Duel."""

    countdown_seconds: float = 3
    grace_seconds: float = 30  # how long a disconnected player may stay away
    invitation_seconds: float = 10 * 60
    retention_seconds: float = 5 * 60  # how long a completed duel can still be read
    max_duels: int = 500
    hello_timeout_seconds: float = 5
    outbox_size: int = 32  # messages waiting for a slow receiver
    inbox_size: int = 16  # commands waiting for a slow Embedding Service
    perks: PerkConfig = PerkConfig()


class CloseCode:
    """WebSocket close codes. Clients must not reconnect after a 44xx code."""

    NORMAL = 1000
    TRY_AGAIN_LATER = 1013
    BAD_TOKEN = 4401
    UNKNOWN_DUEL = 4404
    REPLACED = 4409


class DuelStatus(StrEnum):
    WAITING = "waiting"
    COUNTDOWN = "countdown"
    ACTIVE = "active"
    FINISHED = "finished"


class EndReason(StrEnum):
    SCORE = "score"
    FORFEIT = "forfeit"
    ABANDONED = "abandoned"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


# These duels never produced a game, so there is no result worth keeping.
REMOVED_AT_ONCE = {EndReason.CANCELLED, EndReason.EXPIRED}


class UnsupportedLanguageError(Exception):
    """No Dictionary is loaded for the requested language."""


class DuelCapacityError(Exception):
    """The maximum number of Live Duels exists already."""


class SeatUnavailableError(Exception):
    """The second seat is taken, or the duel no longer waits for players."""


class InvalidTokenError(Exception):
    """The token belongs to no seat of this duel."""


# --- Messages from a player ---


class HelloMessage(BaseModel):
    type: Literal["hello"]
    token: str


class GuessCommand(BaseModel):
    type: Literal["guess"]
    id: StrictInt
    word: str = Field(min_length=1, max_length=100)

    @field_validator("word")
    @classmethod
    def normalize(cls, word: str) -> str:
        word = word.strip().lower()
        if not word:
            raise ValueError("blank guess")
        return word


class ShuffleCommand(BaseModel):
    type: Literal["shuffle"]
    id: StrictInt


class PerkCommand(BaseModel):
    type: Literal["perk"]
    id: StrictInt
    perk: Perk


class LeaveCommand(BaseModel):
    type: Literal["leave"]


PlayCommand = GuessCommand | ShuffleCommand | PerkCommand
Command = PlayCommand | LeaveCommand
_command_adapter: TypeAdapter[Command] = TypeAdapter(
    Annotated[Command, Field(discriminator="type")]
)


# --- Messages to a player ---

ErrorCode = Literal[
    "too_similar",
    "word_blocked",
    "knocked_out",
    "perk_unavailable",
    "not_enough_score",
    "not_active",
    "bad_message",
    "internal_error",
]


class ErrorMessage(BaseModel):
    type: Literal["error"] = "error"
    reply_to: int | None
    code: ErrorCode


class PerkOffer(BaseModel):
    cost: int
    seconds: float
    available_in: float


class BlockedWordView(BaseModel):
    position: int
    seconds_remaining: float


class PerksView(BaseModel):
    """Positions are indexes into ``current_words`` of the same message."""

    credits: int
    gold_positions: list[int]
    blocked: BlockedWordView | None
    knocked_out_seconds: float | None
    offers: dict[Perk, PerkOffer]


class OwnView(BaseModel):
    finished: bool
    game: GameState | None
    perks: PerksView | None


class OpponentView(BaseModel):
    """What a player may know about the opponent. Never add words or guesses here."""

    joined: bool
    connected: bool
    finished: bool
    total_score: int
    lives: int | None
    time_remaining: float | None


class PerkEvent(BaseModel):
    """A Perk that was just used. Never add the blocked word here."""

    perk: Perk
    by: Literal["you", "opponent"]
    seconds: float


class ResultView(BaseModel):
    outcome: Literal["win", "loss", "draw", "none"]
    reason: EndReason
    your_score: int
    opponent_score: int


class StateMessage(BaseModel):
    """The complete view of one player, so a reconnect needs no replay."""

    type: Literal["state"] = "state"
    status: DuelStatus
    lang: str
    countdown_remaining: float | None
    reply_to: int | None
    you: OwnView
    opponent: OpponentView
    perk_event: PerkEvent | None
    result: ResultView | None


# Far above the longest valid Guess, so that huge messages are not even parsed.
MAX_MESSAGE_LENGTH = 4096


def parse_command(text: str | None) -> Command | ErrorMessage:
    """Parse a player's message, or return the error to answer with."""
    if not text or len(text) > MAX_MESSAGE_LENGTH:
        return ErrorMessage(reply_to=None, code="bad_message")
    # Do not log validation errors: they quote the input, which may hold a token.
    try:
        payload = json.loads(text)
    except (ValueError, RecursionError):
        return ErrorMessage(reply_to=None, code="bad_message")
    try:
        return _command_adapter.validate_python(payload)
    except ValidationError:
        command_id = payload.get("id") if isinstance(payload, dict) else None
        reply_to = command_id if type(command_id) is int else None
        return ErrorMessage(reply_to=reply_to, code="bad_message")


class Connection(Protocol):
    """One player's connection. Both methods return at once and never raise."""

    def send(self, message: dict[str, Any]) -> None: ...

    def close(self, code: int) -> None: ...


class _Seat:
    """One player's place in the duel, with their own Game Session."""

    def __init__(self, token: str | None = None):
        self.token = token  # None until somebody joins
        self.connection: Connection | None = None
        self.grace_deadline: float | None = None
        self.game: WordGame | None = None
        self.perks: PlayerPerks | None = None  # exists together with the game
        self.final_state: GameState | None = None
        self.lock = asyncio.Lock()

    @property
    def joined(self) -> bool:
        return self.token is not None

    @property
    def finished(self) -> bool:
        return self.final_state is not None

    def state(self) -> GameState | None:
        """The frozen state of a finished player, else the current one."""
        if self.final_state:
            return self.final_state
        return self.game.get_state() if self.game else None

    def freeze(self) -> None:
        self.final_state = self.state()

    def score(self) -> int:
        state = self.state()
        return state.total_score if state else 0


class Duel:
    """One Live Duel. Create it through ``DuelManager``."""

    def __init__(
        self,
        duel_id: str,
        lang: str,
        words: dict[int, str],
        embedding_client: EmbeddingClient,
        config: DuelConfig,
        on_removed: Callable[["Duel"], None],
    ):
        self.id = duel_id
        self.lang = lang
        self.status = DuelStatus.WAITING
        self._words = words
        self._embedding_client = embedding_client
        self._config = config
        self._on_removed = on_removed
        self._seed = secrets.token_hex(16)
        self._seats = (_Seat(token=_new_token()), _Seat())
        self._invitation_deadline = time.monotonic() + config.invitation_seconds
        self._countdown_deadline: float | None = None
        self._reason: EndReason | None = None
        self._winner: _Seat | None = None
        self._changed = asyncio.Event()
        self._supervisor = asyncio.create_task(self._supervise())

    @property
    def creator_token(self) -> str:
        token = self._seats[0].token
        assert token is not None
        return token

    @property
    def joinable(self) -> bool:
        return self.status is DuelStatus.WAITING and not self._seats[1].joined

    def join(self) -> str:
        """Take the second seat and return its token."""
        if not self.joinable:
            raise SeatUnavailableError
        token = _new_token()
        self._seats[1].token = token
        self._broadcast()
        return token

    def connect(self, token: str, connection: Connection, client_type: str) -> "PlayerLink":
        """Attach a connection to the token's seat, replacing an older connection."""
        seat = self._find_seat(token)
        if seat.connection:
            seat.connection.close(CloseCode.REPLACED)
        seat.connection = connection
        seat.grace_deadline = None

        if self.status is DuelStatus.WAITING and all(s.connection for s in self._seats):
            self.status = DuelStatus.COUNTDOWN
            self._countdown_deadline = time.monotonic() + self._config.countdown_seconds
        self._changed.set()
        self._broadcast()
        return PlayerLink(self, seat, connection, client_type)

    async def shut_down(self) -> None:
        self._supervisor.cancel()
        await asyncio.gather(self._supervisor, return_exceptions=True)

    # --- Called through PlayerLink ---

    def _disconnect(self, seat: _Seat) -> None:
        seat.connection = None
        playing = self.status in (DuelStatus.COUNTDOWN, DuelStatus.ACTIVE) and not seat.finished
        if playing:
            seat.grace_deadline = time.monotonic() + self._config.grace_seconds
        self._changed.set()
        self._broadcast()

    def _leave(self, seat: _Seat) -> None:
        if self.status is DuelStatus.ACTIVE:
            self._finish_expired_games()
        if self.status in (DuelStatus.WAITING, DuelStatus.COUNTDOWN):
            self._finish(EndReason.CANCELLED)
        elif self.status is DuelStatus.ACTIVE and not seat.finished:
            self._finish(EndReason.FORFEIT, winner=self._other(seat))
        self._broadcast()

    async def _play(self, seat: _Seat, link: "PlayerLink", command: PlayCommand) -> None:
        """Run one command. The seat lock keeps scores aligned with the board they are for."""
        async with seat.lock:
            if not link.is_current:
                return
            if self.status is DuelStatus.ACTIVE and self._finish_expired_games():
                self._changed.set()
                self._broadcast()
            if not self._is_playing(seat):
                link.send_error(command.id, "not_active")
                return

            assert seat.game is not None and seat.perks is not None
            now = time.monotonic()
            if seat.perks.seconds_left(Perk.KNOCK_OUT, now) > 0:
                link.send_error(command.id, "knocked_out")
                return
            if isinstance(command, PerkCommand):
                self._use_perk(seat, link, command, now)
                return

            cards = frozenset(seat.game.manager.current_words)
            try:
                if isinstance(command, GuessCommand):
                    game_words_submitted_total.labels(client_type=link.client_type).inc()
                    logger.info(
                        "Word submitted",
                        extra={"word": command.word, "client_type": link.client_type},
                    )
                    # An effect that starts while this Guess is being scored does not affect it.
                    blocked = seat.perks.blocked_cards(now)
                    state = await seat.game.play_round(command.word, blocked_ids=blocked)
                    seat.perks.collect_gold(cards - seat.game.manager.current_words)
                else:
                    state = await seat.game.shuffle_words()
            except BlockedWordError:
                link.send_error(command.id, "word_blocked")
                return
            except ValueError:
                if isinstance(command, ShuffleCommand):
                    link.send_error(command.id, "not_enough_score")
                    return
                game_errors_total.labels(
                    error_type="invalid_move", client_type=link.client_type
                ).inc()
                link.send_error(command.id, "too_similar")
                return
            except Exception as e:
                logger.error(f"Error in Live Duel command: {e}", extra={"duel_id": self.id})
                game_errors_total.labels(
                    error_type="internal_error", client_type=link.client_type
                ).inc()
                link.send_error(command.id, "internal_error")
                return

            if not self._is_playing(seat):
                # The player finished while this Guess was being scored: the frozen score stands.
                link.send_error(command.id, "not_active")
                return
            self._finish_expired_games()
            self._changed.set()
            self._broadcast(acting=seat, reply_to=command.id, round_state=state)

    def _use_perk(self, seat: _Seat, link: "PlayerLink", command: PerkCommand, now: float) -> None:
        """Pay and apply in one step. Must not await, nor touch the opponent's board."""
        assert seat.perks is not None
        opponent = self._other(seat)
        reachable = opponent.connection is not None and self._is_playing(opponent)
        try:
            payment = seat.perks.use(command.perk, opponent.perks if reachable else None, now)
        except PerkUnavailableError:
            link.send_error(command.id, "perk_unavailable")
            return
        except ValueError:
            link.send_error(command.id, "not_enough_score")
            return
        game_perks_total.labels(perk=command.perk.value, payment=payment).inc()
        logger.info(
            "Perk used",
            extra={"duel_id": self.id, "perk": command.perk.value, "payment": payment},
        )
        self._changed.set()
        self._broadcast(acting=seat, reply_to=command.id, perk=command.perk)

    # --- Rules ---

    def _is_playing(self, seat: _Seat) -> bool:
        return self.status is DuelStatus.ACTIVE and not seat.finished

    def _other(self, seat: _Seat) -> _Seat:
        first, second = self._seats
        return second if seat is first else first

    def _find_seat(self, token: str) -> _Seat:
        for seat in self._seats:
            # Compare bytes: compare_digest refuses non-ASCII strings.
            if seat.token and secrets.compare_digest(seat.token.encode(), token.encode()):
                return seat
        raise InvalidTokenError

    def _start(self) -> None:
        """Deal both boards and start both clocks in one step, without awaiting."""
        managers = [WordManager(self._words) for _ in self._seats]
        for manager in managers:
            manager.init_game(seed=self._seed)
        for seat, manager in zip(self._seats, managers):
            seat.game = WordGame(manager, self._embedding_client)
            seat.perks = PlayerPerks(self._config.perks, manager)
        self.status = DuelStatus.ACTIVE
        game_duels_total.labels(event="started").inc()

    def _finish_expired_games(self) -> bool:
        """Freeze every player whose Game Session is over. Return True if anyone finished."""
        newly_finished = False
        for seat in self._seats:
            if not seat.finished and seat.game and seat.game.get_state().game_over:
                seat.freeze()
                newly_finished = True
        if all(seat.finished for seat in self._seats):
            self._finish(EndReason.SCORE)
        return newly_finished

    def _finish(self, reason: EndReason, winner: _Seat | None = None) -> None:
        if self.status is DuelStatus.FINISHED:
            return
        for seat in self._seats:
            seat.freeze()
        if reason is EndReason.SCORE:
            first, second = self._seats
            if first.score() != second.score():
                winner = max(self._seats, key=_Seat.score)
        self._reason = reason
        self._winner = winner
        self.status = DuelStatus.FINISHED
        self._changed.set()
        game_duels_total.labels(event=reason.value).inc()
        logger.info("Live Duel finished", extra={"duel_id": self.id, "reason": reason.value})

    def _apply_deadlines(self, now: float) -> bool:
        """Do everything that is due. Return True if players need an update."""
        if self.status is DuelStatus.WAITING and now >= self._invitation_deadline:
            self._finish(EndReason.EXPIRED)
            return True
        if self.status is DuelStatus.COUNTDOWN and now >= (self._countdown_deadline or 0):
            self._start()
            return True
        if self.status is not DuelStatus.ACTIVE:
            return False

        # Clocks come first: a disconnected player whose time ran out keeps their score.
        changed = self._finish_expired_games()
        for seat in self._seats:
            if self._is_playing(seat) and seat.perks and seat.perks.end_due_effects(now):
                changed = True
        for seat in self._seats:
            if not self._is_playing(seat) or seat.grace_deadline is None:
                continue
            if now < seat.grace_deadline:
                continue
            opponent = self._other(seat)
            if opponent.connection or opponent.finished:
                self._finish(EndReason.FORFEIT, winner=opponent)
            else:
                self._finish(EndReason.ABANDONED)
            return True
        return changed

    def _next_deadline(self, now: float) -> float:
        if self.status is DuelStatus.WAITING:
            return self._invitation_deadline
        if self.status is DuelStatus.COUNTDOWN:
            return self._countdown_deadline or now
        deadlines = []
        for seat in self._seats:
            if seat.game and not seat.finished:
                deadlines.append(now + seat.game.manager.get_time_remaining())
                if seat.grace_deadline is not None:
                    deadlines.append(seat.grace_deadline)
                effect_end = seat.perks.next_deadline() if seat.perks else None
                if effect_end is not None:
                    deadlines.append(effect_end)
        return min(deadlines, default=now)

    async def _supervise(self) -> None:
        """Drive the duel by time alone, then remove it. Never leaves a duel behind."""
        try:
            try:
                await self._run_until_finished()
            except Exception:
                logger.exception("Live Duel supervisor failed", extra={"duel_id": self.id})
                self._finish(EndReason.ABANDONED)
                self._broadcast()
            if self._reason not in REMOVED_AT_ONCE:
                await asyncio.sleep(self._config.retention_seconds)
        finally:
            self._on_removed(self)
            for seat in self._seats:
                if seat.connection:
                    seat.connection.close(CloseCode.NORMAL)

    async def _run_until_finished(self) -> None:
        while self.status is not DuelStatus.FINISHED:
            self._changed.clear()
            now = time.monotonic()
            if self._apply_deadlines(now):
                self._broadcast()
                continue
            try:
                # Any change can move the next deadline, for example Bonus Time or a Perk.
                async with asyncio.timeout(max(0.0, self._next_deadline(now) - now)):
                    await self._changed.wait()
            except TimeoutError:
                pass

    # --- Views ---

    def _broadcast(
        self,
        acting: _Seat | None = None,
        reply_to: int | None = None,
        round_state: GameState | None = None,
        perk: Perk | None = None,
    ) -> None:
        """Send every connected player their own view. Only ``acting`` sees round details.

        ``perk`` is the Perk that ``acting`` just used. Both players are told.
        """
        for seat in self._seats:
            if not seat.connection:
                continue
            if seat is acting:
                message = self._view(seat, reply_to, round_state)
            else:
                message = self._view(seat)
            if perk:
                message.perk_event = PerkEvent(
                    perk=perk,
                    by="you" if seat is acting else "opponent",
                    seconds=self._config.perks.seconds(perk),
                )
            seat.connection.send(message.model_dump(mode="json"))

    def _view(
        self, seat: _Seat, reply_to: int | None = None, round_state: GameState | None = None
    ) -> StateMessage:
        opponent = self._other(seat)
        opponent_state = opponent.state()
        countdown_remaining = None
        if self.status is DuelStatus.COUNTDOWN and self._countdown_deadline is not None:
            countdown_remaining = max(0.0, self._countdown_deadline - time.monotonic())
        return StateMessage(
            status=self.status,
            lang=self.lang,
            countdown_remaining=countdown_remaining,
            reply_to=reply_to,
            you=OwnView(
                finished=seat.finished,
                game=round_state or seat.state(),
                perks=self._perks_view(seat),
            ),
            opponent=OpponentView(
                joined=opponent.joined,
                connected=opponent.connection is not None,
                finished=opponent.finished,
                total_score=opponent.score(),
                lives=opponent_state.lives if opponent_state else None,
                time_remaining=opponent_state.time_remaining if opponent_state else None,
            ),
            perk_event=None,
            result=self._result_for(seat),
        )

    def _perks_view(self, seat: _Seat) -> PerksView | None:
        opponent = self._other(seat)
        if not self._is_playing(seat) or seat.perks is None or opponent.perks is None:
            return None
        now = time.monotonic()
        config = self._config.perks
        position = seat.perks.blocked_position(now)
        blocked = None
        if position is not None:
            seconds = seat.perks.seconds_left(Perk.BLOCK_WORD, now)
            blocked = BlockedWordView(position=position, seconds_remaining=seconds)
        return PerksView(
            credits=seat.perks.credits,
            gold_positions=seat.perks.gold_positions,
            blocked=blocked,
            knocked_out_seconds=seat.perks.seconds_left(Perk.KNOCK_OUT, now) or None,
            offers={
                perk: PerkOffer(
                    cost=config.cost(perk),
                    seconds=config.seconds(perk),
                    available_in=opponent.perks.available_in(perk, now),
                )
                for perk in Perk
            },
        )

    def _result_for(self, seat: _Seat) -> ResultView | None:
        if self._reason is None:
            return None
        if self._winner:
            outcome = "win" if self._winner is seat else "loss"
        else:
            outcome = "draw" if self._reason is EndReason.SCORE else "none"
        return ResultView(
            outcome=outcome,
            reason=self._reason,
            your_score=seat.score(),
            opponent_score=self._other(seat).score(),
        )


class PlayerLink:
    """A player's hold on their seat through one connection.

    Once a newer connection takes the seat, every method does nothing.
    """

    def __init__(self, duel: Duel, seat: _Seat, connection: Connection, client_type: str):
        self._duel = duel
        self._seat = seat
        self._connection = connection
        self.client_type = client_type

    @property
    def is_current(self) -> bool:
        return self._seat.connection is self._connection

    async def handle(self, command: Command) -> None:
        """Run one command and answer it. ``leave`` takes effect without awaiting."""
        if isinstance(command, LeaveCommand):
            if self.is_current:
                self._duel._leave(self._seat)
            return
        await self._duel._play(self._seat, self, command)

    def send_error(self, reply_to: int, code: ErrorCode) -> None:
        self._connection.send(ErrorMessage(reply_to=reply_to, code=code).model_dump(mode="json"))

    def disconnect(self) -> None:
        """Report that the connection is gone."""
        if self.is_current:
            self._duel._disconnect(self._seat)


class DuelManager:
    """Creates, finds and removes the Live Duels of this process."""

    def __init__(
        self,
        dictionaries: dict[str, dict[int, str]],
        embedding_client: EmbeddingClient,
        config: DuelConfig | None = None,
    ):
        self.config = config or DuelConfig()
        self._dictionaries = dictionaries
        self._embedding_client = embedding_client
        self._duels: dict[str, Duel] = {}

    def create(self, lang: str) -> Duel:
        """Create a duel whose first seat belongs to the holder of ``creator_token``."""
        words = self._dictionaries.get(lang)
        if not words:
            raise UnsupportedLanguageError
        if len(self._duels) >= self.config.max_duels:
            raise DuelCapacityError
        duel = Duel(
            duel_id=secrets.token_hex(8),
            lang=lang,
            words=words,
            embedding_client=self._embedding_client,
            config=self.config,
            on_removed=self._remove,
        )
        self._duels[duel.id] = duel
        game_duels_total.labels(event="created").inc()
        return duel

    def get(self, duel_id: str) -> Duel | None:
        return self._duels.get(duel_id)

    async def shut_down(self) -> None:
        for duel in list(self._duels.values()):
            await duel.shut_down()
        # A supervisor cancelled before its first step never reaches its own cleanup.
        self._duels.clear()

    def _remove(self, duel: Duel) -> None:
        self._duels.pop(duel.id, None)


def _new_token() -> str:
    return secrets.token_urlsafe(32)
