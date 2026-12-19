"""Phase 10 End-to-End System Integration Test across all 10 required scenarios."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.testclient import TestClient

from app.agents.monitoring_agent import MonitoringAgent
from app.agents.orchestration_config import OrchestrationConfig
from app.db.session import Base
from app.digital_twin.usd_scene import STATUS_BEACON_COLORS
from app.main import create_app
from app.services.execution_adapter import SimulatedExecutionAdapter, TransientExecutionError


@pytest.fixture
def phase10_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "phase10_e2e.db"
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
        app.state.digital_twin_service._scene_path = scene_file
        app.state.digital_twin_service._assets_path = assets_file
        yield client, app


def _wait_for_workflow_on_machine(client: TestClient, machine_id: str, timeout: float = 6.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        wfs = client.get(f"/api/agents/orchestration/workflows?machine_id={machine_id}&limit=10").json()
        if wfs:
            return wfs[0]
        time.sleep(0.15)
    raise AssertionError(f"Timed out waiting for workflow on {machine_id}")


def test_phase10_complete_10_scenarios_e2e(phase10_client) -> None:
    client, app = phase10_client

    # Start all 4 agents
    for agent_path in ("monitoring", "predictive", "decision", "orchestration"):
        assert client.post(f"/api/agents/{agent_path}/start").status_code == 200

    # Scenario 1: Normal machine operation -> zero anomalies, healthy twin
    assert client.post("/api/simulation/start", json={"tick_interval_seconds": 0.25}).status_code == 200
    time.sleep(0.6)
    assert client.post("/api/simulation/stop").status_code == 200
    assert len(client.get("/api/agents/monitoring/findings?status=active").json()) == 0
    twin_all = client.get("/api/digital-twin/machines").json()
    assert len(twin_all) == 5
    assert all(m["pose"]["visual_state"] == "healthy" for m in twin_all)

    # Scenario 2 & 7: Critical temperature anomaly on M-102 + Human Approval + Twin sync
    trig_temp = client.post(
        "/api/simulation/trigger-event",
        json={"machine_id": "M-102", "event_type": "temperature_anomaly", "severity": "critical"},
    )
    assert trig_temp.status_code == 200
    wf_m102 = _wait_for_workflow_on_machine(client, "M-102")
    assert wf_m102["current_state"] == "awaiting_approval"
    assert wf_m102["approval_request"] is not None
    assert len(wf_m102["executions"]) == 0  # Blocked until approved

    # Twin reflects critical M-102
    twin_m102 = client.get("/api/digital-twin/machines/M-102").json()
    assert twin_m102["pose"]["visual_state"] == "critical"
    assert twin_m102["pose"]["beacon_color_rgb"] == list(STATUS_BEACON_COLORS["critical"])

    # Approve request -> safe simulated execution completes
    approval_id = wf_m102["approval_request"]["approval_id"]
    app_resp = client.post(
        f"/api/approvals/{approval_id}/approve",
        json={"reviewer_id": "qa_lead_01", "comment": "Verified thermal spike; simulated isolation approved"},
    )
    assert app_resp.status_code == 200
    app_body = app_resp.json()
    assert app_body["approval"]["approval_status"] == "approved"
    assert app_body["workflow"]["current_state"] == "completed"
    assert len(app_body["workflow"]["executions"]) >= 1
    assert all(ex["execution_mode"] == "simulation" and ex["success"] for ex in app_body["workflow"]["executions"])

    # Scenario 9: Duplicate workflow prevention for same source decision
    dec_id = UUID(wf_m102["source_decision_id"])
    orch = app.state.orchestration_agent
    wf_dup, created = client.portal.call(orch.orchestrate_decision, dec_id)
    assert created is False
    assert str(wf_dup.id) == wf_m102["workflow_id"]

    # Scenario 3 & 8: Excessive vibration on M-101 (critical) + Human Rejection (never executes)
    trig_vib = client.post(
        "/api/simulation/trigger-event",
        json={"machine_id": "M-101", "event_type": "excessive_vibration", "severity": "critical"},
    )
    assert trig_vib.status_code == 200
    wf_m101 = _wait_for_workflow_on_machine(client, "M-101")
    assert wf_m101["current_state"] == "awaiting_approval"
    rej_resp = client.post(
        f"/api/approvals/{wf_m101['approval_request']['approval_id']}/reject",
        json={"reviewer_id": "qa_lead_01", "comment": "False alarm; sensor calibration pending"},
    )
    assert rej_resp.status_code == 200
    rej_body = rej_resp.json()
    assert rej_body["approval"]["approval_status"] == "rejected"
    assert rej_body["workflow"]["current_state"] == "rejected"
    assert len(rej_body["workflow"]["executions"]) == 0

    # Scenario 4: Low hydraulic pressure on M-102 (high severity -> finding + risk + decision)
    assert client.post("/api/simulation/reset").status_code == 200
    trig_press = client.post(
        "/api/simulation/trigger-event",
        json={"machine_id": "M-102", "event_type": "low_hydraulic_pressure", "severity": "high"},
    )
    assert trig_press.status_code == 200
    wf_press = _wait_for_workflow_on_machine(client, "M-102")
    assert wf_press is not None

    # Scenario 5: Excessive motor load on M-103 (non-disruptive inspection/ticket executes in sim mode)
    trig_load = client.post(
        "/api/simulation/trigger-event",
        json={"machine_id": "M-103", "event_type": "excessive_motor_load", "severity": "critical"},
    )
    assert trig_load.status_code == 200
    wf_m103 = _wait_for_workflow_on_machine(client, "M-103")
    assert wf_m103["current_state"] in ("completed", "awaiting_approval")

    # Scenario 6: Machine breakdown on M-105 (requires human approval)
    trig_bd = client.post(
        "/api/simulation/trigger-event",
        json={"machine_id": "M-105", "event_type": "machine_breakdown", "severity": "critical"},
    )
    assert trig_bd.status_code == 200
    wf_m105 = _wait_for_workflow_on_machine(client, "M-105")
    assert wf_m105["current_state"] == "awaiting_approval"

    # Scenario 10: Failed execution and recovery via POST /api/agents/orchestration/workflows/{id}/retry
    target_action = wf_m105["action_plan"][0]["action_name"]
    calls: Dict[str, int] = {}

    async def transient_fail_once(action_name: str, machine_id: str, params: dict) -> dict:
        calls[action_name] = calls.get(action_name, 0) + 1
        if action_name == target_action and calls[action_name] == 1:
            raise TransientExecutionError("Simulated transient outage")
        return {"simulated": True, "action": action_name, "machine_id": machine_id}

    orch._adapter = SimulatedExecutionAdapter(custom_handler=transient_fail_once)
    orch._config = OrchestrationConfig(max_retries=1, retry_backoff_seconds=0.01)

    # Approve M-105 -> exhausts initial max_retries=1 -> state='failed'
    ap_m105_id = wf_m105["approval_request"]["approval_id"]
    fail_res = client.post(
        f"/api/approvals/{ap_m105_id}/approve",
        json={"reviewer_id": "qa_lead_01", "comment": "Test failure recovery"},
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["workflow"]["current_state"] == "failed"

    # Now retry via API -> skips already-succeeded steps and completes
    retry_res = client.post(f"/api/agents/orchestration/workflows/{wf_m105['workflow_id']}/retry")
    assert retry_res.status_code == 200
    assert retry_res.json()["current_state"] == "completed"

    # Reset simulation and verify Monitoring finding resolution & Digital Twin recovery via live healthy ticks
    assert client.post("/api/simulation/reset").status_code == 200
    assert client.post("/api/simulation/start", json={"tick_interval_seconds": 0.2}).status_code == 200
    time.sleep(0.5)
    assert client.post("/api/simulation/stop").status_code == 200
    deadline = time.time() + 4.0
    while time.time() < deadline:
        active_m105 = client.get("/api/agents/monitoring/findings?machine_id=M-105&status=active").json()
        if len(active_m105) == 0:
            break
        time.sleep(0.1)
    assert len(client.get("/api/agents/monitoring/findings?machine_id=M-105&status=active").json()) == 0
    assert client.post("/api/digital-twin/sync").status_code == 200
    twin_m105 = client.get("/api/digital-twin/machines/M-105").json()
    assert twin_m105["pose"]["visual_state"] == "healthy"
