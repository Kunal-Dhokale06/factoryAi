"""Phase 9 tests for OpenUSD scene generation, validation, Digital Twin APIs, and WS sync."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.testclient import TestClient

from app.db.session import Base
from app.digital_twin.usd_scene import (
    STATUS_BEACON_COLORS,
    ensure_openusd_scene,
    get_openusd_info,
    validate_openusd_scene,
)
from app.main import create_app


@pytest.fixture
def twin_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "twin_test.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"

    scene_file = tmp_path / "omniverse" / "scenes" / "factory_main.usda"
    assets_file = tmp_path / "omniverse" / "assets" / "machine_assemblies.usda"

    monkeypatch.setattr("app.digital_twin.usd_scene.OMNIVERSE_SCENE_PATH", scene_file)
    monkeypatch.setattr("app.digital_twin.usd_scene.OMNIVERSE_ASSETS_PATH", assets_file)
    monkeypatch.setattr("app.digital_twin.twin_service.OMNIVERSE_SCENE_PATH", scene_file)
    monkeypatch.setattr("app.digital_twin.twin_service.OMNIVERSE_ASSETS_PATH", assets_file)

    async def _create_schema() -> None:
        engine = create_async_engine(db_url)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(_create_schema())
    app = create_app(database_url=db_url, auto_start_override=False)
    with TestClient(app) as client:
        # Patch service paths directly onto initialized instance as well
        app.state.digital_twin_service._scene_path = scene_file
        app.state.digital_twin_service._assets_path = assets_file
        yield client, scene_file, assets_file


def test_openusd_scene_generation_and_status(twin_client) -> None:
    client, scene_file, assets_file = twin_client
    pxr_ok, _ = get_openusd_info()
    assert pxr_ok is True

    # Ensure sync creates and validates OpenUSD assets and scene
    sync_resp = client.post("/api/digital-twin/sync")
    assert sync_resp.status_code == 200
    sync_body = sync_resp.json()
    assert sync_body["synced_count"] == 5
    assert sync_body["usd_stage_updated"] is True
    assert scene_file.exists()
    assert assets_file.exists()

    validation = validate_openusd_scene(scene_file)
    assert validation["valid"] is True
    assert validation["default_prim"] == "Factory"
    assert set(validation["machines_present"]) == {"M-101", "M-102", "M-103", "M-104", "M-105"}

    status_resp = client.get("/api/digital-twin/status")
    assert status_resp.status_code == 200
    status = status_resp.json()
    assert status["openusd_pxr_available"] is True
    assert status["omniverse_kit_installed"] is False
    assert status["isaac_sim_installed"] is False
    assert status["hardware_profile"] == "browser_webgl_integrated_gpu_compatible"
    assert status["scene_valid"] is True

    scene_resp = client.get("/api/digital-twin/scene")
    assert scene_resp.status_code == 200
    scene_json = scene_resp.json()
    assert scene_json["root_node"]["path"] == "/Factory"
    assert len(scene_json["machines"]) == 5

    missing_resp = client.get("/api/digital-twin/machines/M-999")
    assert missing_resp.status_code == 404


def test_digital_twin_critical_anomaly_agent_sync_and_ws(twin_client) -> None:
    client, scene_file, assets_file = twin_client
    assert ensure_openusd_scene([], scene_path=scene_file, assets_path=assets_file)[1] is True

    assert client.post("/api/agents/monitoring/start").status_code == 200
    assert client.post("/api/agents/predictive/start").status_code == 200
    assert client.post("/api/agents/decision/start").status_code == 200
    assert client.post("/api/agents/orchestration/start").status_code == 200

    with client.websocket_connect("/ws/factory") as ws:
        init_frame = ws.receive_json()
        assert init_frame["event_type"] == "simulation_status"

        # Trigger critical temperature anomaly on M-102
        trig = client.post(
            "/api/simulation/trigger-event",
            json={"machine_id": "M-102", "event_type": "temperature_anomaly", "severity": "critical"},
        )
        assert trig.status_code == 200

        # Allow event-driven agents to persist finding, assessment, decision, workflow
        deadline = time.time() + 6.0
        twin_m102 = None
        while time.time() < deadline:
            res = client.get("/api/digital-twin/machines/M-102")
            assert res.status_code == 200
            body = res.json()
            if (
                body["pose"]["visual_state"] == "critical"
                and len(body["active_anomalies"]) >= 1
                and body["latest_predictive"] is not None
                and body["latest_decision"] is not None
                and body["latest_workflow"] is not None
            ):
                twin_m102 = body
                break
            time.sleep(0.15)

        assert twin_m102 is not None
        assert twin_m102["pose"]["beacon_color_rgb"] == list(STATUS_BEACON_COLORS["critical"])
        assert twin_m102["latest_workflow"]["current_state"] == "awaiting_approval"

        # Sync USD stage and confirm WebSocket broadcast
        sync_resp = client.post("/api/digital-twin/sync")
        assert sync_resp.status_code == 200

        saw_twin_sync = False
        for _ in range(25):
            msg = ws.receive_json()
            if msg.get("event_type") == "digital_twin_sync":
                saw_twin_sync = True
                assert msg["data"]["synced_count"] == 5
                break
        assert saw_twin_sync is True

    # Reset simulation and confirm twin recovers to healthy (green beacon)
    assert client.post("/api/simulation/reset").status_code == 200
    sync_after = client.post("/api/digital-twin/sync")
    assert sync_after.status_code == 200
    m102_recovered = client.get("/api/digital-twin/machines/M-102").json()
    assert m102_recovered["pose"]["visual_state"] == "healthy"
    assert m102_recovered["pose"]["beacon_color_rgb"] == list(STATUS_BEACON_COLORS["healthy"])
