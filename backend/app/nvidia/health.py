"""Honest health & readiness aggregation for NVIDIA AI integrations."""

from __future__ import annotations

from typing import Any, Dict

from app.nvidia.embedding_service import NvidiaEmbeddingService
from app.nvidia.nemo_evaluation import NemoEvaluationService
from app.nvidia.nim_client import NvidiaNimClient
from app.services.rag.rag_service import FactoryKnowledgeRagService


class NvidiaHealthService:
    """Aggregates honest connectivity and readiness across all NVIDIA components."""

    def __init__(
        self,
        nim_client: NvidiaNimClient,
        embedding_service: NvidiaEmbeddingService,
        rag_service: FactoryKnowledgeRagService,
        eval_service: NemoEvaluationService,
    ) -> None:
        self._nim = nim_client
        self._emb = embedding_service
        self._rag = rag_service
        self._eval = eval_service

    async def get_status(self, probe_live: bool = False) -> Dict[str, Any]:
        """Return full NVIDIA status without leaking API keys or faking connectivity."""
        settings = self._nim.settings
        if probe_live and settings.has_api_key:
            nim_conn = await self._nim.check_connectivity()
        elif not settings.has_api_key:
            nim_conn = {
                "connected": False,
                "status": "unconfigured",
                "detail": "NVIDIA_API_KEY is not set.",
                "base_url": settings.resolved_base_url,
            }
        else:
            nim_conn = {
                "connected": False,
                "status": "configured_not_probed",
                "detail": "API key present; pass ?probe=true or call POST /api/nvidia/test-inference to verify live connectivity.",
                "base_url": settings.resolved_base_url,
            }

        rag_status = await self._rag.get_status()
        nat_status = self._eval.get_nat_readiness()

        return {
            "nvidia_ai_enabled": settings.nvidia_ai_enabled,
            "api_key_configured": settings.has_api_key,
            "base_url": settings.resolved_base_url,
            "nim_model": settings.nvidia_nim_model,
            "embedding_model": settings.nvidia_embedding_model,
            "embedding_dim": settings.nvidia_embedding_dim,
            "request_timeout_seconds": settings.nvidia_request_timeout,
            "local_embedding_fallback_enabled": settings.nvidia_allow_local_embedding_fallback,
            "nim_connectivity": nim_conn,
            "rag_status": rag_status,
            "nemo_evaluation": nat_status,
        }
