"""Similarity Score thresholds shared by the game and the offline model evaluation.

Keep this module free of imports: the evaluation runs without the game's dependencies.
"""

# A Guess clears a Target Word at or above this score.
SIMILARITY_THRESHOLD = 0.6
# A Guess above this score is rejected as the same word or too similar.
TOO_SIMILAR_THRESHOLD = 0.98
