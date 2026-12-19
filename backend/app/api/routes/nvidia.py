"""FastAPI routes for Phase 7 NVIDIA NIM, Nemotron, Embeddings, RAG, and NeMo Evaluation."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import (
    get_nemo_eval_service,
    get_nemotron_service,
    get_nvidia_embedding_service,
    get_nvidia_health_service,
    get_rag_service,
)
from app.core.exceptions import DomainValidationError
from app.nvidia.embedding_service import NvidiaEmbeddingService
from app.nvidia.health import NvidiaHealthService
from app.nvidia.nemo_evaluation import NemoEvaluationService
from app.nvidia.nemotron_service import NemotronReasoningOutput, NemotronReasoningService
from app.nvidia.nim_client import NvidiaServiceError
from app.schemas.nvidia import (
    NvidiaModelsResponse,
    RagIngestRequest,
    RagSearchRequest,
    TestEmbeddingsRequest,
    TestEmbeddingsResponse,
    TestInferenceRequest,
)
from app.services.rag.rag_service import FactoryKnowledgeRagService

router = APIRouter(prefix="/nvidia", tags=["nvidia-ai"])

_DOCUMENTED_NIM_MODELS = [
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "nvidia/llama-3.3-nemotron-super-49b-v1.5",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "nvidia/nemotron-3-ultra-550b-a55b",
]
_DOCUMENTED_EMBEDDING_MODELS = [
    "nvidia/nemotron-3.5-embed-1b",
    "nvidia/llama-3.2-nv-embedqa-1b-v2",
    "nvidia/nv-embedqa-e5-v5",
]


@router.get("/status")
async def get_nvidia_status(
    probe: bool = Query(default=False, description="Probe live NVIDIA NIM connectivity if API key is set"),
    health_service: NvidiaHealthService = Depends(get_nvidia_health_service),
) -> Dict[str, Any]:
    """Return honest connectivity and readiness status for all NVIDIA integrations."""
    return await health_service.get_status(probe_live=probe)


@router.get("/models", response_model=NvidiaModelsResponse)
async def get_nvidia_models(
    nemotron: NemotronReasoningService = Depends(get_nemotron_service),
) -> NvidiaModelsResponse:
    """List configured, documented, and (when accessible) live NVIDIA NIM models."""
    settings = nemotron.client.settings
    live_models: list[str] = []
    live_queried = False
    note = "NVIDIA_API_KEY not configured; returning documented catalog identifiers only."

    if settings.has_api_key:
        try:
            raw_models = await nemotron.client.list_models()
            live_models = [str(m.get("id", "")) for m in raw_models if m.get("id")][:50]
            live_queried = True
            note = f"Successfully queried live NVIDIA NIM /models ({len(live_models)} returned)."
        except NvidiaServiceError as exc:
            note = f"Live NIM /models query failed: {exc.message}"

    return NvidiaModelsResponse(
        configured_nim_model=settings.nvidia_nim_model,
        configured_embedding_model=settings.nvidia_embedding_model,
        configured_embedding_dim=settings.nvidia_embedding_dim,
        base_url=settings.resolved_base_url,
        documented_nim_models=_DOCUMENTED_NIM_MODELS,
        documented_embedding_models=_DOCUMENTED_EMBEDDING_MODELS,
        live_models_queried=live_queried,
        live_models=live_models,
        note=note,
    )


@router.post("/test-inference", response_model=NemotronReasoningOutput)
async def test_nemotron_inference(
    payload: TestInferenceRequest,
    nemotron: NemotronReasoningService = Depends(get_nemotron_service),
) -> NemotronReasoningOutput:
    """Run structured Nemotron decision-support inference on supplied factory context."""
    return await nemotron.reason(
        context=payload.context,
        model=payload.model,
        allow_fallback=payload.allow_fallback,
    )


@router.post("/test-embeddings", response_model=TestEmbeddingsResponse)
async def test_nvidia_embeddings(
    payload: TestEmbeddingsRequest,
    emb_service: NvidiaEmbeddingService = Depends(get_nvidia_embedding_service),
) -> TestEmbeddingsResponse:
    """Generate and validate embeddings via NVIDIA Embedding NIM (or explicit local fallback)."""
    batch = await emb_service.embed_texts(
        texts=payload.texts,
        input_type=payload.input_type,
        model=payload.model,
        allow_local_fallback=payload.allow_local_fallback,
    )
    return TestEmbeddingsResponse(
        provider=batch.provider,
        is_nvidia_embedding=batch.is_nvidia_embedding,
        model=batch.model,
        dimension=batch.dimension,
        count=len(batch.vectors),
        sample_vector_prefix=batch.vectors[0][:8],
    )


@router.get("/rag/status")
async def get_rag_status(
    rag_service: FactoryKnowledgeRagService = Depends(get_rag_service),
) -> Dict[str, Any]:
    """Return pgvector readiness and indexed knowledge document statistics."""
    return await rag_service.get_status()


@router.post("/rag/ingest")
async def ingest_rag_knowledge(
    payload: RagIngestRequest,
    rag_service: FactoryKnowledgeRagService = Depends(get_rag_service),
) -> Dict[str, Any]:
    """Ingest a supplied knowledge document or scan knowledge_base/documents/."""
    if payload.content is not None:
        if not payload.doc_code or not payload.title:
            raise DomainValidationError(
                "MISSING_DOCUMENT_METADATA",
                "Both 'doc_code' and 'title' are required when ingesting inline 'content'.",
            )
        return await rag_service.ingest_document(
            doc_code=payload.doc_code,
            title=payload.title,
            category=payload.category,
            content=payload.content,
            source_uri=payload.source_uri,
            machine_type=payload.machine_type,
            chunk_size=payload.chunk_size,
            chunk_overlap=payload.chunk_overlap,
            allow_local_fallback=payload.allow_local_fallback,
        )
    return await rag_service.ingest_directory(
        allow_local_fallback=payload.allow_local_fallback
    )


@router.post("/rag/search")
async def search_rag_knowledge(
    payload: RagSearchRequest,
    rag_service: FactoryKnowledgeRagService = Depends(get_rag_service),
) -> Dict[str, Any]:
    """Run semantic similarity search against indexed factory knowledge chunks."""
    return await rag_service.search(
        query=payload.query,
        top_k=payload.top_k,
        category=payload.category,
        machine_type=payload.machine_type,
        allow_local_fallback=payload.allow_local_fallback,
    )


@router.get("/evaluation/summary")
async def get_nemo_evaluation_summary(
    eval_service: NemoEvaluationService = Depends(get_nemo_eval_service),
) -> Dict[str, Any]:
    """Return NeMo Agent Toolkit readiness and observed multi-agent trace metrics."""
    return await eval_service.compute_trace_evaluation()
