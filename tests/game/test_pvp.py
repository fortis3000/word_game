from src.game.main import WordManager


def test_pvp_determinism():
    # Setup a word list
    words = {i: f"word_{i}" for i in range(100)}
    target_count = 5

    # Run 1: Seed "pvp_match_1"
    manager1 = WordManager(words, target_count)
    manager1.init_game(seed="pvp_match_1")
    initial_1 = manager1.get_current_words()
    deck_1_start = list(manager1.deck)

    # Run 2: Seed "pvp_match_1" (Same)
    manager2 = WordManager(words, target_count)
    manager2.init_game(seed="pvp_match_1")
    initial_2 = manager2.get_current_words()
    deck_2_start = list(manager2.deck)

    # Assert initial states identical
    assert initial_1 == initial_2
    assert deck_1_start == deck_2_start

    # Both players make the same successful guesses; the refills must match.
    for _ in range(3):
        result_1 = manager1.process_guess([0.9, 0.9, 0.1, 0.1, 0.1], threshold=0.6)
        result_2 = manager2.process_guess([0.9, 0.9, 0.1, 0.1, 0.1], threshold=0.6)
        assert set(result_1[0]) == set(result_2[0])
        assert set(result_1[1]) == set(result_2[1])
        assert set(manager1.get_current_words()) == set(manager2.get_current_words())


def test_pvp_determinism_different_seeds():
    words = {i: f"word_{i}" for i in range(100)}
    target_count = 5

    manager1 = WordManager(words, target_count)
    manager1.init_game(seed="seed_A")
    initial_1 = set(manager1.get_current_words())

    manager2 = WordManager(words, target_count)
    manager2.init_game(seed="seed_B")
    initial_2 = set(manager2.get_current_words())

    # Extremely unlikely to be identical with 100 words
    assert initial_1 != initial_2
