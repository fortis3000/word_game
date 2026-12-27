"""Shuffle rules."""

import pytest

from src.game.main import WordManager


@pytest.fixture
def manager():
    words = {i: f"word{i}" for i in range(20)}
    manager = WordManager(words, target_words_count=5)
    manager.init_game(seed="test")
    return manager


def test_shuffle_needs_200_points(manager):
    manager.total_score = 199
    before = set(manager.get_current_words())

    with pytest.raises(ValueError, match="Not enough score"):
        manager.shuffle_active_words()

    assert manager.total_score == 199
    assert set(manager.get_current_words()) == before


def test_shuffle_is_allowed_with_exactly_200_points(manager):
    manager.total_score = 200

    manager.shuffle_active_words()

    assert manager.total_score == 0


def test_shuffle_costs_200_and_replaces_all_target_words(manager):
    manager.total_score = 300
    before = set(manager.get_current_words())

    manager.shuffle_active_words()

    after = set(manager.get_current_words())
    assert manager.total_score == 100
    assert len(after) == 5
    assert after.isdisjoint(before)
