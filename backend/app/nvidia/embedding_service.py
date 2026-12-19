"""NVIDIA Embedding Model service with dimension validation and honest fallback."""

from __future__ import annotations

import hashlib
import logging
import math
from dataclasses import dataclass
from typing import List, Literal, Optional

from app.nvidia.nim_client import NvidiaNimClient, NvidiaServiceError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmbeddingBatchResult:
    """Typed embedding batch response explicitly identifying the vector provider."""

    vectors: List[List[float]]
    dimension: int
    model: str
    provider: Literal["nvidia_nim", "local_deterministic_fallback"]
    is_nvidia_embedding: bool


class NvidiaEmbeddingService:
    """Generates and validates vector embeddings via NVIDIA NIM Embedding Models."""

    def __init__(self, nim_client: Optional[NvidiaNimClient] = None) -> None:
        self._client = nim_client or NvidiaNimClient()

    @property
    def client(self) -> NvidiaNimClient:
        return self._client

    async def embed_texts(
        self,
        texts: List[str],
        input_type: Literal["passage", "query"] = "query",
        model: Optional[str] = None,
        allow_local_fallback: Optional[bool] = None,
    ) -> EmbeddingBatchResult:
        """Generate embeddings and validate exact vector dimensions."""
        if not texts:
            raise NvidiaServiceError(
                code="EMPTY_EMBEDDING_INPUT",
                message="Input text list cannot be empty.",
                status_code=422,
            )

        settings = self._client.settings
        target_model = model or settings.nvidia_embedding_model
        expected_dim = settings.nvidia_embedding_dim
        use_fallback = (
            allow_local_fallback
            if allow_local_fallback is not None
            else settings.nvidia_allow_local_embedding_fallback
        )

        if not settings.has_api_key:
            if not use_fallback:
                raise NvidiaServiceError(
                    code="NVIDIA_API_KEY_MISSING",
                    message="NVIDIA_API_KEY is not configured and local embedding fallback is disabled.",
                    status_code=503,
                )
            return self._local_fallback_embeddings(texts, expected_dim)

        try:
            resp = await self._client.create_embeddings(
                inputs=texts,
                model=target_model,
                input_type=input_type,
            )
            sorted_items = sorted(resp["data"], key=lambda item: item.get("index", 0))
            vectors: List[List[float]] = []
            for item in sorted_items:
                vec = item.get("embedding")
                if not isinstance(vec, list) or not vec:
                    raise NvidiaServiceError(
                        code="INVALID_EMBEDDING_VECTOR",
                        message="Embedding item missing non-empty float vector.",
                        status_code=502,
                    )
                if len(vec) != expected_dim:
                    raise NvidiaServiceError(
                        code="EMBEDDING_DIMENSION_MISMATCH",
                        message=(
                            f"Expected embedding dimension {expected_dim}, "
                            f"but NVIDIA NIM returned {len(vec)}."
                        ),
                        status_code=502,
                        details={"expected_dim": expected_dim, "actual_dim": len(vec)},
                    )
                vectors.append([float(x) for x in vec])

            return EmbeddingBatchResult(
                vectors=vectors,
                dimension=expected_dim,
                model=resp.get("model", target_model),
                provider="nvidia_nim",
                is_nvidia_embedding=True,
            )
        except NvidiaServiceError as exc:
            if use_fallback and exc.code in (
                "NVIDIA_API_KEY_MISSING",
                "NVIDIA_UNREACHABLE",
                "NVIDIA_TIMEOUT",
            ):
                logger.warning(
                    "Falling back to local deterministic embeddings (%s); NOT NVIDIA embeddings.",
                    exc.code,
                )
                return self._local_fallback_embeddings(texts, expected_dim)
            raise

    @staticmethod
    def _local_fallback_embeddings(texts: List[str], dim: int) -> EmbeddingBatchResult:
        """Deterministic feature-hashing fallback; explicitly flagged is_nvidia_embedding=False."""
        vectors: List[List[float]] = []
        for text in texts:
            vec = [0.0] * dim
            tokens = [t for t in text.lower().split() if t]
            if not tokens:
                tokens = ["empty"]
            for tok in tokens:
                digest = hashlib.sha256(tok.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:4], "big") % dim
                sign = 1.0 if (digest[4] % 2 == 0) else -1.0
                vec[idx] += sign
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([round(v / norm, 6) for v in vec])

        return EmbeddingBatchResult(
            vectors=vectors,
            dimension=dim,
            model="local-sha256-feature-hash-fallback",
            provider="local_deterministic_fallback",
            is_nvidia_embedding=False,
        )
