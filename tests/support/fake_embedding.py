"""The only fake Embedding Service used by the functional and browser tests.

The Guess selects the outcome, so a test needs no per-test mock setup.
"""

from fastapi import FastAPI, HTTPException

from src.embedding_service.models import SimilarityRequest, SimilarityResponse

MATCH_SCORE = 0.9
MISS_SCORE = 0.1
SAME_WORD_SCORE = 1.0

app = FastAPI()


@app.post("/v1/get_similarity", response_model=SimilarityResponse)
async def get_similarity(request: SimilarityRequest) -> SimilarityResponse:
    """Score a Guess against the Target Words.

    ``matchone``, ``matchthree`` and ``matchall`` match that many Target Words,
    a Guess equal to a Target Word is scored as identical, ``servicefail`` fails,
    and everything else misses.
    """
    guess, targets = request.text1, request.text2
    if guess == "servicefail":
        raise HTTPException(status_code=500, detail="Fake Embedding Service failure")

    matches = {"matchone": 1, "matchthree": 3, "matchall": len(targets)}.get(guess, 0)
    scores = [MATCH_SCORE] * min(matches, len(targets))
    scores += [MISS_SCORE] * (len(targets) - len(scores))
    scores = [
        SAME_WORD_SCORE if guess.casefold() == target.casefold() else score
        for target, score in zip(targets, scores)
    ]
    return SimilarityResponse(similarity_score=scores)
