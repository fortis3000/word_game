"""Module for running embedding service with Gemma model."""

import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
import numpy as np
from sentence_transformers import SentenceTransformer

from src.data.embeddings import (
    DEFAULT_EMBEDDING_DIM,
    DEFAULT_MODEL_NAME,
    EmbeddingStore,
    load_configured_embeddings,
)
from src.data.loader import load_config
from src.embedding_service.models import (
    EmbeddingRequest,
    EmbeddingResponse,
    SimilarityRequest,
    SimilarityResponse,
)
from src.utils.logger import get_logger
from src.utils.version import get_version

logger = get_logger(__name__)

EMBEDDING_DIM = DEFAULT_EMBEDDING_DIM
DEFAULT_CONFIG_PATH = "configs/config.yaml"


def _parse_bool_env(name: str, default: bool = False) -> bool:
    """Parse a boolean environment variable."""
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


class EmbeddingService:
    """Service class for managing the embedding model and Pre-Calculated Embeddings."""

    def __init__(self, config_path: str | Path | None = None) -> None:
        self.model: SentenceTransformer | None = None
        self._config_path = Path(config_path or os.getenv("CONFIG_PATH", DEFAULT_CONFIG_PATH))
        self._config: dict = {}
        self.model_name: str = DEFAULT_MODEL_NAME
        self.embedding_dim: int = EMBEDDING_DIM
        self._word_to_index: dict[str, int] = {}
        self._precomputed_matrix: np.ndarray = np.empty((0, self.embedding_dim), dtype=np.float32)
        self._precomputed_matrix.flags.writeable = False
        logger.info("EmbeddingService initialized.")

    def _load_service_config(self) -> dict:
        """Load YAML configuration once for model metadata and embedding paths."""
        if self._config:
            return self._config
        if self._config_path.exists():
            self._config = load_config(self._config_path)
        else:
            logger.warning(
                f"Config file not found at {self._config_path}; using default embedding settings."
            )
            self._config = {}

        embeddings_cfg = self._config.get("embeddings", {})
        self.model_name = str(embeddings_cfg.get("model_name", DEFAULT_MODEL_NAME))
        self.embedding_dim = int(embeddings_cfg.get("dimension", EMBEDDING_DIM))
        return self._config

    async def load_model(self) -> None:
        """Load the configured SentenceTransformer model."""
        self._load_service_config()
        model_path = os.getenv("MODEL_PATH", self.model_name)
        logger.info(f"Attempting to load model '{self.model_name}' from: {model_path}")

        try:
            self.model = SentenceTransformer(
                model_path,
                device="cpu",
                truncate_dim=self.embedding_dim,
                backend="torch",
                local_files_only=True,
                model_kwargs={"dtype": "float32"},
            )
            logger.info(f"Model '{self.model_name}' loaded successfully from {model_path}.")
        except Exception as e:
            logger.exception(f"Error loading model from {model_path}")
            raise RuntimeError(f"Failed to load model: {e}") from e

    def load_precomputed_embeddings(self) -> EmbeddingStore:
        """Load and validate configured pre-calculated embedding artifacts into memory."""
        config = self._load_service_config()
        embeddings_path_env = os.getenv("EMBEDDINGS_PATH")
        embeddings_dir = embeddings_path_env if embeddings_path_env else None
        require_precomputed = _parse_bool_env("REQUIRE_PRECOMPUTED_EMBEDDINGS", default=False)

        store = load_configured_embeddings(
            config=config,
            embeddings_dir=embeddings_dir,
            expected_model_name=self.model_name,
            expected_dim=self.embedding_dim,
            require_precomputed=require_precomputed,
        )

        self._word_to_index = dict(store.word_to_index)
        if len(store) > 0:
            raw_matrix = np.frombuffer(store.vectors_bytes, dtype="<f4").reshape(
                len(store), store.embedding_dim
            )
            matrix = np.ascontiguousarray(raw_matrix, dtype=np.float32)
        else:
            matrix = np.empty((0, self.embedding_dim), dtype=np.float32)
        matrix.flags.writeable = False
        self._precomputed_matrix = matrix
        return store

    @property
    def precomputed_count(self) -> int:
        """Return the number of unique words held in the in-memory embedding store."""
        return len(self._word_to_index)

    def get_model(self) -> SentenceTransformer:
        """Get the loaded model instance."""
        if self.model is None:
            logger.error("Attempted to get model before it was loaded. Returning RuntimeError.")
            raise RuntimeError("Model not loaded")
        return self.model

    async def resolve_embeddings(self, texts: list[str]) -> np.ndarray:
        """Resolve embeddings from memory first, batch-encoding only unique cache misses."""
        if not texts:
            return np.empty((0, self.embedding_dim), dtype=np.float32)

        hit_indices: list[int | None] = []
        unique_misses: list[str] = []
        miss_positions: dict[str, int] = {}

        for text in texts:
            store_idx = self._word_to_index.get(text)
            hit_indices.append(store_idx)
            if store_idx is None and text not in miss_positions:
                miss_positions[text] = len(unique_misses)
                unique_misses.append(text)

        if not unique_misses:
            resolved_indices = [idx for idx in hit_indices if idx is not None]
            return self._precomputed_matrix[resolved_indices]

        model = self.get_model()
        encoded = await asyncio.to_thread(
            model.encode,
            unique_misses,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        encoded_arr = np.asarray(encoded, dtype=np.float32)
        if encoded_arr.ndim == 1:
            encoded_arr = encoded_arr.reshape(1, -1)

        if len(unique_misses) == len(texts) and all(idx is None for idx in hit_indices):
            return encoded_arr

        result = np.empty((len(texts), encoded_arr.shape[1]), dtype=np.float32)
        for i, text in enumerate(texts):
            store_idx = hit_indices[i]
            if store_idx is not None:
                result[i] = self._precomputed_matrix[store_idx]
            else:
                result[i] = encoded_arr[miss_positions[text]]
        return result


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for FastAPI application."""
    logger.info("Starting up embedding service lifespan.")
    embedding_service = EmbeddingService()
    await embedding_service.load_model()
    embedding_service.load_precomputed_embeddings()
    app.state.embedding_service = embedding_service
    yield
    logger.info("Shutting down embedding service lifespan.")


app = FastAPI(
    title="Embedding Gemma API",
    description="A FastAPI service providing text embeddings using the Gemma model",
    version=get_version(),
    lifespan=lifespan,
)


@app.post("/v1/embeddings", response_model=EmbeddingResponse)
async def create_embedding(request: EmbeddingRequest, req: Request) -> EmbeddingResponse:
    """Create embeddings for the provided text(s)."""
    logger.info(f"Received embedding request for model: {request.model}")
    logger.debug(f"Embedding request details: {request.model_dump_json()}")
    texts = request.input if isinstance(request.input, list) else [request.input]
    logger.debug(f"Number of texts for embedding: {len(texts)}")

    try:
        embeddings = await req.app.state.embedding_service.resolve_embeddings(texts)
        logger.debug(f"Resolved {len(embeddings)} embeddings.")

        data = [
            {"object": "embedding", "embedding": embedding.tolist(), "index": i}
            for i, embedding in enumerate(embeddings)
        ]

        total_tokens = sum((text.count(" ") + 1 if text else 0) * 1.3 for text in texts)
        logger.info(f"Approximate token usage for embedding: {int(total_tokens)}")

        response = EmbeddingResponse(
            object="list",
            model=request.model,
            data=data,
            usage={
                "prompt_tokens": int(total_tokens),
                "total_tokens": int(total_tokens),
            },
        )
        logger.debug(f"Embedding response: {response.model_dump_json()}")
        return response

    except Exception as e:
        logger.exception(f"Embedding generation failed for request: {request.model_dump_json()}")
        raise HTTPException(status_code=500, detail=f"Embedding generation failed: {str(e)}") from e


@app.post("/v1/get_similarity")
async def get_similarity(request: SimilarityRequest, req: Request) -> SimilarityResponse:
    """Calculate cosine similarity between text1 and each entry in text2."""
    logger.info(f"Received similarity request for: {request.text1}, text2: {request.text2}")
    logger.info(f"Similarity request details: {request.model_dump_json()}")
    if not request.text2:
        return SimilarityResponse(similarity_score=[])

    try:
        resolved = await req.app.state.embedding_service.resolve_embeddings(
            [request.text1, *request.text2]
        )
        embedding1 = resolved[0:1]
        embedding2 = resolved[1:]
        similarities = (embedding1 @ embedding2.T)[0].tolist()
        logger.info(f"Calculated similarities: {similarities}")

        response = SimilarityResponse(similarity_score=similarities)
        logger.info(f"Similarity response: {response.model_dump_json()}")
        return response

    except Exception as e:
        logger.exception(f"Similarity calculation failed for request: {request.model_dump_json()}")
        raise HTTPException(
            status_code=500, detail=f"Similarity calculation failed: {str(e)}"
        ) from e


@app.get("/health")
async def health_check(req: Request) -> dict[str, str]:
    """Health check endpoint for the service."""
    logger.debug("Received health check request.")
    try:
        model = req.app.state.embedding_service.get_model()
        _ = await asyncio.to_thread(model.encode, ["test"], convert_to_numpy=True)
        logger.info("Health check successful: Model is loaded and responsive.")
        return {"status": "healthy", "model": "loaded", "version": get_version()}
    except Exception as e:
        logger.error(f"Health check failed: Model not loaded or not responsive. Error: {e}")
        raise HTTPException(status_code=503, detail=f"Service unhealthy: {str(e)}") from e


if __name__ == "__main__":
    import uvicorn

    logger.info("Starting Uvicorn server for embedding service.")
    uvicorn.run(app, host="0.0.0.0", port=8000)
