"""Perk rules without a duel: earning, paying, effects and their timing."""

import pytest

from src.game.main import WordManager
from src.game.perks import Perk, PerkConfig, PerkUnavailableError, PlayerPerks

NOW = 1000.0
WORDS = {i: f"card{i:02d}" for i in range(40)}
HINDERING = [Perk.BLOCK_WORD, Perk.KNOCK_OUT]


def new_player(
    config: PerkConfig | None = None, words: dict[int, str] = WORDS, points: int = 0
) -> tuple[WordManager, PlayerPerks]:
    manager = WordManager(words)
    manager.init_game(seed="perks")
    manager.total_score = points
    return manager, PlayerPerks(config or PerkConfig(), manager)


def clear_first_word(manager: WordManager) -> set[int]:
    """Clear one Target Word with a Guess and return its card."""
    before = set(manager.current_words)
    manager.process_guess([0.9] + [0.1] * (len(before) - 1), threshold=0.6)
    return before - manager.current_words


# --- Gold Words ---


def test_every_eighth_card_after_the_opening_five_is_gold():
    manager, perks = new_player()
    assert perks.gold_positions == []

    gold = []
    for dealt in range(1, 33):
        before = set(manager.current_words)
        clear_first_word(manager)
        (card,) = manager.current_words - before
        position = list(manager.current_words).index(card)
        if position in perks.gold_positions:
            gold.append(dealt)

    assert gold == [8, 16, 24, 32]


def test_gold_frequency_is_a_setting_and_never_covers_the_opening_five():
    manager, perks = new_player(PerkConfig(gold_word_every=1))
    assert perks.gold_positions == []

    clear_first_word(manager)

    assert len(perks.gold_positions) == 1


def test_each_cleared_gold_word_earns_one_credit():
    manager, perks = new_player(PerkConfig(gold_word_every=1))
    opening_card = clear_first_word(manager)

    perks.collect_gold(opening_card)
    assert perks.credits == 0

    perks.collect_gold(set(manager.current_words))
    assert perks.credits == 1


def test_a_word_shown_twice_is_gold_only_once():
    manager, perks = new_player(PerkConfig(gold_word_every=2), words=dict.fromkeys(range(20), "x"))
    clear_first_word(manager)
    clear_first_word(manager)

    assert manager.get_current_words() == ["x"] * 5
    assert len(perks.gold_positions) == 1


# --- Payment ---


def test_a_credit_is_used_before_points():
    manager, perks = new_player(points=500)
    perks.credits = 1

    assert perks.use(Perk.EXTRA_TIME, None, NOW) == "credit"
    assert (perks.credits, manager.total_score) == (0, 500)

    assert perks.use(Perk.EXTRA_TIME, None, NOW) == "points"
    assert (perks.credits, manager.total_score) == (0, 300)


def test_exactly_the_price_is_enough():
    manager, perks = new_player(points=200)

    perks.use(Perk.EXTRA_TIME, None, NOW)

    assert manager.total_score == 0


@pytest.mark.parametrize("perk", list(Perk))
def test_a_perk_that_cannot_be_paid_changes_nothing(perk):
    manager, perks = new_player(points=199)
    before = manager.bonus_time
    _, opponent = new_player()

    with pytest.raises(ValueError):
        perks.use(perk, opponent, NOW)

    assert (perks.credits, manager.total_score, manager.bonus_time) == (0, 199, before)
    assert opponent.blocked_cards(NOW) == frozenset()
    assert opponent.seconds_left(Perk.KNOCK_OUT, NOW) == 0
    assert opponent.available_in(perk, NOW) == 0


def test_each_price_is_a_separate_setting():
    config = PerkConfig(block_word_cost=1, knock_out_cost=20, extra_time_cost=300)
    manager, perks = new_player(config, points=321)
    _, opponent = new_player(config)

    remaining = []
    for perk in (Perk.BLOCK_WORD, Perk.KNOCK_OUT, Perk.EXTRA_TIME):
        perks.use(perk, opponent, NOW)
        remaining.append(manager.total_score)

    assert remaining == [320, 300, 0]


# --- Effects ---


def test_extra_time_extends_only_the_own_clock():
    manager, perks = new_player(points=200)
    opponent_manager, opponent = new_player()

    perks.use(Perk.EXTRA_TIME, opponent, NOW)

    assert manager.bonus_time == 10
    assert opponent_manager.bonus_time == 0


def test_block_word_blocks_one_card_until_its_end():
    _, perks = new_player(points=200)
    manager, opponent = new_player()

    perks.use(Perk.BLOCK_WORD, opponent, NOW)

    (card,) = opponent.blocked_cards(NOW)
    assert list(manager.current_words)[opponent.blocked_position(NOW)] == card
    assert opponent.seconds_left(Perk.BLOCK_WORD, NOW + 4) == 6
    assert opponent.blocked_cards(NOW + 9.9) == {card}
    # No supervisor has run yet: the current time alone decides.
    assert opponent.blocked_cards(NOW + 10) == frozenset()
    assert opponent.blocked_position(NOW + 10) is None


def test_only_one_of_two_equal_words_is_blocked():
    words = dict.fromkeys(range(10), "x")
    _, perks = new_player(words=words, points=200)
    _, opponent = new_player(words=words)

    perks.use(Perk.BLOCK_WORD, opponent, NOW)

    assert len(opponent.blocked_cards(NOW)) == 1


def test_shuffle_ends_the_block_without_shortening_the_recovery():
    _, perks = new_player(points=200)
    manager, opponent = new_player(points=200)
    perks.use(Perk.BLOCK_WORD, opponent, NOW)

    manager.shuffle_active_words()

    assert opponent.blocked_cards(NOW) == frozenset()
    assert opponent.blocked_position(NOW) is None
    # Anything else would tell the user of the Perk about the Shuffle.
    assert opponent.available_in(Perk.BLOCK_WORD, NOW) == 20
    assert opponent.next_deadline() == NOW + 10


def test_knock_out_lasts_five_seconds():
    _, perks = new_player(points=200)
    _, opponent = new_player()

    perks.use(Perk.KNOCK_OUT, opponent, NOW)

    assert opponent.seconds_left(Perk.KNOCK_OUT, NOW + 4) == 1
    assert opponent.seconds_left(Perk.KNOCK_OUT, NOW + 5) == 0
    assert perks.seconds_left(Perk.KNOCK_OUT, NOW) == 0


# --- Refusals and recovery ---


@pytest.mark.parametrize("perk", HINDERING)
def test_hindering_perks_need_an_opponent_who_can_be_affected(perk):
    manager, perks = new_player(points=200)

    with pytest.raises(PerkUnavailableError):
        perks.use(perk, None, NOW)

    assert manager.total_score == 200


@pytest.mark.parametrize(("perk", "duration"), [(Perk.BLOCK_WORD, 10), (Perk.KNOCK_OUT, 5)])
def test_the_same_effect_is_refused_until_the_recovery_is_over(perk, duration):
    manager, perks = new_player(points=600)
    _, opponent = new_player()
    perks.use(perk, opponent, NOW)

    for later in (0, duration, duration + 9.9):
        with pytest.raises(PerkUnavailableError):
            perks.use(perk, opponent, NOW + later)
    assert manager.total_score == 400
    assert opponent.available_in(perk, NOW + duration) == 10

    perks.use(perk, opponent, NOW + duration + 10)
    assert opponent.seconds_left(perk, NOW + duration + 10) == duration


def test_unavailable_is_reported_before_missing_points():
    _, perks = new_player(points=200)
    _, opponent = new_player()
    perks.use(Perk.KNOCK_OUT, opponent, NOW)

    with pytest.raises(PerkUnavailableError):
        perks.use(Perk.KNOCK_OUT, opponent, NOW)


def test_the_two_effects_may_overlap():
    _, perks = new_player(points=400)
    _, opponent = new_player()

    perks.use(Perk.BLOCK_WORD, opponent, NOW)
    perks.use(Perk.KNOCK_OUT, opponent, NOW + 1)

    assert opponent.blocked_cards(NOW + 1)
    assert opponent.seconds_left(Perk.KNOCK_OUT, NOW + 1) == 5


def test_extra_time_needs_no_recovery():
    manager, perks = new_player(points=400)

    perks.use(Perk.EXTRA_TIME, None, NOW)
    perks.use(Perk.EXTRA_TIME, None, NOW)

    assert manager.bonus_time == 20
    assert perks.available_in(Perk.EXTRA_TIME, NOW) == 0


# --- Deadlines ---


def test_each_effect_ends_once():
    _, perks = new_player(points=400)
    _, opponent = new_player()
    assert opponent.next_deadline() is None
    perks.use(Perk.BLOCK_WORD, opponent, NOW)
    perks.use(Perk.KNOCK_OUT, opponent, NOW)

    assert opponent.next_deadline() == NOW + 5
    assert opponent.end_due_effects(NOW + 4.9) is False
    assert opponent.end_due_effects(NOW + 5) is True
    assert opponent.next_deadline() == NOW + 10
    assert opponent.end_due_effects(NOW + 5) is False
    assert opponent.end_due_effects(NOW + 11) is True
    assert opponent.next_deadline() is None


def test_each_duration_and_the_recovery_are_separate_settings():
    config = PerkConfig(
        block_word_seconds=1, knock_out_seconds=2, extra_time_seconds=3, recovery_seconds=4
    )
    manager, perks = new_player(config, points=600)
    _, opponent = new_player(config)

    for perk in Perk:
        perks.use(perk, opponent, NOW)

    assert opponent.seconds_left(Perk.BLOCK_WORD, NOW) == 1
    assert opponent.seconds_left(Perk.KNOCK_OUT, NOW) == 2
    assert manager.bonus_time == 3
    assert opponent.available_in(Perk.BLOCK_WORD, NOW) == 5
    assert [config.seconds(perk) for perk in Perk] == [1, 2, 3]
