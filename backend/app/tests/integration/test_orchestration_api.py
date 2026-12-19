"""End-to-end Phase 6 integration tests: all 4 agents, HIL approvals, rejection, and WS."""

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
def full_client(tmp_path: Path):
    db_file = tmp_path / "phase6_api_test.db"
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


def test_orchestration_lifecycle_and_not_found_errors(full_client: TestClient) -> None:
    st = full_client.get("/api/agents/orchestration/status")
    assert st.status_code == 200
    assert st.json()["execution_mode"] == "simulation"
    assert st.json()["is_running"] is False

    assert full_client.post("/api/agents/orchestration/start").status_code == 200
    assert full_client.post("/api/agents/orchestration/start").status_code == 409
    assert full_client.post("/api/agents/orchestration/stop").status_code == 200

    assert (
        full_client.get("/api/approvals/00000000-0000-0000-0000-000000000000").status_code == 404
    )
    assert (
        full_client.get(
            "/api/agents/orchestration/workflows/00000000-0000-0000-0000-000000000000"
        ).status_code
        == 404
    )


def test_complete_four_agent_workflow_approval_and_rejection_with_ws(
    full_client: TestClient,
) -> None:
    with full_client.websocket_connect("/ws/factory") as ws:
        init = ws.receive_json()
        assert init["event_type"] == "simulation_status"

        # Start all 4 agents + simulator
        assert full_client.post("/api/agents/orchestration/start").status_code == 200
        assert full_client.post("/api/agents/decision/start").status_code == 200
        assert full_client.post("/api/agents/predictive/start").status_code == 200
        assert full_client.post("/api/agents/monitoring/start").status_code == 200
        assert (
            full_client.post("/api/simulation/start", json={"tick_interval_seconds": 0.2}).status_code
            == 200
        )

        time.sleep(0.5)

        # 1. Trigger critical temperature anomaly on M-102 -> awaits human approval
        trig1 = full_client.post(
            "/api/simulation/trigger-event",
            json={
                "machine_id": "M-102",
                "event_type": "temperature_anomaly",
                "severity": "critical",
            },
        )
        assert trig1.status_code == 200
        time.sleep(1.0)

        pending = full_client.get("/api/approvals/pending?machine_id=M-102").json()
        assert len(pending) >= 1
        approval_id = pending[0]["approval_id"]
        wf_id = pending[0]["workflow_id"]

        wf_before = full_client.get(f"/api/agents/orchestration/workflows/{wf_id}").json()
        assert wf_before["current_state"] == "awaiting_approval"
        assert len(wf_before["executions"]) == 0  # Cannot execute before approval

        # Approve via API -> executes simulated actions
        approve_resp = full_client.post(
            f"/api/approvals/{approval_id}/approve",
            json={"reviewer_id": "supervisor.kim", "comment": "Approved controlled isolation"},
        )
        assert approve_resp.status_code == 200
        approved_data = approve_resp.json()
        assert approved_data["approval"]["approval_status"] == "approved"
        assert approved_data["workflow"]["current_state"] == "completed"
        assert len(approved_data["workflow"]["executions"]) >= 2

        # 2. Trigger critical vibration on M-101 -> reject via API -> must NEVER execute
        trig2 = full_client.post(
            "/api/simulation/trigger-event",
            json={
                "machine_id": "M-101",
                "event_type": "excessive_vibration",
                "severity": "critical",
            },
        )
        assert trig2.status_code == 200
        time.sleep(1.0)

        pending_101 = full_client.get("/api/approvals/pending?machine_id=M-101").json()
        assert len(pending_101) >= 1
        rej_id = pending_101[0]["approval_id"]
        rej_wf_id = pending_101[0]["workflow_id"]

        reject_resp = full_client.post(
            f"/api/approvals/{rej_id}/reject",
            json={"reviewer_id": "supervisor.kim", "comment": "Operator inspecting manually"},
        )
        assert reject_resp.status_code == 200
        assert reject_resp.json()["approval"]["approval_status"] == "rejected"
        assert reject_resp.json()["workflow"]["current_state"] == "rejected"
        assert len(reject_resp.json()["workflow"]["executions"]) == 0

        # Stop simulator & all 4 agents cleanly
        assert full_client.post("/api/simulation/stop").status_code == 200
        assert full_client.post("/api/agents/monitoring/stop").status_code == 200
        assert full_client.post("/api/agents/predictive/stop").status_code == 200
        assert full_client.post("/api/agents/decision/stop").status_code == 200
        assert full_client.post("/api/agents/orchestration/stop").status_code == 200

        # Check WebSocket events received
        ws_types = set()
        for _ in range(120):
            try:
                msg = ws.receive_json()
                ws_types.add(msg["event_type"])
                if {
                    "workflow_created",
                    "approval_requested",
                    "approval_granted",
                    "approval_rejected",
                    "workflow_completed",
                }.issubset(ws_types):
                    break
            except Exception:
                break

        assert "workflow_created" in ws_types
        assert "approval_requested" in ws_types
        assert "approval_granted" in ws_types
        assert "approval_rejected" in ws_types
        assert "workflow_completed" in ws_types

    # Verify list endpoints, execution records, and statistics
    workflows = full_client.get("/api/agents/orchestration/workflows").json()
    assert len(workflows) >= 2

    execs = full_client.get(f"/api/agents/orchestration/executions?workflow_id={wf_id}").json()
    assert len(execs) >= 2

    rej_execs = full_client.get(
        f"/api/agents/orchestration/executions?workflow_id={rej_wf_id}"
    ).json()
    assert len(rej_execs) == 0

    stats = full_client.get("/api/agents/orchestration/statistics").json()
    assert stats["total_workflows"] >= 2
    assert stats["successful_executions"] >= 2
    assert stats["execution_mode"] == "simulation"
