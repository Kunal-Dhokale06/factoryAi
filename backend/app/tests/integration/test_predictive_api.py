"""Integration tests for Phase 4 Predictive Agent API, real-time chain, and WebSocket."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.testclient import TestClient

from app.db.session import Base
from app.main import create_app


@pytest.fixture
def predictive_client(tmp_path: Path):
    db_file = tmp_path / "predictive_api_test.db"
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


def test_predictive_lifecycle_and_machine_risk_endpoints(predictive_client: TestClient) -> None:
    st = predictive_client.get("/api/agents/predictive/status")
    assert st.status_code == 200
    assert st.json()["is_running"] is False

    start_resp = predictive_client.post("/api/agents/predictive/start")
    assert start_resp.status_code == 200
    assert start_resp.json()["status"]["is_running"] is True

    dup = predictive_client.post("/api/agents/predictive/start")
    assert dup.status_code == 409

    # On-demand machine risk endpoint works cleanly for M-101 even with minimal history
    risk_resp = predictive_client.get("/api/agents/predictive/machines/M-101/risk")
    assert risk_resp.status_code == 200
    risk_data = risk_resp.json()
    assert risk_data["machine_id"] == "M-101"
    assert risk_data["risk_level"] == "low"

    missing = predictive_client.get("/api/agents/predictive/machines/M-999/risk")
    assert missing.status_code == 404

    stop_resp = predictive_client.post("/api/agents/predictive/stop")
    assert stop_resp.status_code == 200
    assert stop_resp.json()["status"]["is_running"] is False


def test_realtime_simulator_monitoring_predictive_chain_and_ws(
    predictive_client: TestClient,
) -> None:
    with predictive_client.websocket_connect("/ws/factory") as ws:
        initial = ws.receive_json()
        assert initial["event_type"] == "simulation_status"

        # Start Predictive Agent, Monitoring Agent, and Simulator
        assert predictive_client.post("/api/agents/predictive/start").status_code == 200
        assert predictive_client.post("/api/agents/monitoring/start").status_code == 200
        assert (
            predictive_client.post(
                "/api/simulation/start", json={"tick_interval_seconds": 0.2}
            ).status_code
            == 200
        )

        # Let some normal sensor history accumulate
        time.sleep(0.55)

        # Inject critical hydraulic pressure drop on M-102
        trig = predictive_client.post(
            "/api/simulation/trigger-event",
            json={
                "machine_id": "M-102",
                "event_type": "low_hydraulic_pressure",
                "severity": "critical",
            },
        )
        assert trig.status_code == 200

        # Allow event-driven chain (Simulator -> Monitoring -> Predictive -> WS) to settle
        time.sleep(0.75)

        ws_events = set()
        for _ in range(40):
            msg = ws.receive_json()
            ws_events.add(msg["event_type"])
            if "predictive_assessment" in ws_events and "agent_message" in ws_events:
                break

        assert "monitoring_finding" in ws_events
        assert "predictive_assessment" in ws_events
        assert "agent_message" in ws_events

        assert predictive_client.post("/api/simulation/stop").status_code == 200
        assert predictive_client.post("/api/agents/monitoring/stop").status_code == 200
        assert predictive_client.post("/api/agents/predictive/stop").status_code == 200

    # Verify persisted assessments, detail endpoint, recommendations, messages, and stats
    assessments = predictive_client.get("/api/agents/predictive/assessments?machine_id=M-102").json()
    assert len(assessments) >= 1
    latest = assessments[0]
    assert latest["potential_failure_category"] == "hydraulic_system_failure"
    assert latest["risk_level"] in ("high", "critical")
    assert latest["scoring_methodology"] == "deterministic_weighted_risk_model"

    detail = predictive_client.get(
        f"/api/agents/predictive/assessments/{latest['assessment_id']}"
    )
    assert detail.status_code == 200
    assert detail.json()["machine_id"] == "M-102"

    recs = predictive_client.get("/api/agents/predictive/recommendations?machine_id=M-102").json()
    assert len(recs) >= 1
    assert recs[0]["status"] == "pending_decision"

    msgs = predictive_client.get("/api/agents/predictive/messages?machine_id=M-102").json()
    assert msgs["count"] >= 1
    assert msgs["messages"][0]["sender_agent"] == "predictive_intelligence_agent"
    assert msgs["messages"][0]["receiver_agent"] == "decision_making_agent"
    assert msgs["messages"][0]["status"] == "published"

    stats = predictive_client.get("/api/agents/predictive/statistics").json()
    assert stats["total_assessments"] >= 1
    assert stats["total_recommendations"] >= 1
    assert stats["messages_consumed"] >= 1
    assert stats["messages_published"] >= 1
