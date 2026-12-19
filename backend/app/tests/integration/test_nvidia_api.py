"""API tests for /api/nvidia/* endpoints plus gated live NVIDIA NIM integration tests."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.testclient import TestClient

from app.db.session import Base
from app.main import create_app
from app.nvidia.config import NvidiaSettings
from app.nvidia.embedding_service import NvidiaEmbeddingService
from app.nvidia.nemotron_service import FactoryReasoningContext, NemotronReasoningService
from app.nvidia.nim_client import NvidiaNimClient


@pytest.fixture
def nvidia_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        "app.nvidia.nim_client.get_nvidia_settings",
        lambda: NvidiaSettings(_env_file=None, NVIDIA_API_KEY="", NVIDIA_AI_ENABLED=False),
    )
    db_file = tmp_path / "nvidia_api_test.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"

    async def _create_schema() -> None:
        engine = create_async_engine(db_url)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(_create_schema())

    app = create_app(database_url=db_url, auto_start_override=False)
    with TestClient(app) as client:
        yield client


def test_nvidia_status_models_rag_and_eval_endpoints(nvidia_client: TestClient) -> None:
    status_resp = nvidia_client.get("/api/nvidia/status")
    assert status_resp.status_code == 200
    body = status_resp.json()
    assert "api_key_configured" in body
    assert "nim_connectivity" in body
    assert "rag_status" in body
    assert "nemo_evaluation" in body
    # Ensure secret key is never exposed
    assert "nvidia_api_key" not in body

    models_resp = nvidia_client.get("/api/nvidia/models")
    assert models_resp.status_code == 200
    assert len(models_resp.json()["documented_nim_models"]) >= 1

    rag_status = nvidia_client.get("/api/nvidia/rag/status")
    assert rag_status.status_code == 200
    assert rag_status.json()["documents_indexed"] == 0

    # Test RAG ingest & search with explicit local fallback when no NVIDIA API key is set
    ingest_resp = nvidia_client.post(
        "/api/nvidia/rag/ingest",
        json={
            "doc_code": "test-sop-01",
            "title": "Test Hydraulic Inspection SOP",
            "category": "maintenance_procedure",
            "machine_type": "hydraulic_press",
            "content": "Inspect hydraulic seals and pressure relief valve before restarting press.",
            "allow_local_fallback": True,
        },
    )
    assert ingest_resp.status_code == 200
    assert ingest_resp.json()["embedding_provider"] == "local_deterministic_fallback"

    search_resp = nvidia_client.post(
        "/api/nvidia/rag/search",
        json={
            "query": "hydraulic seals relief valve",
            "top_k": 3,
            "allow_local_fallback": True,
        },
    )
    assert search_resp.status_code == 200
    assert search_resp.json()["match_count"] == 1
    assert search_resp.json()["matches"][0]["doc_code"] == "test-sop-01"

    eval_resp = nvidia_client.get("/api/nvidia/evaluation/summary")
    assert eval_resp.status_code == 200
    assert "nat_readiness" in eval_resp.json()
    assert "observed_metrics" in eval_resp.json()


def test_unconfigured_inference_and_embeddings_fail_honestly(nvidia_client: TestClient) -> None:
    inf_resp = nvidia_client.post(
        "/api/nvidia/test-inference",
        json={
            "context": {"machine_id": "M-102", "sensor_readings": {"temperature": 95.0}},
            "allow_fallback": False,
        },
    )
    assert inf_resp.status_code == 503

    emb_resp = nvidia_client.post(
        "/api/nvidia/test-embeddings",
        json={"texts": ["hydraulic press maintenance"], "allow_local_fallback": False},
    )
    assert emb_resp.status_code == 503


@pytest.mark.skipif(
    not NvidiaSettings().has_api_key,
    reason="Live NVIDIA_API_KEY not configured; skipping real NVIDIA NIM integration test.",
)
async def test_live_nvidia_nim_inference_and_embeddings() -> None:
    """Real integration test executed ONLY when valid NVIDIA_API_KEY is present."""
    settings = NvidiaSettings(NVIDIA_AI_ENABLED=True)
    client = NvidiaNimClient(settings=settings)
    conn = await client.check_connectivity()
    assert conn["connected"] is True

    nemotron = NemotronReasoningService(nim_client=client)
    reasoning = await nemotron.reason(
        FactoryReasoningContext(
            machine_id="M-102",
            machine_name="Hydraulic Press",
            sensor_readings={"temperature": 95.0, "hydraulic_pressure": 100.0},
        )
    )
    assert reasoning.provider == "nvidia_nemotron"

    emb = NvidiaEmbeddingService(nim_client=client)
    vec_batch = await emb.embed_texts(["hydraulic press thermal inspection"], input_type="query")
    assert vec_batch.is_nvidia_embedding is True
    assert vec_batch.dimension == settings.nvidia_embedding_dim
