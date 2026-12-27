"""The game and the evaluator must use the same Similarity Score thresholds."""

from unittest.mock import AsyncMock

import pytest

from src.game import rules
from src.game.main import WordGame, WordManager


def _started_manager() -> WordManager:
    manager = WordManager({i: f"word{i}" for i in range(20)})
    manager.init_game(seed="rules")
    return manager


def test_thresholds_keep_their_production_values() -> None:
    assert rules.SIMILARITY_THRESHOLD == 0.6
    assert rules.TOO_SIMILAR_THRESHOLD == 0.98


def test_word_game_defaults_to_the_shared_match_threshold() -> None:
    game = WordGame(_started_manager(), AsyncMock())
    assert game.threshold == rules.SIMILARITY_THRESHOLD


def test_process_guess_accepts_the_too_similar_limit_and_rejects_just_above_it() -> None:
    removed, _, _ = _started_manager().process_guess([rules.TOO_SIMILAR_THRESHOLD, 0, 0, 0, 0])
    assert len(removed) == 1

    with pytest.raises(ValueError, match="too similar"):
        _started_manager().process_guess([rules.TOO_SIMILAR_THRESHOLD + 1e-9, 0, 0, 0, 0])
