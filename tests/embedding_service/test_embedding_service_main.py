from http import HTTPStatus
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import numpy as np
import pytest
import yaml

from src.data.embeddings import (
    DEFAULT_MODEL_NAME,
    compute_file_sha256,
    save_embeddings,
)
from src.embedding_service.main import app

# Constants for testing
SIMILARITY_SCORE = 0.85
DISSIMILARITY_SCORE = 0.65
HTTP_OK = 200
NUM_EMBEDDINGS_LIST = 2
EMBEDDING_DIMENSION = 768


def _make_deterministic_vector(word: str, dim: int = EMBEDDING_DIMENSION) -> np.ndarray:
    """Build a deterministic unit-length float32 vector for a word."""
    seed = int.from_bytes(word.encode("utf-8"), "little") % (2**32)
    rng = np.random.default_rng(seed)
    vec = rng.random(dim, dtype=np.float32)
    return vec / np.linalg.norm(vec)


@pytest.fixture
def mock_sentence_transformer():
    """Mock the SentenceTransformer model."""
    with patch("src.embedding_service.main.SentenceTransformer") as MockClass:
        model = MagicMock()

        # Define some base vectors for deterministic similarity (unit-length)
        v_pencil = np.zeros(EMBEDDING_DIMENSION, dtype=np.float32)
        v_pencil[0] = 1.0

        v_pen = np.zeros(EMBEDDING_DIMENSION, dtype=np.float32)
        v_pen[0] = 0.9
        v_pen[1] = float(np.sqrt(1.0 - 0.9**2))

        v_horse = np.zeros(EMBEDDING_DIMENSION, dtype=np.float32)
        v_horse[2] = 1.0

        word_map = {
            "pencil": v_pencil,
            "pen": v_pen,
            "horse": v_horse,
            "Kugelschreiber": v_pencil,  # Treat as synonym to pencil
            "Schreibstift": v_pen,  # Treat as synonym to pen
            "Pferd": v_horse,
            "Blaustift": v_pencil,
        }

        def encode_side_effect(sentences, convert_to_numpy=True, normalize_embeddings=True):
            is_single_string = isinstance(sentences, str)
            if is_single_string:
                sentences = [sentences]

            embeddings = [
                word_map[s] if s in word_map else _make_deterministic_vector(s) for s in sentences
            ]
            result = np.array(embeddings, dtype=np.float32)
            if is_single_string:
                return result[0]
            return result

        model.encode.side_effect = encode_side_effect

        def similarity_side_effect(emb1, emb2):
            return np.dot(emb1, emb2.T)

        model.similarity.side_effect = similarity_side_effect

        MockClass.return_value = model
        yield model


@pytest.fixture
def test_client(mock_sentence_transformer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Create a test client for the FastAPI app with an isolated empty embeddings directory."""
    monkeypatch.setenv("EMBEDDINGS_PATH", str(tmp_path / "empty_embeddings"))
    monkeypatch.setenv("REQUIRE_PRECOMPUTED_EMBEDDINGS", "false")
    with TestClient(app) as client:
        yield client


def _create_precomputed_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    words_by_lang: dict[str, list[str]],
    encode_fn,
    *,
    model_name: str = DEFAULT_MODEL_NAME,
    dim: int = EMBEDDING_DIMENSION,
    require_precomputed: bool = True,
) -> tuple[Path, Path, dict[str, Path]]:
    """Create temp CSVs, config.yaml, and precomputed artifacts, and wire env vars."""
    dicts_dir = tmp_path / "dicts"
    dicts_dir.mkdir(exist_ok=True)
    emb_dir = tmp_path / "embeddings"
    emb_dir.mkdir(exist_ok=True)

    lang_paths: dict[str, str] = {}
    csv_paths: dict[str, Path] = {}
    for lang, words in words_by_lang.items():
        csv_path = dicts_dir / f"{lang}.csv"
        lines = ["id,word", *[f"{i + 1},{w}" for i, w in enumerate(words)]]
        csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        lang_paths[lang] = str(csv_path)
        csv_paths[lang] = csv_path

        vectors = encode_fn(words, convert_to_numpy=True, normalize_embeddings=True)
        save_embeddings(
            output_dir=emb_dir,
            language=lang,
            words=words,
            vectors=vectors.tolist(),
            model_name=model_name,
            source_dict=str(csv_path),
            dict_sha256=compute_file_sha256(csv_path),
            embedding_dim=dim,
        )

    config = {
        "data": {
            "embeddings_path": str(emb_dir),
            "languages": lang_paths,
        },
        "embeddings": {
            "model_name": DEFAULT_MODEL_NAME,
            "dimension": EMBEDDING_DIMENSION,
            "dtype": "float32",
            "normalize": True,
        },
    }
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")

    monkeypatch.setenv("CONFIG_PATH", str(config_path))
    monkeypatch.setenv("EMBEDDINGS_PATH", str(emb_dir))
    monkeypatch.setenv("REQUIRE_PRECOMPUTED_EMBEDDINGS", "true" if require_precomputed else "false")
    return config_path, emb_dir, csv_paths


def test_health_check(test_client, monkeypatch):
    """Test the health check endpoint."""
    monkeypatch.setenv("APP_VERSION", "v2026.12.28")
    response = test_client.get("/health")
    assert response.status_code == HTTP_OK
    assert response.json() == {
        "status": "healthy",
        "model": "loaded",
        "version": "v2026.12.28",
    }


def test_create_embedding_single_string(test_client):
    """Test the embedding endpoint with a single string."""
    response = test_client.post("/v1/embeddings", json={"input": "test string"})
    assert response.status_code == HTTP_OK
    data = response.json()
    assert data["object"] == "list"
    assert data["model"] == "embeddinggemma-300m"
    assert len(data["data"]) == 1
    assert data["data"][0]["object"] == "embedding"
    assert len(data["data"][0]["embedding"]) == EMBEDDING_DIMENSION
    assert isinstance(data["data"][0]["embedding"][0], float)


@pytest.mark.parametrize(
    "word_list",
    [
        ["pencil", "pen"],
        ["Kugelschreiber", "Blaustift", "Pferd"],
    ],
)
def test_create_embedding_list_of_strings(test_client, word_list):
    """Test the embedding endpoint with a list of strings."""
    response = test_client.post("/v1/embeddings", json={"input": word_list})
    assert response.status_code == HTTP_OK
    data = response.json()
    assert data["object"] == "list"
    assert data["model"] == "embeddinggemma-300m"
    assert len(data["data"]) == len(word_list)
    for i in range(len(word_list)):
        assert data["data"][i]["object"] == "embedding"
        assert len(data["data"][i]["embedding"]) == EMBEDDING_DIMENSION
        assert isinstance(data["data"][i]["embedding"][0], float)


@pytest.mark.parametrize(
    "text1, text2, expected_score",
    [
        ("pencil", "pen", SIMILARITY_SCORE),
        ("Kugelschreiber", "Schreibstift", 0.73),
    ],
)
def test_get_similarity_similar(test_client, text1, text2, expected_score):
    """Test the similarity endpoint."""
    response = test_client.post("/v1/get_similarity", json={"text1": text1, "text2": [text2]})
    assert response.status_code == HTTPStatus.OK.value
    data = response.json()
    assert "similarity_score" in data
    assert data["similarity_score"][0] >= expected_score


@pytest.mark.parametrize(
    "text1, text2, expected_score",
    [
        ("pencil", "horse", DISSIMILARITY_SCORE),
        ("Kugelschreiber", "Pferd", DISSIMILARITY_SCORE),
    ],
)
def test_get_similarity_unsimilar(test_client, text1, text2, expected_score):
    """Test the similarity endpoint."""
    response = test_client.post("/v1/get_similarity", json={"text1": text1, "text2": [text2]})
    assert response.status_code == HTTPStatus.OK.value
    data = response.json()
    assert "similarity_score" in data
    assert data["similarity_score"][0] <= expected_score


def test_get_similarity_empty_list(test_client):
    """Test the similarity endpoint with empty list."""
    response = test_client.post("/v1/get_similarity", json={"text1": "test", "text2": []})
    assert response.status_code == HTTPStatus.OK.value
    data = response.json()
    assert data["similarity_score"] == []


def test_get_similarity_uses_precomputed_targets_and_encodes_only_unseen_guess(
    mock_sentence_transformer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Pre-calculated text2 + unseen text1 encodes ONLY [text1] and matches live parity."""
    _create_precomputed_env(
        tmp_path,
        monkeypatch,
        {"en": ["pen", "horse"], "de": ["Die Zeit"]},
        mock_sentence_transformer.encode.side_effect,
    )

    with TestClient(app) as client:
        mock_sentence_transformer.encode.reset_mock()
        response = client.post(
            "/v1/get_similarity",
            json={"text1": "pencil", "text2": ["pen", "horse", "Die Zeit"]},
        )
        assert response.status_code == HTTP_OK
        scores = response.json()["similarity_score"]

        # Only the unseen guess 'pencil' was encoded
        assert mock_sentence_transformer.encode.call_count == 1
        assert mock_sentence_transformer.encode.call_args.args[0] == ["pencil"]

        # Numerical parity against live encoding within atol <= 1e-5
        live_emb1 = mock_sentence_transformer.encode.side_effect(["pencil"])
        live_emb2 = mock_sentence_transformer.encode.side_effect(["pen", "horse", "Die Zeit"])
        expected = np.dot(live_emb1, live_emb2.T)[0].tolist()
        assert np.allclose(scores, expected, atol=1e-5)


def test_get_similarity_all_precomputed_calls_model_zero_times(
    mock_sentence_transformer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Pre-calculated text1 + pre-calculated text2 invokes model.encode zero times."""
    _create_precomputed_env(
        tmp_path,
        monkeypatch,
        {"en": ["pencil", "pen", "horse"]},
        mock_sentence_transformer.encode.side_effect,
    )

    with TestClient(app) as client:
        mock_sentence_transformer.encode.reset_mock()
        response = client.post(
            "/v1/get_similarity",
            json={"text1": "pencil", "text2": ["pen", "horse", "pen"]},
        )
        assert response.status_code == HTTP_OK
        scores = response.json()["similarity_score"]

        assert mock_sentence_transformer.encode.call_count == 0
        live_emb1 = mock_sentence_transformer.encode.side_effect(["pencil"])
        live_emb2 = mock_sentence_transformer.encode.side_effect(["pen", "horse", "pen"])
        expected = np.dot(live_emb1, live_emb2.T)[0].tolist()
        assert np.allclose(scores, expected, atol=1e-5)


def test_get_similarity_mixed_targets_deduplicates_misses_and_preserves_order(
    mock_sentence_transformer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Mixed text2 encodes only unique unseen strings once and preserves input order/duplicates."""
    _create_precomputed_env(
        tmp_path,
        monkeypatch,
        {"en": ["pen", "horse"]},
        mock_sentence_transformer.encode.side_effect,
    )

    with TestClient(app) as client:
        mock_sentence_transformer.encode.reset_mock()
        text2 = ["pen", "unseen_a", "horse", "unseen_a", "unseen_b", "pen"]
        response = client.post(
            "/v1/get_similarity",
            json={"text1": "guess_x", "text2": text2},
        )
        assert response.status_code == HTTP_OK
        scores = response.json()["similarity_score"]
        assert len(scores) == len(text2)

        assert mock_sentence_transformer.encode.call_count == 1
        assert mock_sentence_transformer.encode.call_args.args[0] == [
            "guess_x",
            "unseen_a",
            "unseen_b",
        ]

        live_emb1 = mock_sentence_transformer.encode.side_effect(["guess_x"])
        live_emb2 = mock_sentence_transformer.encode.side_effect(text2)
        expected = np.dot(live_emb1, live_emb2.T)[0].tolist()
        assert np.allclose(scores, expected, atol=1e-5)


def test_create_embedding_reuses_precomputed_store_and_preserves_order(
    mock_sentence_transformer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """/v1/embeddings serves known words without encoding and batches only unique misses."""
    _create_precomputed_env(
        tmp_path,
        monkeypatch,
        {"en": ["pencil", "pen"]},
        mock_sentence_transformer.encode.side_effect,
    )

    with TestClient(app) as client:
        # All precomputed -> zero encode calls
        mock_sentence_transformer.encode.reset_mock()
        resp_hits = client.post("/v1/embeddings", json={"input": ["pencil", "pen"]})
        assert resp_hits.status_code == HTTP_OK
        assert mock_sentence_transformer.encode.call_count == 0
        assert [item["index"] for item in resp_hits.json()["data"]] == [0, 1]

        # Mixed batch with duplicate unknown -> single encode call with unique misses only
        mock_sentence_transformer.encode.reset_mock()
        inputs = ["pen", "brand_new", "pencil", "brand_new"]
        resp_mixed = client.post("/v1/embeddings", json={"input": inputs})
        assert resp_mixed.status_code == HTTP_OK
        assert mock_sentence_transformer.encode.call_count == 1
        assert mock_sentence_transformer.encode.call_args.args[0] == ["brand_new"]

        payload = resp_mixed.json()["data"]
        assert [item["index"] for item in payload] == [0, 1, 2, 3]
        expected_vectors = mock_sentence_transformer.encode.side_effect(inputs)
        for i, item in enumerate(payload):
            assert np.allclose(item["embedding"], expected_vectors[i], atol=1e-5)


def test_startup_policy_missing_stale_and_corrupt_artifacts(
    mock_sentence_transformer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Startup obeys graceful vs strict policy for missing/stale and always fails on corrupt."""
    config_path, emb_dir, csv_paths = _create_precomputed_env(
        tmp_path,
        monkeypatch,
        {"en": ["pencil", "pen"]},
        mock_sentence_transformer.encode.side_effect,
        require_precomputed=False,
    )

    # 1. Missing directory: graceful boots cleanly; strict raises RuntimeError
    missing_dir = tmp_path / "does_not_exist"
    monkeypatch.setenv("EMBEDDINGS_PATH", str(missing_dir))
    monkeypatch.setenv("REQUIRE_PRECOMPUTED_EMBEDDINGS", "false")
    with TestClient(app) as client:
        assert client.get("/health").status_code == HTTP_OK
        assert app.state.embedding_service.precomputed_count == 0

    monkeypatch.setenv("REQUIRE_PRECOMPUTED_EMBEDDINGS", "true")
    with pytest.raises(RuntimeError, match="missing"):
        with TestClient(app):
            pass

    # 2. Stale dict_sha256: graceful warns and keeps valid vectors; strict raises RuntimeError
    monkeypatch.setenv("EMBEDDINGS_PATH", str(emb_dir))
    csv_paths["en"].write_text("id,word\n1,pencil\n2,pen\n3,extra\n", encoding="utf-8")

    monkeypatch.setenv("REQUIRE_PRECOMPUTED_EMBEDDINGS", "false")
    with TestClient(app) as client:
        assert app.state.embedding_service.precomputed_count == 2
        mock_sentence_transformer.encode.reset_mock()
        resp = client.post("/v1/get_similarity", json={"text1": "pencil", "text2": ["pen"]})
        assert resp.status_code == HTTP_OK
        assert mock_sentence_transformer.encode.call_count == 0

    monkeypatch.setenv("REQUIRE_PRECOMPUTED_EMBEDDINGS", "true")
    with pytest.raises(RuntimeError, match="stale"):
        with TestClient(app):
            pass

    # 3. Corrupt .f32 always raises RuntimeError even when REQUIRE_PRECOMPUTED_EMBEDDINGS=false
    monkeypatch.setenv("REQUIRE_PRECOMPUTED_EMBEDDINGS", "false")
    (emb_dir / "en.f32").write_bytes(b"corrupt")
    with pytest.raises(RuntimeError, match="Corrupt or invalid"):
        with TestClient(app):
            pass

    # 4. Mismatched model_name always raises RuntimeError
    csv_paths["en"].write_text("id,word\n1,pencil\n", encoding="utf-8")
    save_embeddings(
        output_dir=emb_dir,
        language="en",
        words=["pencil"],
        vectors=mock_sentence_transformer.encode.side_effect(["pencil"]).tolist(),
        model_name="wrong/model",
        source_dict=str(csv_paths["en"]),
        dict_sha256=compute_file_sha256(csv_paths["en"]),
        embedding_dim=EMBEDDING_DIMENSION,
    )
    monkeypatch.setenv("CONFIG_PATH", str(config_path))
    with pytest.raises(RuntimeError, match="Model name mismatch"):
        with TestClient(app):
            pass

    # 5. Mismatched embedding_dim always raises RuntimeError
    wrong_dim_vec = np.zeros(16, dtype=np.float32)
    wrong_dim_vec[0] = 1.0
    save_embeddings(
        output_dir=emb_dir,
        language="en",
        words=["pencil"],
        vectors=[wrong_dim_vec.tolist()],
        model_name=DEFAULT_MODEL_NAME,
        source_dict=str(csv_paths["en"]),
        dict_sha256=compute_file_sha256(csv_paths["en"]),
        embedding_dim=16,
    )
    with pytest.raises(RuntimeError, match="Embedding dimension mismatch"):
        with TestClient(app):
            pass
