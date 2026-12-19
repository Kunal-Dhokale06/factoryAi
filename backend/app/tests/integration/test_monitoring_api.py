"""Integration tests for Monitoring Agent API endpoints, event-driven stream, and WebSocket."""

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
def monitoring_client(tmp_path: Path):
    db_file = tmp_path / "monitoring_api_test.db"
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


def test_monitoring_lifecycle_endpoints_and_duplicate_start(monitoring_client: TestClient) -> None:
    status_resp = monitoring_client.get("/api/agents/monitoring/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["is_running"] is False

    start_resp = monitoring_client.post("/api/agents/monitoring/start")
    assert start_resp.status_code == 200
    assert start_resp.json()["status"]["is_running"] is True

    dup_resp = monitoring_client.post("/api/agents/monitoring/start")
    assert dup_resp.status_code == 409
    assert dup_resp.json()["code"] == "MONITORING_AGENT_ALREADY_RUNNING"

    stop_resp = monitoring_client.post("/api/agents/monitoring/stop")
    assert stop_resp.status_code == 200
    assert stop_resp.json()["status"]["is_running"] is False


def test_realtime_simulator_to_monitoring_findings_messages_and_ws(
    monitoring_client: TestClient,
) -> None:
    with monitoring_client.websocket_connect("/ws/factory") as ws:
        initial = ws.receive_json()
        assert initial["event_type"] == "simulation_status"

        # Start Monitoring Agent and Simulator
        assert monitoring_client.post("/api/agents/monitoring/start").status_code == 200
        assert (
            monitoring_client.post(
                "/api/simulation/start", json={"tick_interval_seconds": 0.15}
            ).status_code
            == 200
        )

        # Let normal ticks flow briefly; should not trigger critical alerts
        time.sleep(0.4)
        critical_before = monitoring_client.get(
            "/api/agents/monitoring/findings?severity=critical"
        ).json()
        assert len(critical_before) == 0

        # Trigger critical temperature anomaly on M-102
        trig = monitoring_client.post(
            "/api/simulation/trigger-event",
            json={
                "machine_id": "M-102",
                "event_type": "temperature_anomaly",
                "severity": "critical",
            },
        )
        assert trig.status_code == 200

        # Allow async consumer task to process triggered reading & subsequent ticks
        time.sleep(0.45)

        # Drain WebSocket messages to confirm monitoring_finding and agent_message broadcasts
        ws_events = set()
        for _ in range(20):
            msg = ws.receive_json()
            ws_events.add(msg["event_type"])
            if "monitoring_finding" in ws_events and "agent_message" in ws_events:
                break

        assert "monitoring_finding" in ws_events
        assert "agent_message" in ws_events

        # Stop simulator and agent cleanly
        assert monitoring_client.post("/api/simulation/stop").status_code == 200
        assert monitoring_client.post("/api/agents/monitoring/stop").status_code == 200

    # Verify persisted findings, deduplication, detail endpoint, stats, and messages
    findings_resp = monitoring_client.get(
        "/api/agents/monitoring/findings?machine_id=M-102&severity=critical&status=active"
    )
    assert findings_resp.status_code == 200
    findings = findings_resp.json()
    assert len(findings) == 1  # Deduplicated despite multiple simulator ticks!
    finding = findings[0]
    assert finding["anomaly_type"] == "high_temperature"
    assert finding["sensor_name"] == "temperature"
    assert finding["confidence_method"] == "deterministic_rule_based"
    assert finding["occurrence_count"] >= 1

    detail_resp = monitoring_client.get(f"/api/agents/monitoring/findings/{finding['anomaly_id']}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["machine_id"] == "M-102"

    missing_resp = monitoring_client.get(
        "/api/agents/monitoring/findings/00000000-0000-0000-0000-000000000000"
    )
    assert missing_resp.status_code == 404

    stats_resp = monitoring_client.get("/api/agents/monitoring/statistics")
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["active_findings"] >= 1
    assert stats["total_messages_published"] >= 1
    assert stats["readings_processed"] >= 5

    msgs_resp = monitoring_client.get("/api/agents/monitoring/messages?machine_id=M-102")
    assert msgs_resp.status_code == 200
    msgs = msgs_resp.json()
    assert msgs["count"] == 1  # Only 1 published message due to deduplication
    assert msgs["messages"][0]["receiver_agent"] == "predictive_intelligence_agent"
    assert msgs["messages"][0]["status"] == "published"
    assert msgs["messages"][0]["priority"] == "critical"
