"""Integration tests for Phase 5 Decision Agent API, 3-agent chain, and WebSocket."""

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
def decision_client(tmp_path: Path):
    db_file = tmp_path / "decision_api_test.db"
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


def test_decision_rules_status_and_lifecycle_endpoints(decision_client: TestClient) -> None:
    rules = decision_client.get("/api/agents/decision/rules")
    assert rules.status_code == 200
    rule_ids = {r["rule_id"] for r in rules.json()["rules"]}
    assert {
        "RULE_A_CRITICAL_TEMPERATURE",
        "RULE_B_HIGH_VIBRATION",
        "RULE_C_HIGH_PREDICTIVE_RISK",
        "RULE_D_REPEATED_ANOMALIES",
        "RULE_E_OFFLINE_MACHINE",
        "RULE_F_CONFLICTING_FINDINGS",
    }.issubset(rule_ids)

    st = decision_client.get("/api/agents/decision/status")
    assert st.status_code == 200
    assert st.json()["is_running"] is False

    assert decision_client.post("/api/agents/decision/start").status_code == 200
    assert decision_client.post("/api/agents/decision/start").status_code == 409
    assert decision_client.post("/api/agents/decision/stop").status_code == 200


def test_full_three_agent_realtime_chain_and_ws(decision_client: TestClient) -> None:
    with decision_client.websocket_connect("/ws/factory") as ws:
        initial = ws.receive_json()
        assert initial["event_type"] == "simulation_status"

        # Start all 3 agents + simulator
        assert decision_client.post("/api/agents/decision/start").status_code == 200
        assert decision_client.post("/api/agents/predictive/start").status_code == 200
        assert decision_client.post("/api/agents/monitoring/start").status_code == 200
        assert (
            decision_client.post(
                "/api/simulation/start", json={"tick_interval_seconds": 0.2}
            ).status_code
            == 200
        )

        time.sleep(0.5)

        # Trigger critical temperature anomaly on M-102 -> hits Rule A & requires human approval
        trig = decision_client.post(
            "/api/simulation/trigger-event",
            json={
                "machine_id": "M-102",
                "event_type": "temperature_anomaly",
                "severity": "critical",
            },
        )
        assert trig.status_code == 200

        time.sleep(0.9)

        ws_events = set()
        for _ in range(60):
            msg = ws.receive_json()
            ws_events.add(msg["event_type"])
            if {"monitoring_finding", "predictive_assessment", "operational_decision"}.issubset(
                ws_events
            ):
                break

        assert "monitoring_finding" in ws_events
        assert "predictive_assessment" in ws_events
        assert "operational_decision" in ws_events
        assert "agent_message" in ws_events

        assert decision_client.post("/api/simulation/stop").status_code == 200
        assert decision_client.post("/api/agents/monitoring/stop").status_code == 200
        assert decision_client.post("/api/agents/predictive/stop").status_code == 200
        assert decision_client.post("/api/agents/decision/stop").status_code == 200

    # Verify decisions, pending approvals, detail, history, machine decisions, messages, and stats
    decisions = decision_client.get("/api/agents/decision/decisions?machine_id=M-102").json()
    assert len(decisions) >= 1
    d = decisions[0]
    assert d["requires_human_approval"] is True
    assert d["decision_status"] == "pending_approval"
    assert d["decision_priority"] == "critical"

    pending = decision_client.get("/api/agents/decision/decisions/pending-approval").json()
    assert any(p["decision_id"] == d["decision_id"] for p in pending)

    detail = decision_client.get(f"/api/agents/decision/decisions/{d['decision_id']}").json()
    assert len(detail["evidence_items"]) >= 2
    assert len(detail["rule_evaluations"]) == 6
    assert detail["approval_record"]["status"] == "pending"

    hist = decision_client.get(
        f"/api/agents/decision/decisions/{d['decision_id']}/history"
    ).json()
    assert len(hist) >= 1
    assert hist[0]["new_status"] == "pending_approval"

    machine_decs = decision_client.get("/api/agents/decision/machines/M-102/decisions").json()
    assert len(machine_decs) >= 1

    msgs = decision_client.get("/api/agents/decision/messages?machine_id=M-102").json()
    assert msgs["count"] >= 1
    assert msgs["messages"][0]["sender_agent"] == "decision_making_agent"
    assert msgs["messages"][0]["receiver_agent"] == "execution_orchestration_agent"
    assert msgs["messages"][0]["status"] == "published"

    stats = decision_client.get("/api/agents/decision/statistics").json()
    assert stats["total_decisions"] >= 1
    assert stats["pending_approval_decisions"] >= 1
    assert stats["messages_published"] >= 1
