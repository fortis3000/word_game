from unittest.mock import AsyncMock, MagicMock

import pytest

from src.game.main import BlockedWordError, GameState, WordGame, WordManager
from src.shared.embedding_client import EmbeddingClient
from tests.support.clock import FakeClock

# Constants for testing
TEST_TARGET_WORDS_COUNT = 5
TEST_SIMILARITY_THRESHOLD = 0.6
TEST_MAX_REMOVE = 3
TEST_SIMILARITY_HIGH = 0.9
TEST_SIMILARITY_MEDIUM = 0.8
TEST_SIMILARITY_LOW = 0.1
TEST_SIMILARITY_BELOW_THRESHOLD = 0.4
TEST_SIMILARITY_THRESHOLD_ALT = 0.7
TEST_TWO_WORDS = 2
TEST_ONE_WORD = 1
TEST_THREE_WORDS = 3
TEST_EIGHT_WORDS = 8
TEST_SIMILARITY_0_3 = 0.3
TEST_SIMILARITY_0_2 = 0.2
TEST_SIMILARITY_0_5 = 0.5


# Fixture for a sample words dictionary
@pytest.fixture
def sample_words():
    return {
        0: "apple",
        1: "banana",
        2: "orange",
        3: "grape",
        4: "strawberry",
        5: "blueberry",
        6: "raspberry",
        7: "pineapple",
        8: "mango",
        9: "kiwi",
    }


@pytest.fixture
def clock(monkeypatch):
    fake = FakeClock()
    monkeypatch.setattr("src.game.main.time", fake)
    return fake


# --- Tests for WordManager class ---
def test_word_manager_init(sample_words):
    manager = WordManager(sample_words, target_words_count=TEST_TARGET_WORDS_COUNT)
    assert manager.all_words == sample_words
    assert manager.target_words_count == TEST_TARGET_WORDS_COUNT
    assert manager.total_score == 0
    assert manager.lives == 5
    assert not manager.current_words
    assert not manager.seen_words


def test_word_manager_get_available_words(sample_words):
    manager = WordManager(sample_words)
    manager.seen_words.add(0)  # 'apple'
    available = manager.get_available_words()
    assert 0 not in available
    assert 1 in available


def test_word_manager_init_game(sample_words):
    manager = WordManager(sample_words, target_words_count=TEST_TARGET_WORDS_COUNT)
    manager.init_game(seed=42)
    assert len(manager.current_words) == TEST_TARGET_WORDS_COUNT
    assert manager.current_words.issubset(set(sample_words.keys()))
    assert manager.current_words == manager.seen_words


def test_word_manager_init_game_not_enough_words(sample_words):
    manager = WordManager(
        {0: "one", 1: "two"},
        target_words_count=TEST_TARGET_WORDS_COUNT,
    )
    manager.init_game()
    assert len(manager.current_words) == TEST_TWO_WORDS
    assert len(manager.seen_words) == TEST_TWO_WORDS


def test_word_manager_init_game_no_words_available():
    manager = WordManager({}, target_words_count=TEST_TARGET_WORDS_COUNT)
    with pytest.raises(ValueError, match="No words available to start the game!"):
        manager.init_game()


def test_word_manager_get_current_words(sample_words):
    manager = WordManager(sample_words)
    manager.current_words = {0, 1}
    assert manager.get_current_words() == ["apple", "banana"]


def test_word_manager_process_guess(sample_words):
    manager = WordManager(sample_words, target_words_count=TEST_TARGET_WORDS_COUNT)
    manager.init_game(seed=42)
    manager.current_words = {
        0,
        1,
        2,
        3,
        4,
    }  # apple, banana, orange, grape, strawberry
    remaining_ids = [5, 6, 7, 8, 9]
    manager.deck = remaining_ids

    manager.seen_words = {
        0,
        1,
        2,
        3,
        4,
    }

    # Similarities: apple (0.9), banana (0.8), orange (0.1)
    similarities = [
        TEST_SIMILARITY_HIGH,
        TEST_SIMILARITY_MEDIUM,
        TEST_SIMILARITY_LOW,
        TEST_SIMILARITY_LOW,
        TEST_SIMILARITY_LOW,
    ]
    removed, added, round_score = manager.process_guess(
        similarities, threshold=TEST_SIMILARITY_THRESHOLD_ALT, max_remove=TEST_ONE_WORD
    )

    assert removed == ["apple"]
    assert len(added) == TEST_ONE_WORD
    assert len(manager.current_words) == TEST_TARGET_WORDS_COUNT
    assert "apple" not in manager.get_current_words()
    assert "banana" in manager.get_current_words()
    assert "orange" in manager.get_current_words()
    assert set(manager.get_current_words()).isdisjoint(set(removed))
    assert set(manager.get_current_words()).issuperset(set(added))
    assert round_score == int(TEST_SIMILARITY_HIGH * 100)
    assert manager.total_score == int(TEST_SIMILARITY_HIGH * 100)


def test_word_manager_process_guess_max_remove_limit(sample_words):
    manager = WordManager(sample_words, target_words_count=TEST_TARGET_WORDS_COUNT)
    manager.init_game(seed=42)
    manager.current_words = {
        0,
        1,
        2,
        3,
        4,
    }  # apple, banana, orange, grape, strawberry
    remaining_ids = [5, 6, 7, 8, 9]
    manager.deck = remaining_ids

    manager.seen_words = {
        0,
        1,
        2,
        3,
        4,
    }

    # Similarities: apple (0.9), banana (0.8), orange (0.7)
    similarities = [
        TEST_SIMILARITY_HIGH,
        TEST_SIMILARITY_MEDIUM,
        TEST_SIMILARITY_THRESHOLD_ALT,
        TEST_SIMILARITY_LOW,
        TEST_SIMILARITY_LOW,
    ]
    removed, added, round_score = manager.process_guess(
        similarities, threshold=TEST_SIMILARITY_THRESHOLD, max_remove=TEST_TWO_WORDS
    )

    assert len(removed) == TEST_TWO_WORDS
    assert "apple" in removed
    assert "banana" in removed
    assert len(added) == TEST_TWO_WORDS
    assert len(manager.current_words) == TEST_TARGET_WORDS_COUNT
    assert round_score == int(TEST_SIMILARITY_HIGH * 100) + int(TEST_SIMILARITY_MEDIUM * 100)
    assert manager.total_score == int(TEST_SIMILARITY_HIGH * 100) + int(
        TEST_SIMILARITY_MEDIUM * 100
    )


def test_word_manager_process_guess_below_threshold(sample_words):
    manager = WordManager(sample_words, target_words_count=TEST_TARGET_WORDS_COUNT)
    manager.init_game(seed=42)
    original_words = {
        0,
        1,
        2,
        3,
        4,
    }
    manager.current_words = original_words.copy()  # apple, banana, orange, grape, strawberry
    manager.seen_words = original_words.copy()

    # Similarities: apple (0.4), banana (0.3), orange (0.2)
    similarities = [
        TEST_SIMILARITY_BELOW_THRESHOLD,
        TEST_SIMILARITY_0_3,
        TEST_SIMILARITY_0_2,
        TEST_SIMILARITY_LOW,
        TEST_SIMILARITY_LOW,
    ]
    removed, added, round_score = manager.process_guess(
        similarities, threshold=TEST_SIMILARITY_0_5, max_remove=TEST_MAX_REMOVE
    )

    assert not removed
    assert not added
    assert len(manager.current_words) == TEST_TARGET_WORDS_COUNT
    assert manager.current_words == original_words
    assert round_score == 0
    assert manager.total_score == 0
    assert manager.lives == 4


def manager_holding_first_five(sample_words, deck):
    manager = WordManager(sample_words, target_words_count=TEST_TARGET_WORDS_COUNT)
    manager.init_game(seed=42)
    manager.current_words = {0, 1, 2, 3, 4}
    manager.seen_words = {0, 1, 2, 3, 4}
    manager.deck = deck
    return manager


def test_word_manager_refills_cleared_slots_from_the_deck(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[5, 6, 7])

    removed, added, _ = manager.process_guess([0.9, 0.9, 0.9, 0.1, 0.1], threshold=0.6)

    assert len(removed) == TEST_THREE_WORDS
    assert sorted(added) == ["blueberry", "pineapple", "raspberry"]
    assert len(manager.current_words) == TEST_TARGET_WORDS_COUNT
    assert len(manager.seen_words) == TEST_EIGHT_WORDS


def test_word_manager_adds_no_words_when_none_are_cleared(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[5, 6, 7])

    _, added, _ = manager.process_guess([0.1] * 5, threshold=0.6)

    assert added == []
    assert manager.current_words == {0, 1, 2, 3, 4}


def test_word_manager_adds_no_words_from_an_empty_deck(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[])

    removed, added, _ = manager.process_guess([0.9, 0.1, 0.1, 0.1, 0.1], threshold=0.6)

    assert removed == ["apple"]
    assert added == []
    assert len(manager.current_words) == 4


def test_word_manager_is_game_over(sample_words):
    manager = WordManager(sample_words, target_words_count=TEST_ONE_WORD)
    manager.current_words = {0}
    manager.seen_words = set(sample_words.keys())  # All words seen

    # Deck is empty by default in init, so deck empty = True.
    # Current words not empty. -> Game Over False.
    assert not manager.is_game_over()

    # Now clear current words
    manager.current_words = set()
    assert manager.is_game_over()

    # If deck has words
    manager.deck = [1]
    manager.current_words = set()
    assert not manager.is_game_over()


def test_word_manager_is_game_over_lives(sample_words):
    manager = WordManager(sample_words, target_words_count=TEST_TARGET_WORDS_COUNT)
    manager.init_game(seed=42)
    assert not manager.is_game_over()
    manager.lives = 0
    assert manager.is_game_over()


def test_word_manager_process_guess_success_lives_unchanged(sample_words):
    manager = WordManager(sample_words, target_words_count=TEST_TARGET_WORDS_COUNT)
    manager.init_game(seed=42)
    manager.current_words = {0}  # apple

    similarities = [TEST_SIMILARITY_HIGH]  # 0.9 > 0.6

    initial_lives = manager.lives
    manager.process_guess(similarities, threshold=0.6)

    assert manager.lives == initial_lives


def test_word_manager_bonus_time_is_two_seconds_per_cleared_word(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[5, 6, 7])

    manager.process_guess([0.9, 0.9, 0.1, 0.1, 0.1], threshold=0.6)

    assert manager.get_time_remaining() == 124


@pytest.mark.parametrize("score", [0.981, 1.0])
def test_word_manager_rejects_a_guess_above_0_98(sample_words, score):
    manager = manager_holding_first_five(sample_words, deck=[5, 6, 7])

    with pytest.raises(ValueError, match="too similar"):
        manager.process_guess([score, 0.9, 0.1, 0.1, 0.1], threshold=0.6)

    assert manager.current_words == {0, 1, 2, 3, 4}
    assert manager.total_score == 0
    assert manager.lives == 5


def test_word_manager_accepts_a_guess_scoring_exactly_0_98(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[5])

    removed, _, round_score = manager.process_guess([0.98, 0.1, 0.1, 0.1, 0.1], threshold=0.6)

    assert removed == ["apple"]
    assert round_score == 98


def test_word_manager_timer_stops_while_paused(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[])
    clock.advance(10)
    manager.pause_game()
    clock.advance(30)
    assert manager.get_time_remaining() == 110

    manager.pause_game()  # pausing twice keeps the first pause start
    clock.advance(20)
    manager.resume_game()
    clock.advance(5)

    assert manager.get_time_remaining() == 105


def test_word_manager_ignores_guesses_after_time_is_up(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[5])
    clock.advance(121)

    assert manager.process_guess([0.9, 0.1, 0.1, 0.1, 0.1]) == ([], [], 0)
    assert manager.get_time_remaining() == 0
    assert manager.lives == 5
    assert manager.is_game_over()


def test_word_manager_clears_a_word_scoring_exactly_the_threshold(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[5])

    removed, _, round_score = manager.process_guess([0.6, 0.1, 0.1, 0.1, 0.1], threshold=0.6)

    assert removed == ["apple"]
    assert round_score == 60
    assert manager.lives == 5


def test_word_manager_total_score_and_bonus_time_add_up_over_guesses(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[])

    # Scores pair with whichever words are still held, so only the first slot matches.
    manager.process_guess([0.9, 0.1, 0.1, 0.1, 0.1], threshold=0.6)
    manager.process_guess([0.8, 0.1, 0.1, 0.1], threshold=0.6)

    assert manager.total_score == 170
    assert manager.get_time_remaining() == 124


def test_word_manager_paused_time_adds_up_over_several_pauses(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[])
    for paused_for in (30, 40):
        clock.advance(10)
        manager.pause_game()
        clock.advance(paused_for)
        manager.resume_game()

    assert manager.get_time_remaining() == 100


def test_word_manager_resume_without_a_pause_has_no_effect(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[])
    clock.advance(10)
    manager.resume_game()
    assert manager.get_time_remaining() == 110

    manager.pause_game()
    clock.advance(30)
    manager.resume_game()
    clock.advance(5)
    manager.resume_game()

    assert manager.get_time_remaining() == 105


def test_word_manager_deals_five_target_words_by_default(sample_words):
    manager = WordManager(sample_words)
    manager.init_game(seed=42)

    assert len(manager.get_current_words()) == 5


def test_word_manager_truncates_score_points(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[])

    _, _, round_score = manager.process_guess([0.755, 0.1, 0.1, 0.1, 0.1], threshold=0.6)

    assert round_score == 75


def test_word_manager_accepts_a_guess_with_less_than_a_second_left(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[])
    clock.advance(119.5)

    assert not manager.is_game_over()
    removed, _, _ = manager.process_guess([0.9, 0.1, 0.1, 0.1, 0.1], threshold=0.6)

    assert removed == ["apple"]


def test_word_manager_added_time_extends_the_clock_repeatedly(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[])

    manager.add_time(10)
    manager.add_time(5)

    assert manager.get_time_remaining() == 135


def test_word_manager_spends_points_down_to_exactly_zero(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[])
    manager.total_score = 350

    manager.spend_points(150)
    assert manager.total_score == 200
    manager.spend_points(200)
    assert manager.total_score == 0


def test_word_manager_refuses_to_spend_more_points_than_there_are(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[])
    manager.total_score = 199

    with pytest.raises(ValueError, match="Not enough score"):
        manager.spend_points(200)

    assert manager.total_score == 199


def test_word_manager_blocked_word_stays_while_other_matches_clear(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[5, 6, 7, 8])

    # The blocked word matches best and must not use up one of the three removals.
    removed, added, round_score = manager.process_guess(
        [0.95, 0.9, 0.8, 0.7, 0.1], threshold=0.6, blocked_ids=frozenset({0})
    )

    assert sorted(removed) == ["banana", "grape", "orange"]
    assert len(added) == 3
    assert 0 in manager.current_words
    assert round_score == 90 + 80 + 70
    assert manager.get_time_remaining() == 126
    assert manager.lives == 5


def test_word_manager_guess_matching_only_the_blocked_word_changes_nothing(sample_words, clock):
    manager = manager_holding_first_five(sample_words, deck=[5, 6, 7])

    with pytest.raises(BlockedWordError):
        manager.process_guess([0.6, 0.1, 0.1, 0.1, 0.1], threshold=0.6, blocked_ids=frozenset({0}))

    assert manager.current_words == {0, 1, 2, 3, 4}
    assert (manager.lives, manager.total_score) == (5, 0)
    assert manager.get_time_remaining() == 120
    assert manager.deck == [5, 6, 7]


def test_word_manager_guess_missing_the_blocked_word_too_costs_a_life(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[5, 6, 7])

    manager.process_guess([0.1] * 5, threshold=0.6, blocked_ids=frozenset({0}))

    assert manager.lives == 4


def test_word_manager_blocked_word_itself_is_still_too_similar(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[5, 6, 7])

    with pytest.raises(ValueError, match="too similar"):
        manager.process_guess([1.0, 0.1, 0.1, 0.1, 0.1], threshold=0.6, blocked_ids=frozenset({0}))


@pytest.mark.asyncio
async def test_word_game_shuffle_reports_no_round_score(sample_words):
    manager = manager_holding_first_five(sample_words, deck=[5, 6, 7, 8, 9])
    manager.total_score = 200
    game = WordGame(manager, AsyncMock(spec=EmbeddingClient))

    state = await game.shuffle_words()

    assert state.round_score == 0


# --- Tests for WordGame class ---
@pytest.fixture
def mock_embedding_client():
    mock_client = AsyncMock(spec=EmbeddingClient)
    mock_client.get_similarities.return_value = [
        TEST_SIMILARITY_HIGH,
        TEST_SIMILARITY_MEDIUM,
        TEST_SIMILARITY_LOW,
    ]  # Default return
    return mock_client


@pytest.fixture
def mock_word_manager(sample_words):
    manager = MagicMock(spec=WordManager)
    manager.all_words = sample_words
    manager.get_current_words.return_value = ["apple", "banana", "orange"]
    manager.process_guess.return_value = (["apple"], ["grape"], 90)
    manager.total_score = 90
    manager.lives = 5
    manager.is_game_over.return_value = False
    return manager


def test_word_game_init(mock_word_manager, mock_embedding_client):
    game = WordGame(
        mock_word_manager,
        mock_embedding_client,
        similarity_threshold=TEST_SIMILARITY_THRESHOLD,
    )
    assert game.manager == mock_word_manager
    assert game.embedding_client == mock_embedding_client
    assert game.threshold == TEST_SIMILARITY_THRESHOLD


@pytest.mark.asyncio
async def test_word_game_calculate_similarities(mock_embedding_client):
    # Create a dummy WordManager, not strictly needed for this test but for WordGame init
    manager = MagicMock(spec=WordManager)
    game = WordGame(manager, mock_embedding_client)

    user_word = "fruit"
    target_words = ["apple", "banana"]
    mock_embedding_client.get_similarities.return_value = [
        TEST_SIMILARITY_THRESHOLD_ALT,
        TEST_SIMILARITY_THRESHOLD,
    ]
    similarities = await game.calculate_similarities(user_word, target_words)
    assert similarities == [TEST_SIMILARITY_THRESHOLD_ALT, TEST_SIMILARITY_THRESHOLD]
    mock_embedding_client.get_similarities.assert_called_once_with(user_word, target_words)


@pytest.mark.asyncio
async def test_word_game_play_round(mock_word_manager, mock_embedding_client):
    game = WordGame(
        mock_word_manager,
        mock_embedding_client,
        similarity_threshold=TEST_SIMILARITY_THRESHOLD,
    )
    user_word = "test_word"

    # Set up mock returns for a specific scenario
    mock_word_manager.get_current_words.side_effect = [
        ["apple", "banana", "orange"],  # First call in calculate_similarities
        ["banana", "orange", "grape"],  # Second call after process_guess
    ]
    mock_embedding_client.get_similarities.return_value = [
        TEST_SIMILARITY_HIGH,
        TEST_SIMILARITY_MEDIUM,
        TEST_SIMILARITY_LOW,
    ]
    mock_word_manager.process_guess.return_value = (["apple"], ["grape"], 90)
    mock_word_manager.total_score = 90
    mock_word_manager.is_game_over.return_value = False

    game_state = await game.play_round(user_word)

    mock_word_manager.get_current_words.assert_called()
    mock_embedding_client.get_similarities.assert_called_once_with(
        user_word, ["apple", "banana", "orange"]
    )
    mock_word_manager.process_guess.assert_called_once_with(
        [TEST_SIMILARITY_HIGH, TEST_SIMILARITY_MEDIUM, TEST_SIMILARITY_LOW],
        threshold=TEST_SIMILARITY_THRESHOLD,
        blocked_ids=frozenset(),
    )
    mock_word_manager.is_game_over.assert_called_once()

    assert isinstance(game_state, GameState)
    assert game_state.current_words == ["banana", "orange", "grape"]
    assert game_state.removed_words == ["apple"]
    assert game_state.added_words == ["grape"]
    assert game_state.similarities == {
        "apple": TEST_SIMILARITY_HIGH,
        "banana": TEST_SIMILARITY_MEDIUM,
        "orange": TEST_SIMILARITY_LOW,
    }
    assert game_state.round_score == 90
    assert game_state.total_score == 90
    assert not game_state.game_over


@pytest.mark.asyncio
async def test_word_game_play_round_game_over(mock_word_manager, mock_embedding_client):
    game = WordGame(
        mock_word_manager,
        mock_embedding_client,
        similarity_threshold=TEST_SIMILARITY_THRESHOLD,
    )
    user_word = "test_word"

    mock_word_manager.get_current_words.side_effect = [
        ["apple", "banana", "orange"],
        ["banana", "orange", "grape"],
    ]
    mock_embedding_client.get_similarities.return_value = [
        TEST_SIMILARITY_HIGH,
        TEST_SIMILARITY_MEDIUM,
        TEST_SIMILARITY_LOW,
    ]
    mock_word_manager.process_guess.return_value = (["apple"], ["grape"], 90)
    mock_word_manager.total_score = 90
    mock_word_manager.is_game_over.return_value = True  # Game is over

    game_state = await game.play_round(user_word)
    assert game_state.game_over


def test_word_game_get_state_reports_the_game_without_changing_it(mock_embedding_client):
    manager = WordManager({i: f"word{i}" for i in range(8)}, target_words_count=3)
    manager.init_game(seed="state")
    manager.process_guess([0.9, 0.1, 0.1], threshold=0.6)
    game = WordGame(manager, mock_embedding_client)

    state = game.get_state()

    assert state.current_words == manager.get_current_words()
    assert (state.total_score, state.lives, state.game_over) == (90, 5, False)
    assert 121 < state.time_remaining <= 122
    assert (state.removed_words, state.added_words) == ([], [])
    assert (state.similarities, state.round_score) == ({}, 0)
    assert game.get_state().current_words == state.current_words
    mock_embedding_client.get_similarities.assert_not_called()


def test_word_game_get_state_reports_game_over(mock_embedding_client):
    manager = WordManager({1: "apple"}, initial_lives=1)
    manager.init_game()
    manager.process_guess([0.1])

    state = WordGame(manager, mock_embedding_client).get_state()

    assert (state.lives, state.game_over) == (0, True)
