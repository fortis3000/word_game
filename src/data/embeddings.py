"""Pure-Python storage, validation, and lookup for Pre-Calculated Embeddings."""

from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel, ValidationError

from src.utils.logger import get_logger

logger = get_logger(__name__)

FORMAT_VERSION = 1
EXPECTED_DTYPE = "float32"
FLOAT32_BYTES = 4
NORM_TOLERANCE = 1e-3
DEFAULT_MODEL_NAME = "google/embeddinggemma-300M"
DEFAULT_EMBEDDING_DIM = 768
DEFAULT_EMBEDDINGS_PATH = "data/processed/embeddings"


class EmbeddingArtifactMeta(BaseModel):
    """Manifest metadata stored alongside a raw float32 embedding matrix."""

    format_version: int = FORMAT_VERSION
    model_name: str
    embedding_dim: int
    dtype: str = EXPECTED_DTYPE
    normalized: bool = True
    source_dict: str
    dict_sha256: str
    created_at: str
    words: list[str]


@dataclass(frozen=True)
class LoadedArtifact:
    """Validated single-language pre-calculated embedding artifact."""

    language: str
    meta: EmbeddingArtifactMeta
    vectors_bytes: bytes


class EmbeddingStore:
    """Immutable in-memory store for O(1) exact-word lookup of Pre-Calculated Embeddings."""

    def __init__(
        self,
        word_to_index: Mapping[str, int],
        vectors_bytes: bytes,
        embedding_dim: int,
        words: tuple[str, ...],
        languages: tuple[str, ...] = (),
    ) -> None:
        if embedding_dim <= 0:
            raise ValueError(f"embedding_dim must be positive, got {embedding_dim}")
        expected_bytes = len(words) * embedding_dim * FLOAT32_BYTES
        if len(vectors_bytes) != expected_bytes:
            raise ValueError(
                f"Vector buffer byte length {len(vectors_bytes)} does not match "
                f"expected {expected_bytes}"
            )
        if len(word_to_index) != len(words):
            raise ValueError("word_to_index length must match words length")

        self._word_to_index: Mapping[str, int] = MappingProxyType(dict(word_to_index))
        self._vectors_bytes = vectors_bytes
        self._embedding_dim = embedding_dim
        self._words = words
        self._languages = languages
        self._row_struct = struct.Struct(f"<{embedding_dim}f")
        self._row_bytes = embedding_dim * FLOAT32_BYTES

    @property
    def word_to_index(self) -> Mapping[str, int]:
        """Read-only mapping from exact word string to row index."""
        return self._word_to_index

    @property
    def vectors_bytes(self) -> bytes:
        """Contiguous little-endian float32 matrix bytes of shape (len(store), embedding_dim)."""
        return self._vectors_bytes

    @property
    def embedding_dim(self) -> int:
        """Dimensionality of each stored vector."""
        return self._embedding_dim

    @property
    def words(self) -> tuple[str, ...]:
        """Ordered unique words stored in this store."""
        return self._words

    @property
    def languages(self) -> tuple[str, ...]:
        """Languages loaded into this store."""
        return self._languages

    def __len__(self) -> int:
        return len(self._words)

    def __contains__(self, word: object) -> bool:
        return isinstance(word, str) and word in self._word_to_index

    def contains(self, word: str) -> bool:
        """Return True if the exact word string exists in the store."""
        return word in self._word_to_index

    def get(self, word: str) -> list[float] | None:
        """Return the float32 vector for an exact word, or None if absent."""
        idx = self._word_to_index.get(word)
        if idx is None:
            return None
        offset = idx * self._row_bytes
        return list(self._row_struct.unpack_from(self._vectors_bytes, offset))

    @classmethod
    def empty(cls, embedding_dim: int = DEFAULT_EMBEDDING_DIM) -> "EmbeddingStore":
        """Create an empty EmbeddingStore."""
        return cls(
            word_to_index={},
            vectors_bytes=b"",
            embedding_dim=embedding_dim,
            words=(),
            languages=(),
        )

    @classmethod
    def from_artifacts(
        cls,
        artifacts: Sequence[LoadedArtifact],
        embedding_dim: int = DEFAULT_EMBEDDING_DIM,
    ) -> "EmbeddingStore":
        """Merge one or more validated language artifacts into a unified store."""
        if not artifacts:
            return cls.empty(embedding_dim=embedding_dim)

        word_to_index: dict[str, int] = {}
        words: list[str] = []
        chunks: list[bytes] = []
        languages: list[str] = []
        row_bytes = embedding_dim * FLOAT32_BYTES

        for artifact in artifacts:
            if artifact.meta.embedding_dim != embedding_dim:
                raise ValueError(
                    f"Artifact '{artifact.language}' embedding_dim "
                    f"{artifact.meta.embedding_dim} != expected {embedding_dim}"
                )
            languages.append(artifact.language)
            raw = artifact.vectors_bytes
            for i, word in enumerate(artifact.meta.words):
                if word in word_to_index:
                    continue
                word_to_index[word] = len(words)
                words.append(word)
                start = i * row_bytes
                chunks.append(raw[start : start + row_bytes])

        return cls(
            word_to_index=word_to_index,
            vectors_bytes=b"".join(chunks),
            embedding_dim=embedding_dim,
            words=tuple(words),
            languages=tuple(languages),
        )


def artifact_paths(embeddings_dir: str | Path, language: str) -> tuple[Path, Path]:
    """Return (meta_path, f32_path) for a language artifact."""
    base = Path(embeddings_dir)
    return base / f"{language}.meta.json", base / f"{language}.f32"


def compute_file_sha256(path: str | Path) -> str:
    """Compute the SHA-256 hex digest of a file."""
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"File not found for hashing: {file_path}")

    hasher = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _validate_unit_norms(raw_bytes: bytes, num_words: int, embedding_dim: int) -> None:
    """Validate that every vector in raw little-endian float32 bytes is finite and unit-length."""
    floats = array("f")
    floats.frombytes(raw_bytes)
    if sys.byteorder != "little":
        floats.byteswap()

    view = memoryview(floats)
    for idx in range(num_words):
        start = idx * embedding_dim
        row = view[start : start + embedding_dim]
        norm_sq = math.sumprod(row, row)
        if not math.isfinite(norm_sq) or abs(math.sqrt(norm_sq) - 1.0) > NORM_TOLERANCE:
            raise ValueError(
                f"Non-unit vector norm at row {idx}: norm_sq={norm_sq} (tolerance={NORM_TOLERANCE})"
            )


def _pack_vectors_f32(vectors: Sequence[Sequence[float]], embedding_dim: int) -> bytes:
    """Pack a 2D sequence of floats into contiguous little-endian float32 bytes."""
    flat = array("f")
    for idx, vec in enumerate(vectors):
        if len(vec) != embedding_dim:
            raise ValueError(f"Vector at row {idx} has dimension {len(vec)}, want {embedding_dim}")
        flat.extend(float(v) for v in vec)

    if sys.byteorder != "little":
        flat.byteswap()
    raw_bytes = flat.tobytes()
    _validate_unit_norms(raw_bytes, len(vectors), embedding_dim)
    return raw_bytes


def _write_temp_file(directory: Path, prefix: str, payload: bytes) -> Path:
    """Write payload to a sibling temporary file in directory and fsync it."""
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=directory,
            prefix=prefix,
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        return tmp_path
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise


def save_embeddings(
    output_dir: str | Path,
    language: str,
    words: Sequence[str],
    vectors: Sequence[Sequence[float]],
    *,
    model_name: str,
    source_dict: str,
    dict_sha256: str,
    embedding_dim: int | None = None,
    dtype: str = EXPECTED_DTYPE,
    normalized: bool = True,
    created_at: str | None = None,
) -> EmbeddingArtifactMeta:
    """Atomically write `<language>.meta.json` and `<language>.f32` to output_dir."""
    word_list = list(words)
    if len(word_list) != len(vectors):
        raise ValueError(
            f"Word count ({len(word_list)}) does not match vector count ({len(vectors)})"
        )
    if len(set(word_list)) != len(word_list):
        raise ValueError(f"Duplicate words provided for language '{language}'")
    if dtype != EXPECTED_DTYPE:
        raise ValueError(f"Unsupported dtype '{dtype}'; expected '{EXPECTED_DTYPE}'")
    if not normalized:
        raise ValueError("Pre-calculated embeddings must be normalized (normalized=True)")

    resolved_dim = embedding_dim
    if resolved_dim is None:
        if not vectors:
            raise ValueError("embedding_dim must be provided when saving zero vectors")
        resolved_dim = len(vectors[0])
    if resolved_dim <= 0:
        raise ValueError(f"embedding_dim must be positive, got {resolved_dim}")

    raw_bytes = _pack_vectors_f32(vectors, resolved_dim)
    timestamp = created_at or datetime.now(UTC).isoformat().replace("+00:00", "Z")
    meta = EmbeddingArtifactMeta(
        format_version=FORMAT_VERSION,
        model_name=model_name,
        embedding_dim=resolved_dim,
        dtype=dtype,
        normalized=normalized,
        source_dict=source_dict,
        dict_sha256=dict_sha256,
        created_at=timestamp,
        words=word_list,
    )
    meta_bytes = (json.dumps(meta.model_dump(), ensure_ascii=False, indent=2) + "\n").encode(
        "utf-8"
    )

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    meta_path, f32_path = artifact_paths(out_path, language)

    tmp_f32: Path | None = None
    tmp_meta: Path | None = None
    try:
        tmp_f32 = _write_temp_file(out_path, f".{language}.f32.", raw_bytes)
        tmp_meta = _write_temp_file(out_path, f".{language}.meta.", meta_bytes)
        tmp_f32.replace(f32_path)
        tmp_f32 = None
        tmp_meta.replace(meta_path)
        tmp_meta = None
    finally:
        if tmp_f32 is not None:
            tmp_f32.unlink(missing_ok=True)
        if tmp_meta is not None:
            tmp_meta.unlink(missing_ok=True)

    logger.info(
        f"Saved pre-calculated embeddings for '{language}': {len(word_list)} words "
        f"({len(raw_bytes)} bytes) to {out_path}"
    )
    return meta


def load_embedding_artifact(
    embeddings_dir: str | Path,
    language: str,
    *,
    expected_model_name: str,
    expected_dim: int,
) -> LoadedArtifact:
    """Load and strictly validate a single language's pre-calculated embedding artifact."""
    meta_path, f32_path = artifact_paths(embeddings_dir, language)
    meta_exists = meta_path.exists()
    f32_exists = f32_path.exists()

    if not meta_exists and not f32_exists:
        raise FileNotFoundError(
            f"Pre-calculated embedding artifact missing for language '{language}' in {embeddings_dir}"
        )
    if meta_exists != f32_exists:
        raise ValueError(
            f"Incomplete artifact pair for language '{language}' in {embeddings_dir}: "
            f"meta_exists={meta_exists}, f32_exists={f32_exists}"
        )

    try:
        raw_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta = EmbeddingArtifactMeta.model_validate(raw_meta)
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
        raise ValueError(f"Invalid metadata JSON for language '{language}': {exc}") from exc

    if meta.format_version != FORMAT_VERSION:
        raise ValueError(
            f"Unsupported format_version {meta.format_version} for language '{language}' "
            f"(expected {FORMAT_VERSION})"
        )
    if meta.model_name != expected_model_name:
        raise ValueError(
            f"Model name mismatch for language '{language}': "
            f"artifact has '{meta.model_name}', expected '{expected_model_name}'"
        )
    if meta.embedding_dim != expected_dim:
        raise ValueError(
            f"Embedding dimension mismatch for language '{language}': "
            f"artifact has {meta.embedding_dim}, expected {expected_dim}"
        )
    if meta.dtype != EXPECTED_DTYPE:
        raise ValueError(
            f"Unsupported dtype '{meta.dtype}' for language '{language}' "
            f"(expected '{EXPECTED_DTYPE}')"
        )
    if not meta.normalized:
        raise ValueError(f"Pre-calculated embeddings for language '{language}' must be normalized")
    if len(set(meta.words)) != len(meta.words):
        raise ValueError(f"Duplicate words found in metadata for language '{language}'")

    raw_bytes = f32_path.read_bytes()
    expected_bytes = len(meta.words) * meta.embedding_dim * FLOAT32_BYTES
    if len(raw_bytes) != expected_bytes:
        raise ValueError(
            f"Invalid .f32 byte length for language '{language}': "
            f"got {len(raw_bytes)}, expected {expected_bytes}"
        )

    _validate_unit_norms(raw_bytes, len(meta.words), meta.embedding_dim)
    return LoadedArtifact(language=language, meta=meta, vectors_bytes=raw_bytes)


def load_configured_embeddings(
    config: dict[str, Any],
    embeddings_dir: str | Path | None = None,
    *,
    expected_model_name: str | None = None,
    expected_dim: int | None = None,
    require_precomputed: bool = False,
) -> EmbeddingStore:
    """Load and validate all configured language embedding artifacts into an EmbeddingStore.

    Corruption or metadata mismatches always raise RuntimeError.
    Missing or stale artifacts warn and fall back unless require_precomputed=True.
    """
    data_cfg = config.get("data", {})
    embeddings_cfg = config.get("embeddings", {})

    resolved_dir = Path(
        embeddings_dir
        if embeddings_dir is not None
        else data_cfg.get("embeddings_path", DEFAULT_EMBEDDINGS_PATH)
    )
    resolved_model_name = expected_model_name or embeddings_cfg.get(
        "model_name", DEFAULT_MODEL_NAME
    )
    resolved_dim = (
        expected_dim
        if expected_dim is not None
        else int(embeddings_cfg.get("dimension", DEFAULT_EMBEDDING_DIM))
    )
    languages: dict[str, str] = data_cfg.get("languages", {})

    loaded_artifacts: list[LoadedArtifact] = []

    for lang, dict_path_str in languages.items():
        try:
            artifact = load_embedding_artifact(
                resolved_dir,
                lang,
                expected_model_name=resolved_model_name,
                expected_dim=resolved_dim,
            )
        except FileNotFoundError as exc:
            if require_precomputed:
                raise RuntimeError(
                    f"Pre-calculated embeddings missing for language '{lang}' in {resolved_dir}"
                ) from exc
            logger.warning(
                f"Pre-calculated embeddings missing for language '{lang}' in {resolved_dir}; "
                "falling back to live model encoding."
            )
            continue
        except ValueError as exc:
            raise RuntimeError(
                f"Corrupt or invalid pre-calculated embeddings for language '{lang}': {exc}"
            ) from exc

        source_dict_path = Path(dict_path_str)
        if not source_dict_path.exists():
            if require_precomputed:
                raise RuntimeError(
                    f"Source dictionary not found for freshness verification of '{lang}': "
                    f"{source_dict_path}"
                )
            logger.warning(
                f"Source dictionary '{source_dict_path}' not found; skipping staleness check "
                f"for language '{lang}'."
            )
        else:
            actual_sha256 = compute_file_sha256(source_dict_path)
            if actual_sha256 != artifact.meta.dict_sha256:
                if require_precomputed:
                    raise RuntimeError(
                        f"Pre-calculated embeddings for language '{lang}' are stale "
                        f"(dict_sha256 mismatch against {source_dict_path})"
                    )
                logger.warning(
                    f"Pre-calculated embeddings for language '{lang}' are stale "
                    f"(dict_sha256 mismatch against {source_dict_path}); "
                    "keeping valid vectors and falling back for unseen words."
                )

        loaded_artifacts.append(artifact)

    store = EmbeddingStore.from_artifacts(loaded_artifacts, embedding_dim=resolved_dim)
    logger.info(
        f"Loaded pre-calculated embedding store: {len(store)} unique words across "
        f"{list(store.languages)} from {resolved_dir}"
    )
    return store
