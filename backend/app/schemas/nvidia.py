"""Pydantic v2 schemas for Phase 7 NVIDIA AI Infrastructure and RAG endpoints."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from app.nvidia.nemotron_service import FactoryReasoningContext, NemotronReasoningOutput


class NvidiaModelsResponse(BaseModel):
    """Configured and available NVIDIA NIM model identifiers."""

    configured_nim_model: str
    configured_embedding_model: str
    configured_embedding_dim: int
    base_url: str
    documented_nim_models: List[str]
    documented_embedding_models: List[str]
    live_models_queried: bool
    live_models: List[str] = Field(default_factory=list)
    note: str


class TestInferenceRequest(BaseModel):
    """Request payload for testing NVIDIA Nemotron structured inference."""

    context: FactoryReasoningContext
    model: Optional[str] = None
    allow_fallback: bool = False


class TestEmbeddingsRequest(BaseModel):
    """Request payload for testing NVIDIA Embedding NIM."""

    texts: List[str] = Field(min_length=1, max_length=32)
    input_type: Literal["passage", "query"] = "query"
    model: Optional[str] = None
    allow_local_fallback: Optional[bool] = None


class TestEmbeddingsResponse(BaseModel):
    """Response from embedding generation diagnostic endpoint."""

    provider: str
    is_nvidia_embedding: bool
    model: str
    dimension: int
    count: int
    sample_vector_prefix: List[float]


class RagIngestRequest(BaseModel):
    """Request to ingest a document or scan knowledge_base/documents/."""

    doc_code: Optional[str] = Field(default=None, min_length=2, max_length=128)
    title: Optional[str] = Field(default=None, min_length=2, max_length=255)
    category: Literal[
        "manual",
        "maintenance_procedure",
        "troubleshooting",
        "safety_guideline",
        "historical_maintenance",
    ] = "manual"
    machine_type: Optional[str] = None
    content: Optional[str] = None
    source_uri: str = "api_upload"
    chunk_size: int = Field(default=500, ge=100, le=2000)
    chunk_overlap: int = Field(default=80, ge=0, le=500)
    allow_local_fallback: Optional[bool] = None


class RagSearchRequest(BaseModel):
    """Semantic similarity search request against Factory Knowledge RAG."""

    query: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    category: Optional[str] = None
    machine_type: Optional[str] = None
    allow_local_fallback: Optional[bool] = None
