"""End-to-end API and WebSocket tests for Phase 2 endpoints."""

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
def api_client(tmp_path: Path):
    db_file = tmp_path / "api_test.db"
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


def test_machines_and_sensors_endpoints(api_client: TestClient) -> None:
    health_resp = api_client.get("/api/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["database_connected"] is True

    machines_resp = api_client.get("/api/machines")
    assert machines_resp.status_code == 200
    machines = machines_resp.json()
    assert len(machines) == 5
    assert [m["id"] for m in machines] == ["M-101", "M-102", "M-103", "M-104", "M-105"]

    detail_resp = api_client.get("/api/machines/M-102")
    assert detail_resp.status_code == 200
    assert "hydraulic_pressure" in detail_resp.json()["sensor_config"]

    sensors_resp = api_client.get("/api/machines/M-103/sensors")
    assert sensors_resp.status_code == 200
    assert "motor_load" in sensors_resp.json()["readings"]

    missing_resp = api_client.get("/api/machines/M-999")
    assert missing_resp.status_code == 404
    assert missing_resp.json()["code"] == "MACHINE_NOT_FOUND"


def test_simulation_lifecycle_trigger_and_history(api_client: TestClient) -> None:
    status_resp = api_client.get("/api/simulation/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["is_running"] is False

    start_resp = api_client.post("/api/simulation/start", json={"tick_interval_seconds": 0.15})
    assert start_resp.status_code == 200
    assert start_resp.json()["status"]["is_running"] is True

    for _ in range(20):
        time.sleep(0.15)
        if api_client.get("/api/simulation/status").json()["tick_count"] >= 2:
            break

    stop_resp = api_client.post("/api/simulation/stop")
    assert stop_resp.status_code == 200
    assert stop_resp.json()["status"]["is_running"] is False
    assert stop_resp.json()["status"]["tick_count"] >= 2

    history_resp = api_client.get("/api/machines/M-101/history?limit=10")
    assert history_resp.status_code == 200
    assert history_resp.json()["count"] >= 2

    trigger_resp = api_client.post(
        "/api/simulation/trigger-event",
        json={
            "machine_id": "M-102",
            "event_type": "temperature_anomaly",
            "severity": "critical",
        },
    )
    assert trigger_resp.status_code == 200
    body = trigger_resp.json()
    assert body["event"]["machine_id"] == "M-102"
    assert body["event"]["severity"] == "critical"
    assert body["machine"]["health_status"] == "critical"

    events_resp = api_client.get("/api/events?machine_id=M-102&severity=critical")
    assert events_resp.status_code == 200
    assert len(events_resp.json()) >= 1

    reset_resp = api_client.post("/api/simulation/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["status"]["active_event_count"] == 0


def test_websocket_broadcasts_readings_and_events(api_client: TestClient) -> None:
    with api_client.websocket_connect("/ws/factory") as ws:
        initial = ws.receive_json()
        assert initial["event_type"] == "simulation_status"

        # Ping/pong check
        ws.send_text("ping")
        pong = ws.receive_json()
        assert pong["event_type"] == "pong"

        # Trigger critical event while connected to WebSocket
        trigger_resp = api_client.post(
            "/api/simulation/trigger-event",
            json={
                "machine_id": "M-104",
                "event_type": "abnormal_conveyor_speed",
                "severity": "high",
            },
        )
        assert trigger_resp.status_code == 200

        received_types = set()
        for _ in range(3):
            msg = ws.receive_json()
            received_types.add(msg["event_type"])

        assert "sensor_readings" in received_types
        assert "factory_event" in received_types
        assert "machine_status_changed" in received_types
