import hashlib
import math
from pathlib import Path

import pytest
import yaml

from scripts.precompute_embeddings import main, parse_languages, precompute_dictionaries
from src.data.embeddings import compute_file_sha256, load_embedding_artifact

MODEL_NAME = "google/embeddinggemma-300M"


def _make_deterministic_encoder(dim: int = 8):
    """Create a deterministic unit-vector encoder that records every call."""
    calls: list[list[str]] = []

    def encode(batch: list[str]) -> list[list[float]]:
        calls.append(list(batch))
        vectors: list[list[float]] = []
        for word in batch:
            digest = hashlib.sha256(word.encode("utf-8")).digest()
            raw = [((digest[i % len(digest)] / 255.0) - 0.5) for i in range(dim)]
            norm = math.sqrt(sum(v * v for v in raw)) or 1.0
            vectors.append([v / norm for v in raw])
        return vectors

    return encode, calls


def _build_fixture_config(tmp_path: Path, dim: int = 8) -> tuple[dict, Path, Path]:
    dicts_dir = tmp_path / "dicts"
    dicts_dir.mkdir()

    en_csv = dicts_dir / "en.csv"
    en_csv.write_text(
        "id,word\n1,Service\n2,apple\n3,Service\n4,banana\n",
        encoding="utf-8",
    )
    de_csv = dicts_dir / "de.csv"
    de_csv.write_text(
        "id,word\n1,Die Zeit\n2,Die Zeit\n3,Der Tisch\n",
        encoding="utf-8",
    )

    emb_dir = tmp_path / "embeddings"
    config = {
        "data": {
            "embeddings_path": str(emb_dir),
            "languages": {
                "en": str(en_csv),
                "de": str(de_csv),
            },
        },
        "embeddings": {
            "model_name": MODEL_NAME,
            "dimension": dim,
            "dtype": "float32",
            "normalize": True,
        },
    }
    return config, emb_dir, en_csv


def test_precompute_deduplicates_records_logical_model_and_is_idempotent(tmp_path: Path):
    """Pipeline deduplicates words in first-seen order, records logical model_name, and skips up-to-date runs."""
    dim = 8
    config, emb_dir, en_csv = _build_fixture_config(tmp_path, dim=dim)
    encode, calls = _make_deterministic_encoder(dim=dim)

    results = precompute_dictionaries(
        config=config,
        encode_fn=encode,
        output_dir=emb_dir,
        batch_size=2,
    )
    assert results == {"en": "computed", "de": "computed"}
    # en has 3 unique words (batches of 2 + 1), de has 2 unique words (batch of 2)
    assert calls == [["Service", "apple"], ["banana"], ["Die Zeit", "Der Tisch"]]

    en_art = load_embedding_artifact(
        emb_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim
    )
    assert en_art.meta.words == ["Service", "apple", "banana"]
    assert en_art.meta.model_name == MODEL_NAME
    assert en_art.meta.dict_sha256 == compute_file_sha256(en_csv)

    de_art = load_embedding_artifact(
        emb_dir, "de", expected_model_name=MODEL_NAME, expected_dim=dim
    )
    assert de_art.meta.words == ["Die Zeit", "Der Tisch"]

    # Re-run without --force: both languages skipped, zero encode calls
    calls.clear()
    second_results = precompute_dictionaries(
        config=config,
        encode_fn=encode,
        output_dir=emb_dir,
        batch_size=64,
    )
    assert second_results == {"en": "skipped", "de": "skipped"}
    assert calls == []

    # Re-run with --force: both recomputed
    forced_results = precompute_dictionaries(
        config=config,
        encode_fn=encode,
        output_dir=emb_dir,
        force=True,
    )
    assert forced_results == {"en": "computed", "de": "computed"}
    assert len(calls) == 2


def test_precompute_recomputes_when_csv_changes_and_supports_lang_filter(tmp_path: Path):
    """CSV edits trigger recomputation for the changed language; --lang restricts scope."""
    dim = 8
    config, emb_dir, en_csv = _build_fixture_config(tmp_path, dim=dim)
    encode, calls = _make_deterministic_encoder(dim=dim)

    # Restrict to only 'en'
    results = precompute_dictionaries(
        config=config,
        encode_fn=encode,
        output_dir=emb_dir,
        languages=["en"],
    )
    assert results == {"en": "computed"}
    assert (emb_dir / "en.meta.json").exists()
    assert not (emb_dir / "de.meta.json").exists()

    # Unknown language raises ValueError
    with pytest.raises(ValueError, match="Unknown language"):
        precompute_dictionaries(
            config=config,
            encode_fn=encode,
            output_dir=emb_dir,
            languages=["fr"],
        )

    # Compute de now, en stays skipped
    calls.clear()
    results = precompute_dictionaries(config=config, encode_fn=encode, output_dir=emb_dir)
    assert results == {"en": "skipped", "de": "computed"}

    # Modify en CSV -> only en is recomputed
    en_csv.write_text("id,word\n1,Service\n2,apple\n3,orange\n", encoding="utf-8")
    calls.clear()
    results = precompute_dictionaries(config=config, encode_fn=encode, output_dir=emb_dir)
    assert results == {"en": "computed", "de": "skipped"}
    assert calls == [["Service", "apple", "orange"]]


def test_parse_languages_supports_repeatable_and_comma_separated():
    assert parse_languages(None) is None
    assert parse_languages(["en,de", "ru", "en"]) == ["en", "de", "ru"]


def test_cli_main_uses_logical_model_name_not_local_model_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """CLI main records config model_name even when --model-path points to a local directory."""
    dim = 8
    config, emb_dir, _ = _build_fixture_config(tmp_path, dim=dim)
    config_file = tmp_path / "config.yaml"
    config_file.write_text(yaml.safe_dump(config), encoding="utf-8")

    encode, calls = _make_deterministic_encoder(dim=dim)
    captured_model_args: dict[str, object] = {}

    def fake_build_encoder(model_path: str, embedding_dim: int, normalize: bool):
        captured_model_args["model_path"] = model_path
        captured_model_args["embedding_dim"] = embedding_dim
        captured_model_args["normalize"] = normalize
        return encode

    monkeypatch.setattr(
        "scripts.precompute_embeddings.build_sentence_transformer_encoder", fake_build_encoder
    )

    exit_code = main(
        [
            "--config",
            str(config_file),
            "--output-dir",
            str(emb_dir),
            "--model-path",
            "/local/machine/models/embeddinggemma300",
            "--lang",
            "en,de",
            "--batch-size",
            "32",
        ]
    )
    assert exit_code == 0
    assert captured_model_args == {
        "model_path": "/local/machine/models/embeddinggemma300",
        "embedding_dim": dim,
        "normalize": True,
    }
    assert len(calls) == 2

    art = load_embedding_artifact(emb_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim)
    assert art.meta.model_name == MODEL_NAME
    assert "/local/machine" not in art.meta.model_name
