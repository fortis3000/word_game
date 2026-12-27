import json
import math
import struct
from pathlib import Path

import pytest

from src.data.embeddings import (
    FORMAT_VERSION,
    EmbeddingArtifactMeta,
    EmbeddingStore,
    artifact_paths,
    compute_file_sha256,
    load_configured_embeddings,
    load_embedding_artifact,
    save_embeddings,
)

MODEL_NAME = "google/embeddinggemma-300M"


def _unit_vector(dim: int, hot_index: int, secondary_weight: float = 0.0) -> list[float]:
    """Build a deterministic unit-length vector."""
    vec = [0.0] * dim
    vec[hot_index % dim] = 1.0
    if secondary_weight:
        vec[(hot_index + 1) % dim] = secondary_weight
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec]


def test_round_trip_and_exact_casing(tmp_path: Path):
    """Saving and reloading preserves exact word keys, float32 values, and manifest fields."""
    dim = 8
    words = ["Die Zeit", "Service", "ДНК", "время"]
    vectors = [_unit_vector(dim, i, secondary_weight=0.25) for i in range(len(words))]
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text("id,word\n1,Die Zeit\n2,Service\n", encoding="utf-8")
    digest = compute_file_sha256(csv_path)

    saved_meta = save_embeddings(
        output_dir=tmp_path / "embeddings",
        language="de",
        words=words,
        vectors=vectors,
        model_name=MODEL_NAME,
        source_dict=str(csv_path),
        dict_sha256=digest,
        embedding_dim=dim,
    )

    assert isinstance(saved_meta, EmbeddingArtifactMeta)
    assert saved_meta.format_version == FORMAT_VERSION
    assert saved_meta.model_name == MODEL_NAME
    assert saved_meta.embedding_dim == dim
    assert saved_meta.dtype == "float32"
    assert saved_meta.normalized is True
    assert saved_meta.dict_sha256 == digest
    assert saved_meta.words == words

    artifact = load_embedding_artifact(
        tmp_path / "embeddings",
        "de",
        expected_model_name=MODEL_NAME,
        expected_dim=dim,
    )
    assert artifact.language == "de"
    assert artifact.meta == saved_meta
    assert len(artifact.vectors_bytes) == len(words) * dim * 4

    store = EmbeddingStore.from_artifacts([artifact], embedding_dim=dim)
    assert len(store) == len(words)
    assert "Die Zeit" in store
    assert "die zeit" not in store
    assert store.contains("Service")
    assert not store.contains("service")
    assert "ДНК" in store
    assert "время" in store

    for word, expected in zip(words, vectors, strict=True):
        loaded = store.get(word)
        assert loaded is not None
        assert len(loaded) == dim
        for actual_val, exp_val in zip(loaded, expected, strict=True):
            assert abs(actual_val - exp_val) <= 1e-6


def test_atomic_write_leaves_no_temp_files_and_preserves_existing_on_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """Atomic writes leave no sibling temps and preserve valid artifacts on failure."""
    dim = 4
    out_dir = tmp_path / "embeddings"
    v1 = [_unit_vector(dim, 0)]
    save_embeddings(
        output_dir=out_dir,
        language="en",
        words=["apple"],
        vectors=v1,
        model_name=MODEL_NAME,
        source_dict="data/dicts/EN/all_words/top2000.csv",
        dict_sha256="a" * 64,
        embedding_dim=dim,
    )

    assert sorted(p.name for p in out_dir.iterdir()) == ["en.f32", "en.meta.json"]

    # Simulate an OS failure during Path.replace before files are swapped
    original_replace = Path.replace

    def failing_replace(self: Path, target: Path):
        if self.name.startswith(".en."):
            raise OSError("Simulated disk failure during atomic replace")
        return original_replace(self, target)

    monkeypatch.setattr(Path, "replace", failing_replace)

    with pytest.raises(OSError, match="Simulated disk failure"):
        save_embeddings(
            output_dir=out_dir,
            language="en",
            words=["banana"],
            vectors=[_unit_vector(dim, 1)],
            model_name=MODEL_NAME,
            source_dict="data/dicts/EN/all_words/top2000.csv",
            dict_sha256="b" * 64,
            embedding_dim=dim,
        )

    # No leftover temporary sibling files
    assert sorted(p.name for p in out_dir.iterdir()) == ["en.f32", "en.meta.json"]

    # Original artifact remains completely intact
    artifact = load_embedding_artifact(
        out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim
    )
    assert artifact.meta.words == ["apple"]
    assert artifact.meta.dict_sha256 == "a" * 64


def test_validation_rejects_corrupt_and_mismatched_artifacts(tmp_path: Path):
    """Corrupt JSON, bad version/model/dim/normalized, wrong byte count, and non-unit norm fail."""
    dim = 4
    out_dir = tmp_path / "embeddings"
    save_embeddings(
        output_dir=out_dir,
        language="en",
        words=["alpha", "beta"],
        vectors=[_unit_vector(dim, 0), _unit_vector(dim, 1)],
        model_name=MODEL_NAME,
        source_dict="en.csv",
        dict_sha256="1" * 64,
        embedding_dim=dim,
    )
    meta_path, f32_path = artifact_paths(out_dir, "en")
    original_meta = meta_path.read_text(encoding="utf-8")
    original_f32 = f32_path.read_bytes()

    # 1. Corrupt JSON
    meta_path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid metadata JSON"):
        load_embedding_artifact(out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim)

    # 2. Unsupported format_version
    data = json.loads(original_meta)
    data["format_version"] = 99
    meta_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported format_version"):
        load_embedding_artifact(out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim)

    # 3. Mismatched model_name
    meta_path.write_text(original_meta, encoding="utf-8")
    with pytest.raises(ValueError, match="Model name mismatch"):
        load_embedding_artifact(out_dir, "en", expected_model_name="other/model", expected_dim=dim)

    # 4. Mismatched embedding_dim
    with pytest.raises(ValueError, match="Embedding dimension mismatch"):
        load_embedding_artifact(out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=16)

    # 5. normalized=false
    data = json.loads(original_meta)
    data["normalized"] = False
    meta_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="normalized"):
        load_embedding_artifact(out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim)

    # 6. Truncated .f32
    meta_path.write_text(original_meta, encoding="utf-8")
    f32_path.write_bytes(original_f32[:-4])
    with pytest.raises(ValueError, match="byte length"):
        load_embedding_artifact(out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim)

    # 7. Oversized .f32
    f32_path.write_bytes(original_f32 + b"\x00\x00\x00\x00")
    with pytest.raises(ValueError, match="byte length"):
        load_embedding_artifact(out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim)

    # 8. Non-unit vector norm (> 1e-3 deviation)
    bad_vectors = struct.pack(f"<{2 * dim}f", 2.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    f32_path.write_bytes(bad_vectors)
    with pytest.raises(ValueError, match="Non-unit vector norm"):
        load_embedding_artifact(out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim)

    # 9. NaN vector
    nan_vectors = struct.pack(f"<{2 * dim}f", float("nan"), 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0)
    f32_path.write_bytes(nan_vectors)
    with pytest.raises(ValueError, match="Non-unit vector norm"):
        load_embedding_artifact(out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim)

    # 10. Half-missing pair (only meta exists)
    f32_path.unlink()
    with pytest.raises(ValueError, match="Incomplete artifact pair"):
        load_embedding_artifact(out_dir, "en", expected_model_name=MODEL_NAME, expected_dim=dim)


def test_staleness_detection_and_multilanguage_merge(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    """Multi-language loading merges overlapping exact words and detects stale CSV hashes."""
    dim = 4
    dicts_dir = tmp_path / "dicts"
    dicts_dir.mkdir()
    emb_dir = tmp_path / "embeddings"

    en_csv = dicts_dir / "en.csv"
    de_csv = dicts_dir / "de.csv"
    ru_csv = dicts_dir / "ru.csv"
    en_csv.write_text("id,word\n1,Service\n2,apple\n", encoding="utf-8")
    de_csv.write_text("id,word\n1,Die Zeit\n2,Service\n", encoding="utf-8")
    ru_csv.write_text("id,word\n1,ДНК\n2,время\n", encoding="utf-8")

    save_embeddings(
        emb_dir,
        "en",
        ["Service", "apple"],
        [_unit_vector(dim, 0), _unit_vector(dim, 1)],
        model_name=MODEL_NAME,
        source_dict=str(en_csv),
        dict_sha256=compute_file_sha256(en_csv),
        embedding_dim=dim,
    )
    save_embeddings(
        emb_dir,
        "de",
        ["Die Zeit", "Service"],
        [_unit_vector(dim, 2), _unit_vector(dim, 0)],
        model_name=MODEL_NAME,
        source_dict=str(de_csv),
        dict_sha256=compute_file_sha256(de_csv),
        embedding_dim=dim,
    )
    save_embeddings(
        emb_dir,
        "ru",
        ["ДНК", "время"],
        [_unit_vector(dim, 3), _unit_vector(dim, 1, secondary_weight=0.5)],
        model_name=MODEL_NAME,
        source_dict=str(ru_csv),
        dict_sha256=compute_file_sha256(ru_csv),
        embedding_dim=dim,
    )

    config = {
        "data": {
            "embeddings_path": str(emb_dir),
            "languages": {"en": str(en_csv), "de": str(de_csv), "ru": str(ru_csv)},
        },
        "embeddings": {
            "model_name": MODEL_NAME,
            "dimension": dim,
            "dtype": "float32",
            "normalize": True,
        },
    }

    store = load_configured_embeddings(config, require_precomputed=True)
    # 5 unique words because "Service" overlaps between en and de
    assert len(store) == 5
    assert store.languages == ("en", "de", "ru")
    for word in ["Service", "apple", "Die Zeit", "ДНК", "время"]:
        assert word in store

    # Modify en CSV -> stale artifact
    en_csv.write_text("id,word\n1,Service\n2,apple\n3,orange\n", encoding="utf-8")

    # Graceful mode warns and still keeps valid vectors loaded
    graceful_store = load_configured_embeddings(config, require_precomputed=False)
    assert len(graceful_store) == 5
    assert "apple" in graceful_store

    # Strict mode raises RuntimeError
    with pytest.raises(RuntimeError, match="stale"):
        load_configured_embeddings(config, require_precomputed=True)


def test_load_configured_embeddings_missing_and_corrupt_policies(tmp_path: Path):
    """Missing artifacts obey require_precomputed; corrupt artifacts always raise RuntimeError."""
    dim = 4
    en_csv = tmp_path / "en.csv"
    en_csv.write_text("id,word\n1,hello\n", encoding="utf-8")
    emb_dir = tmp_path / "missing_embeddings"

    config = {
        "data": {
            "embeddings_path": str(emb_dir),
            "languages": {"en": str(en_csv)},
        },
        "embeddings": {"model_name": MODEL_NAME, "dimension": dim},
    }

    # Missing in graceful mode -> empty store
    store = load_configured_embeddings(config, require_precomputed=False)
    assert len(store) == 0

    # Missing in strict mode -> RuntimeError
    with pytest.raises(RuntimeError, match="missing"):
        load_configured_embeddings(config, require_precomputed=True)

    # Corrupt artifact -> RuntimeError even when require_precomputed=False
    emb_dir.mkdir()
    (emb_dir / "en.meta.json").write_text("corrupt", encoding="utf-8")
    (emb_dir / "en.f32").write_bytes(b"")
    with pytest.raises(RuntimeError, match="Corrupt or invalid"):
        load_configured_embeddings(config, require_precomputed=False)
