"""Offline CLI for pre-calculating dictionary embeddings."""

import argparse
from collections.abc import Callable, Sequence
import os
from pathlib import Path
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.data.embeddings import (  # noqa: E402
    DEFAULT_EMBEDDING_DIM,
    DEFAULT_EMBEDDINGS_PATH,
    DEFAULT_MODEL_NAME,
    EXPECTED_DTYPE,
    compute_file_sha256,
    load_embedding_artifact,
    save_embeddings,
)
from src.data.loader import load_config, load_words  # noqa: E402
from src.utils.logger import get_logger  # noqa: E402

logger = get_logger(__name__)

EncodeFn = Callable[[list[str]], Sequence[Sequence[float]]]


def parse_languages(raw_langs: Sequence[str] | None) -> list[str] | None:
    """Parse repeatable or comma-separated --lang values into a deduplicated ordered list."""
    if not raw_langs:
        return None
    parsed: list[str] = []
    seen: set[str] = set()
    for entry in raw_langs:
        for part in entry.split(","):
            lang = part.strip()
            if lang and lang not in seen:
                seen.add(lang)
                parsed.append(lang)
    return parsed or None


def _is_artifact_up_to_date(
    output_dir: Path,
    language: str,
    *,
    expected_model_name: str,
    expected_dim: int,
    expected_dtype: str,
    expected_normalized: bool,
    expected_sha256: str,
) -> bool:
    """Return True if a valid existing artifact matches all current dictionary/model metadata."""
    try:
        artifact = load_embedding_artifact(
            output_dir,
            language,
            expected_model_name=expected_model_name,
            expected_dim=expected_dim,
        )
    except (FileNotFoundError, ValueError):
        return False

    return (
        artifact.meta.dict_sha256 == expected_sha256
        and artifact.meta.dtype == expected_dtype
        and artifact.meta.normalized == expected_normalized
    )


def _to_float_rows(batch_vectors: Any) -> list[list[float]]:
    """Normalize encoder output (NumPy ndarray or Python sequences) into list[list[float]]."""
    if hasattr(batch_vectors, "tolist"):
        rows = batch_vectors.tolist()
    else:
        rows = [list(row) for row in batch_vectors]
    return [[float(v) for v in row] for row in rows]


def precompute_dictionaries(
    config: dict[str, Any],
    encode_fn: EncodeFn,
    output_dir: str | Path | None = None,
    languages: Sequence[str] | None = None,
    force: bool = False,
    batch_size: int = 64,
) -> dict[str, str]:
    """Precompute and save normalized float32 embeddings for configured dictionaries."""
    if batch_size <= 0:
        raise ValueError(f"batch_size must be positive, got {batch_size}")

    data_cfg = config.get("data", {})
    embeddings_cfg = config.get("embeddings", {})
    configured_langs: dict[str, str] = data_cfg.get("languages", {})

    resolved_output_dir = Path(
        output_dir
        if output_dir is not None
        else data_cfg.get("embeddings_path", DEFAULT_EMBEDDINGS_PATH)
    )
    model_name = str(embeddings_cfg.get("model_name", DEFAULT_MODEL_NAME))
    embedding_dim = int(embeddings_cfg.get("dimension", DEFAULT_EMBEDDING_DIM))
    dtype = str(embeddings_cfg.get("dtype", EXPECTED_DTYPE))
    normalize = bool(embeddings_cfg.get("normalize", True))

    if languages is not None:
        target_languages = list(dict.fromkeys(languages))
        unknown = [lang for lang in target_languages if lang not in configured_langs]
        if unknown:
            raise ValueError(
                f"Unknown language(s): {unknown}. Configured languages: {list(configured_langs)}"
            )
    else:
        target_languages = list(configured_langs.keys())

    results: dict[str, str] = {}

    for lang in target_languages:
        dict_path_str = configured_langs[lang]
        dict_path = Path(dict_path_str)
        dict_sha256 = compute_file_sha256(dict_path)

        if not force and _is_artifact_up_to_date(
            resolved_output_dir,
            lang,
            expected_model_name=model_name,
            expected_dim=embedding_dim,
            expected_dtype=dtype,
            expected_normalized=normalize,
            expected_sha256=dict_sha256,
        ):
            logger.info(f"Skipping language '{lang}': existing artifact is up to date.")
            results[lang] = "skipped"
            continue

        words_map = load_words(dict_path)
        unique_words = list(dict.fromkeys(words_map.values()))
        logger.info(
            f"Precomputing embeddings for '{lang}': {len(unique_words)} unique words "
            f"(from {len(words_map)} rows in {dict_path}) with batch_size={batch_size}"
        )

        all_vectors: list[list[float]] = []
        for start in range(0, len(unique_words), batch_size):
            batch = unique_words[start : start + batch_size]
            batch_vectors = encode_fn(batch)
            all_vectors.extend(_to_float_rows(batch_vectors))

        save_embeddings(
            output_dir=resolved_output_dir,
            language=lang,
            words=unique_words,
            vectors=all_vectors,
            model_name=model_name,
            source_dict=dict_path_str,
            dict_sha256=dict_sha256,
            embedding_dim=embedding_dim,
            dtype=dtype,
            normalized=normalize,
        )
        results[lang] = "computed"

    return results


def build_sentence_transformer_encoder(
    model_path: str,
    embedding_dim: int,
    normalize: bool = True,
) -> EncodeFn:
    """Lazy-import SentenceTransformer and return a batched encoding function."""
    from sentence_transformers import SentenceTransformer

    logger.info(f"Loading SentenceTransformer model from '{model_path}' (dim={embedding_dim})")
    model = SentenceTransformer(
        model_path,
        device="cpu",
        truncate_dim=embedding_dim,
        backend="torch",
        local_files_only=True,
        model_kwargs={"dtype": "float32"},
    )

    def _encode(batch: list[str]) -> Any:
        return model.encode(
            batch,
            convert_to_numpy=True,
            normalize_embeddings=normalize,
        )

    return _encode


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Precompute offline dictionary embeddings for Word Similarity Game."
    )
    parser.add_argument(
        "--config",
        default="configs/config.yaml",
        help="Path to configuration YAML file (default: configs/config.yaml).",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Override output directory for embedding artifacts.",
    )
    parser.add_argument(
        "--model-path",
        default=None,
        help="Path to local SentenceTransformer model directory (defaults to MODEL_PATH or config model_name).",
    )
    parser.add_argument(
        "--lang",
        action="append",
        default=None,
        help="Language code(s) to compute (repeatable or comma-separated, e.g. --lang en,de).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=64,
        help="Batch size for model.encode() calls (default: 64).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Recompute artifacts even if existing files match the current dictionary SHA-256.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    config = load_config(args.config)
    embeddings_cfg = config.get("embeddings", {})
    logical_model_name = str(embeddings_cfg.get("model_name", DEFAULT_MODEL_NAME))
    embedding_dim = int(embeddings_cfg.get("dimension", DEFAULT_EMBEDDING_DIM))
    normalize = bool(embeddings_cfg.get("normalize", True))

    model_path = args.model_path or os.getenv("MODEL_PATH", logical_model_name)
    languages = parse_languages(args.lang)

    encoder_holder: list[EncodeFn] = []

    def lazy_encode(batch: list[str]) -> Sequence[Sequence[float]]:
        if not encoder_holder:
            encoder_holder.append(
                build_sentence_transformer_encoder(
                    model_path=model_path,
                    embedding_dim=embedding_dim,
                    normalize=normalize,
                )
            )
        return encoder_holder[0](batch)

    results = precompute_dictionaries(
        config=config,
        encode_fn=lazy_encode,
        output_dir=args.output_dir,
        languages=languages,
        force=args.force,
        batch_size=args.batch_size,
    )
    logger.info(f"Precomputation complete: {results}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
