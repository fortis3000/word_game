"""Perk rules of a Live Duel: earning, paying, and effects that end by time alone.

These rules are synchronous and know neither connections nor timers. Methods that depend on
time take ``now``, so an effect is over at its end even if nobody has noticed it yet.

Target Words are identified by card ID, never by text: a Dictionary can hold a word twice.
"""

import random
from collections.abc import Set
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from src.game.main import WordManager


class Perk(StrEnum):
    BLOCK_WORD = "block_word"
    KNOCK_OUT = "knock_out"
    EXTRA_TIME = "extra_time"


Payment = Literal["credit", "points"]


@dataclass(frozen=True)
class PerkConfig:
    """Every tunable value of the Perks. Clients display what the server sends them."""

    block_word_cost: int = 200  # points
    block_word_seconds: float = 10
    knock_out_cost: int = 200
    knock_out_seconds: float = 5
    extra_time_cost: int = 200
    extra_time_seconds: float = 10
    recovery_seconds: float = 10  # after an effect, before the same one can hit again
    gold_word_every: int = 8  # counted in words dealt after the opening ones

    def cost(self, perk: Perk) -> int:
        costs = {
            Perk.BLOCK_WORD: self.block_word_cost,
            Perk.KNOCK_OUT: self.knock_out_cost,
            Perk.EXTRA_TIME: self.extra_time_cost,
        }
        return costs[perk]

    def seconds(self, perk: Perk) -> float:
        """Duration of the effect, or the time gained."""
        seconds = {
            Perk.BLOCK_WORD: self.block_word_seconds,
            Perk.KNOCK_OUT: self.knock_out_seconds,
            Perk.EXTRA_TIME: self.extra_time_seconds,
        }
        return seconds[perk]


class PerkUnavailableError(Exception):
    """The opponent cannot be affected by this Perk right now."""


class PlayerPerks:
    """One player's Perk Credits and Gold Words, and the effects this player is under."""

    def __init__(self, config: PerkConfig, manager: WordManager):
        """Create it right after ``manager.init_game``, while the Deck is still complete."""
        self.credits = 0
        self._config = config
        self._manager = manager
        every = config.gold_word_every
        self._gold_cards = frozenset(manager.deck[every - 1 :: every])
        self._blocked_card: int | None = None
        # Scheduled end of the latest effect of each kind. Kept afterwards for the recovery.
        self._ends: dict[Perk, float] = {}
        self._running: set[Perk] = set()

    # --- Earning and using ---

    @property
    def gold_positions(self) -> list[int]:
        """Positions of the Gold Words in ``get_current_words()``."""
        cards = self._manager.current_words
        return [i for i, card in enumerate(cards) if card in self._gold_cards]

    def collect_gold(self, cleared_cards: Set[int]) -> None:
        """Earn a Perk Credit for each Gold Word cleared by a Guess."""
        self.credits += len(self._gold_cards & cleared_cards)

    def use(self, perk: Perk, opponent: "PlayerPerks | None", now: float) -> Payment:
        """Pay for a Perk and apply it, or raise and change nothing.

        Args:
            opponent: None if the opponent cannot be affected at all

        Raises:
            PerkUnavailableError: If the Perk cannot hit the opponent now.
            ValueError: If the player can pay with neither a credit nor points.
        """
        if perk is Perk.EXTRA_TIME:
            payment = self._pay(perk)
            self._manager.add_time(self._config.seconds(perk))
            return payment

        if opponent is None or opponent.available_in(perk, now) > 0:
            raise PerkUnavailableError
        payment = self._pay(perk)
        opponent._start_effect(perk, now)
        return payment

    def _pay(self, perk: Perk) -> Payment:
        if self.credits > 0:
            self.credits -= 1
            return "credit"
        self._manager.spend_points(self._config.cost(perk))
        return "points"

    # --- Effects on this player ---

    def seconds_left(self, perk: Perk, now: float) -> float:
        """Remaining scheduled time of an effect, 0 if there is none."""
        return max(0.0, self._ends.get(perk, now) - now)

    def available_in(self, perk: Perk, now: float) -> float:
        """Seconds until this Perk can hit this player again.

        Counts from the scheduled end, even if Shuffle ended a block early. Otherwise the
        opponent could notice the Shuffle.
        """
        if perk not in self._ends:
            return 0.0
        return max(0.0, self._ends[perk] + self._config.recovery_seconds - now)

    def blocked_cards(self, now: float) -> frozenset[int]:
        """The blocked card, unless the block is over or the card left the board."""
        card = self._blocked_card
        if card not in self._manager.current_words or not self.seconds_left(Perk.BLOCK_WORD, now):
            return frozenset()
        return frozenset({card})

    def blocked_position(self, now: float) -> int | None:
        """Position of the blocked word in ``get_current_words()``."""
        blocked = self.blocked_cards(now)
        cards = self._manager.current_words
        return next((i for i, card in enumerate(cards) if card in blocked), None)

    def next_deadline(self) -> float | None:
        """When the next effect ends, if any is running."""
        return min((self._ends[perk] for perk in self._running), default=None)

    def end_due_effects(self, now: float) -> bool:
        """Forget the deadlines that have passed. Return True if there were any."""
        due = {perk for perk in self._running if self._ends[perk] <= now}
        self._running -= due
        return bool(due)

    def _start_effect(self, perk: Perk, now: float) -> None:
        self._ends[perk] = now + self._config.seconds(perk)
        self._running.add(perk)
        if perk is Perk.BLOCK_WORD:
            self._blocked_card = random.choice(list(self._manager.current_words))
