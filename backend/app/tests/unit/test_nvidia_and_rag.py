"""Mocked unit tests for Phase 7 NVIDIA NIM, Nemotron, Embeddings, RAG, and HIL safety."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agents.decision_agent import DecisionMakingAgent
from app.agents.orchestration_agent import ExecutionOrchestrationAgent
from app.api.ws.manager import FactoryWebSocketManager
from app.db.session import Base
from app.models.decision import DecisionEvidence, OperationalDecision
from app.models.factory import FactoryMachine
from app.models.monitoring import MonitoringFinding
from app.nvidia.config import NvidiaSettings
from app.nvidia.embedding_service import NvidiaEmbeddingService
from app.nvidia.nemotron_service import FactoryReasoningContext, NemotronReasoningService
from app.nvidia.nim_client import NvidiaNimClient, NvidiaServiceError
from app.services.rag.rag_service import FactoryKnowledgeRagService, chunk_text


def _test_settings(**overrides) -> NvidiaSettings:
    defaults = {
        "NVIDIA_API_KEY": SecretStr("nvapi-test-mock-key"),
        "NVIDIA_BASE_URL": "https://integrate.api.nvidia.com/v1",
        "NVIDIA_NIM_MODEL": "nvidia/llama-3.3-nemotron-super-49b-v1.5",
        "NVIDIA_EMBEDDING_MODEL": "nvidia/llama-3.2-nv-embedqa-1b-v2",
        "NVIDIA_EMBEDDING_DIM": 64,
        "NVIDIA_REQUEST_TIMEOUT": 5.0,
        "NVIDIA_AI_ENABLED": True,
        "NVIDIA_MAX_RETRIES": 1,
        "NVIDIA_ALLOW_LOCAL_EMBEDDING_FALLBACK": False,
    }
    defaults.update(overrides)
    return NvidiaSettings(**defaults)


async def test_nim_request_construction_and_transient_retry() -> None:
    captured_requests: list[httpx.Request] = []
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(503, text="Service temporarily unavailable")
        return httpx.Response(
            200,
            json={
                "model": "nvidia/llama-3.3-nemotron-super-49b-v1.5",
                "choices": [{"message": {"content": json.dumps({
                    "situation_summary": "High temperature on M-102.",
                    "relevant_evidence": ["temp=95 C"],
                    "possible_causes": ["Coolant blockage"],
                    "recommended_actions": ["Inspect coolant loop"],
                    "risk_considerations": ["Requires human approval"],
                    "explanation": "Thermal overload evidence."
                })}}],
            },
        )

    client = NvidiaNimClient(
        settings=_test_settings(),
        transport=httpx.MockTransport(handler),
    )
    nemotron = NemotronReasoningService(nim_client=client)
    out = await nemotron.reason(
        FactoryReasoningContext(machine_id="M-102", sensor_readings={"temperature": 95.0})
    )
    assert attempts["count"] == 2
    assert captured_requests[0].headers["authorization"] == "Bearer nvapi-test-mock-key"
    body = json.loads(captured_requests[0].content.decode("utf-8"))
    assert body["model"] == "nvidia/llama-3.3-nemotron-super-49b-v1.5"
    assert out.provider == "nvidia_nemotron"
    assert out.advisory_only is True


async def test_nim_auth_error_timeout_and_schema_validation() -> None:
    # 1. Auth error (401)
    auth_client = NvidiaNimClient(
        settings=_test_settings(),
        transport=httpx.MockTransport(lambda req: httpx.Response(401, text="Unauthorized")),
    )
    with pytest.raises(NvidiaServiceError) as exc_auth:
        await auth_client.list_models()
    assert exc_auth.value.code == "NVIDIA_AUTH_FAILED"
    assert "nvapi-test-mock-key" not in exc_auth.value.message

    # 2. Timeout
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=request)

    timeout_client = NvidiaNimClient(
        settings=_test_settings(NVIDIA_MAX_RETRIES=0),
        transport=httpx.MockTransport(timeout_handler),
    )
    with pytest.raises(NvidiaServiceError) as exc_to:
        await timeout_client.chat_completion([{"role": "user", "content": "hi"}])
    assert exc_to.value.code == "NVIDIA_TIMEOUT"

    # 3. Invalid Nemotron JSON schema
    bad_schema_client = NvidiaNimClient(
        settings=_test_settings(),
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"only_partial": true}'}}]},
            )
        ),
    )
    with pytest.raises(NvidiaServiceError) as exc_val:
        await NemotronReasoningService(bad_schema_client).reason(
            FactoryReasoningContext(machine_id="M-101")
        )
    assert exc_val.value.code == "NEMOTRON_SCHEMA_VALIDATION_FAILED"


async def test_missing_credentials_and_unavailable_fallback_behavior() -> None:
    no_key_client = NvidiaNimClient(
        settings=_test_settings(NVIDIA_API_KEY=SecretStr(""), NVIDIA_AI_ENABLED=True)
    )
    conn = await no_key_client.check_connectivity()
    assert conn["connected"] is False
    assert conn["status"] == "unconfigured"

    nemotron = NemotronReasoningService(nim_client=no_key_client)
    with pytest.raises(NvidiaServiceError) as exc:
        await nemotron.reason(FactoryReasoningContext(machine_id="M-101"), allow_fallback=False)
    assert exc.value.code == "NVIDIA_API_KEY_MISSING"

    fallback_out = await nemotron.reason(
        FactoryReasoningContext(machine_id="M-101"), allow_fallback=True
    )
    assert fallback_out.provider == "unavailable_fallback"

    # Embedding missing credentials without fallback -> raises
    emb_strict = NvidiaEmbeddingService(nim_client=no_key_client)
    with pytest.raises(NvidiaServiceError):
        await emb_strict.embed_texts(["hello"], allow_local_fallback=False)

    # Explicit local fallback -> clearly marked is_nvidia_embedding=False
    emb_fallback = await emb_strict.embed_texts(["hello"], allow_local_fallback=True)
    assert emb_fallback.provider == "local_deterministic_fallback"
    assert emb_fallback.is_nvidia_embedding is False
    assert emb_fallback.dimension == 64


async def test_embedding_dimension_validation() -> None:
    wrong_dim_client = NvidiaNimClient(
        settings=_test_settings(NVIDIA_EMBEDDING_DIM=128),
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={"model": "nvidia/llama-3.2-nv-embedqa-1b-v2", "data": [{"index": 0, "embedding": [0.1, 0.2, 0.3]}]},
            )
        ),
    )
    svc = NvidiaEmbeddingService(nim_client=wrong_dim_client)
    with pytest.raises(NvidiaServiceError) as exc:
        await svc.embed_texts(["test"])
    assert exc.value.code == "EMBEDDING_DIMENSION_MISMATCH"


async def test_rag_chunking_ingestion_and_retrieval(tmp_path: Path) -> None:
    chunks = chunk_text("A " * 400, chunk_size=120, chunk_overlap=20)
    assert len(chunks) > 2

    db_file = tmp_path / "rag_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    try:
        # Use mocked NVIDIA embedding service
        def emb_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            inputs = body["input"]
            data = []
            for idx, txt in enumerate(inputs):
                lower = txt.lower()
                if "hydraulic" in lower or "pressure" in lower:
                    vec = [0.95, 0.05] + [0.0] * 62
                else:
                    vec = [0.05, 0.95] + [0.0] * 62
                data.append({"index": idx, "embedding": vec})
            return httpx.Response(200, json={"model": "nvidia/llama-3.2-nv-embedqa-1b-v2", "data": data})

        emb_svc = NvidiaEmbeddingService(
            nim_client=NvidiaNimClient(
                settings=_test_settings(NVIDIA_EMBEDDING_DIM=64),
                transport=httpx.MockTransport(emb_handler),
            )
        )
        rag = FactoryKnowledgeRagService(
            session_factory=session_factory,
            embedding_service=emb_svc,
            knowledge_dir=tmp_path / "empty_kb",
        )

        # Empty directory check
        empty_ingest = await rag.ingest_directory()
        assert empty_ingest["ingested_count"] == 0

        # Ingest two documents
        res1 = await rag.ingest_document(
            doc_code="hyd-guide-01",
            title="Hydraulic Pressure Relief Troubleshooting",
            category="troubleshooting",
            machine_type="hydraulic_press",
            content="Check hydraulic reservoir level, pump intake seals, and relief valve pressure drop.",
            source_uri="test_upload",
        )
        res2 = await rag.ingest_document(
            doc_code="cnc-guide-01",
            title="CNC Spindle Alignment Manual",
            category="manual",
            machine_type="cnc_cutting_machine",
            content="Verify spindle chuck runout and CNC bearing lubrication.",
            source_uri="test_upload",
        )
        assert res1["status"] == "indexed"
        assert res1["embedding_provider"] == "nvidia_nim"
        assert res2["status"] == "indexed"

        search_res = await rag.search(query="low hydraulic pressure leak", top_k=2)
        assert search_res["match_count"] == 2
        assert search_res["matches"][0]["doc_code"] == "hyd-guide-01"
        assert "hyd-guide-01" in search_res["assembled_context"]
    finally:
        await engine.dispose()


async def test_human_approval_cannot_be_bypassed_by_nemotron(tmp_path: Path) -> None:
    db_file = tmp_path / "hil_preserved.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    try:
        # Mock Nemotron suggesting "auto execute immediately without approval"
        mock_client = NvidiaNimClient(
            settings=_test_settings(),
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "content": json.dumps(
                                        {
                                            "situation_summary": "Critical thermal event",
                                            "relevant_evidence": ["temperature=95C"],
                                            "possible_causes": ["Cooling failure"],
                                            "recommended_actions": ["Immediately stop machine automatically"],
                                            "risk_considerations": ["High thermal risk"],
                                            "explanation": "Execute immediately.",
                                        }
                                    )
                                }
                            }
                        ]
                    },
                )
            ),
        )
        nemotron = NemotronReasoningService(nim_client=mock_client)
        ws_mgr = FactoryWebSocketManager()

        now = datetime.now(timezone.utc)
        async with session_factory() as session:
            async with session.begin():
                session.add(
                    FactoryMachine(
                        id="M-102",
                        name="Hydraulic Press",
                        machine_type="hydraulic_press",
                        line_id="LINE-A",
                        usd_prim_path="/Factory/Lines/LINE_A/M_102",
                        operating_status="critical",
                        health_status="critical",
                        health_score=25.0,
                        production_count=10,
                        sensor_config={"temperature": {"normal_min": 40.0, "normal_max": 68.0, "critical_high": 88.0}},
                        latest_readings={"temperature": 95.0},
                    )
                )
                session.add(
                    MonitoringFinding(
                        id=uuid4(),
                        machine_id="M-102",
                        machine_name="Hydraulic Press",
                        sensor_name="temperature",
                        observed_value=95.0,
                        expected_operating_range={"min": 40.0, "max": 68.0},
                        anomaly_type="high_temperature",
                        severity="critical",
                        confidence_score=0.95,
                        detection_timestamp=now,
                        last_observed_at=now,
                        occurrence_count=1,
                        explanation="Critical temperature",
                        recommended_next_investigation="Inspect cooling",
                        status="active",
                    )
                )

        dec = DecisionMakingAgent(
            session_factory=session_factory,
            ws_manager=ws_mgr,
            nemotron_service=nemotron,
        )
        await dec.initialize()
        decision, _ = await dec.evaluate_machine_decision("M-102")
        advisory = await dec.generate_ai_advisory(decision)
        assert advisory is not None
        assert advisory["advisory_only"] is True
        # Deterministic HIL controls remain strictly enforced
        assert decision.requires_human_approval is True
        assert decision.decision_status == "pending_approval"

        orch = ExecutionOrchestrationAgent(
            session_factory=session_factory,
            ws_manager=ws_mgr,
            decision_agent=dec,
            nemotron_service=nemotron,
        )
        await orch.initialize()
        wf, _ = await orch.orchestrate_decision(decision.id)
        assert wf.current_state == "awaiting_approval"
        assert len(wf.executions) == 0
    finally:
        await engine.dispose()
