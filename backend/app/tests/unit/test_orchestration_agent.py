"""Deterministic unit & persistence tests for Phase 6 Execution & Orchestration Agent."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agents.decision_agent import DecisionMakingAgent
from app.agents.monitoring_agent import MonitoringAgent
from app.agents.orchestration_agent import ExecutionOrchestrationAgent
from app.agents.orchestration_config import OrchestrationConfig
from app.agents.predictive_agent import PredictiveIntelligenceAgent
from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import ConflictError, DomainValidationError
from app.db.session import Base
from app.models.decision import DecisionEvidence, OperationalDecision
from app.models.factory import FactoryMachine
from app.models.monitoring import AgentMessage
from app.models.orchestration import (
    ExecutionRecord,
    ExecutionWorkflow,
    WorkflowApprovalRequest,
)
from app.services.execution_adapter import SimulatedExecutionAdapter, TransientExecutionError
from app.services.simulator.engine import FactorySimulatorEngine


@pytest.fixture
async def orchestration_env(tmp_path: Path):
    db_file = tmp_path / "orchestration_unit.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    ws_mgr = FactoryWebSocketManager()
    sim = FactorySimulatorEngine(session_factory=session_factory, ws_manager=ws_mgr)
    await sim.initialize_factory()

    mon = MonitoringAgent(session_factory=session_factory, ws_manager=ws_mgr, simulator=sim)
    await mon.initialize()
    pred = PredictiveIntelligenceAgent(
        session_factory=session_factory, ws_manager=ws_mgr, monitoring_agent=mon
    )
    await pred.initialize()
    dec = DecisionMakingAgent(
        session_factory=session_factory,
        ws_manager=ws_mgr,
        monitoring_agent=mon,
        predictive_agent=pred,
    )
    await dec.initialize()
    orch = ExecutionOrchestrationAgent(
        session_factory=session_factory, ws_manager=ws_mgr, decision_agent=dec
    )
    await orch.initialize()

    try:
        yield orch, dec, pred, mon, sim, session_factory, ws_mgr
    finally:
        for ag in (orch, dec, pred, mon):
            if ag.is_running:
                await ag.stop()
        if sim.is_loop_active:
            await sim.stop()
        await engine.dispose()


async def _seed_decision(
    session_factory,
    machine_id: str = "M-102",
    category: str = "emergency_isolation",
    priority: str = "critical",
    requires_approval: bool = True,
) -> OperationalDecision:
    now = datetime.now(timezone.utc)
    async with session_factory() as session:
        async with session.begin():
            d = OperationalDecision(
                id=uuid4(),
                machine_id=machine_id,
                machine_name="Hydraulic Press",
                decision_category=category,
                decision_priority=priority,
                priority_score=88.0 if priority == "critical" else 35.0,
                priority_breakdown={"anomaly_severity": 25.0},
                recommended_action=f"Action for {category} on {machine_id}",
                reasoning_explanation="Deterministic test decision.",
                requires_human_approval=requires_approval,
                decision_status="pending_approval" if requires_approval else "approved",
                has_conflict=False,
                source_agent_messages=[],
                input_fingerprint=f"fp-{uuid4()}",
                created_at=now,
            )
            session.add(d)
            await session.flush()
            session.add(
                DecisionEvidence(
                    id=uuid4(),
                    decision_id=d.id,
                    machine_id=machine_id,
                    evidence_type="machine_state",
                    source_id=machine_id,
                    summary="Test evidence",
                    details={"test": True},
                    created_at=now,
                )
            )
            msg = AgentMessage(
                message_id=uuid4(),
                sender_agent="decision_making_agent",
                receiver_agent="execution_orchestration_agent",
                message_type="operational_decision_created",
                machine_id=machine_id,
                timestamp=now,
                priority=priority,
                payload={"decision_id": str(d.id)},
                status="published",
            )
            session.add(msg)
            return d


async def test_execution_adapter_safety_and_timeout() -> None:
    with pytest.raises(DomainValidationError) as exc:
        SimulatedExecutionAdapter(execution_mode="physical_plc")
    assert exc.value.code == "UNSUPPORTED_EXECUTION_MODE"

    adapter = SimulatedExecutionAdapter(execution_mode="simulation", timeout_seconds=1.0)
    for action in (
        "create_maintenance_ticket",
        "notify_maintenance_team",
        "request_machine_inspection",
        "schedule_preventive_maintenance",
        "simulate_machine_shutdown",
        "simulate_machine_isolation",
    ):
        res = await adapter.execute_action(action, "M-102", {"priority": "critical"})
        assert res.success is True
        assert res.result is not None
        assert res.result["simulated"] is True

    async def slow_handler(_a, _m, _p):
        await asyncio.sleep(0.2)
        return {}

    timeout_adapter = SimulatedExecutionAdapter(timeout_seconds=0.05, custom_handler=slow_handler)
    t_res = await timeout_adapter.execute_action("create_maintenance_ticket", "M-102", {})
    assert t_res.success is False
    assert "timed out" in (t_res.error_details or "")


async def test_workflow_creation_duplicate_prevention_and_invalid_transitions(
    orchestration_env,
) -> None:
    orch, _, _, _, _, session_factory, _ = orchestration_env
    d = await _seed_decision(session_factory)

    async with session_factory() as session:
        msg = (
            await session.execute(
                select(AgentMessage).where(
                    AgentMessage.receiver_agent == "execution_orchestration_agent"
                )
            )
        ).scalar_one()

    wf1 = await orch.process_incoming_message(orch._serialize_message(msg))
    assert wf1 is not None
    assert wf1.current_state == "awaiting_approval"
    assert wf1.approval_request is not None
    assert wf1.approval_request.approval_status == "pending"
    assert len(wf1.executions) == 0  # Must NOT execute before approval!

    # Duplicate decision orchestration returns same workflow
    wf2, created2 = await orch.orchestrate_decision(d.id)
    assert created2 is False
    assert wf2.id == wf1.id

    # Invalid transitions rejected
    with pytest.raises(ConflictError) as exc:
        orch.validate_transition("awaiting_approval", "executing")
    assert exc.value.code == "INVALID_WORKFLOW_TRANSITION"

    with pytest.raises(ConflictError):
        orch.validate_transition("rejected", "executing")


async def test_approval_executes_simulated_actions_and_preserves_machine(orchestration_env) -> None:
    orch, _, _, _, _, session_factory, _ = orchestration_env
    d = await _seed_decision(session_factory)
    wf, _ = await orch.orchestrate_decision(d.id)
    assert wf.approval_request is not None

    approval, completed_wf = await orch.approve_request(
        approval_id=wf.approval_request.id,
        reviewer_id="engineer.sam",
        comment="Approved simulated isolation and shutdown",
    )
    assert approval.approval_status == "approved"
    assert completed_wf.current_state == "completed"
    assert len(completed_wf.executions) == 4
    assert all(ex.execution_mode == "simulation" and ex.success for ex in completed_wf.executions)

    # Physical/simulated machine operating_status was NOT forced offline by simulated shutdown
    async with session_factory() as session:
        m102 = await session.get(FactoryMachine, "M-102")
        assert m102 is not None
        assert m102.operating_status == "running"


async def test_rejection_and_expired_approval_never_execute(orchestration_env) -> None:
    orch, _, _, _, _, session_factory, _ = orchestration_env

    # 1. Rejection flow
    d_rej = await _seed_decision(session_factory, machine_id="M-101")
    wf_rej, _ = await orch.orchestrate_decision(d_rej.id)
    app_rej, wf_after_rej = await orch.reject_request(
        wf_rej.approval_request.id, reviewer_id="lead.maya", comment="False alarm"
    )
    assert app_rej.approval_status == "rejected"
    assert wf_after_rej.current_state == "rejected"
    assert len(wf_after_rej.executions) == 0

    with pytest.raises(ConflictError):
        await orch.cancel_workflow(wf_after_rej.id, "lead.maya", "Already rejected")

    # 2. Expired approval flow
    d_exp = await _seed_decision(session_factory, machine_id="M-103")
    wf_exp, _ = await orch.orchestrate_decision(d_exp.id)
    async with session_factory() as session:
        async with session.begin():
            app_row = await session.get(WorkflowApprovalRequest, wf_exp.approval_request.id)
            app_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)

    with pytest.raises(ConflictError) as exc:
        await orch.approve_request(wf_exp.approval_request.id, reviewer_id="operator.alex")
    assert exc.value.code == "APPROVAL_EXPIRED"

    async with session_factory() as session:
        wf_check = await session.get(ExecutionWorkflow, wf_exp.id)
        assert wf_check.current_state == "failed"
        execs = (
            await session.execute(
                select(ExecutionRecord).where(ExecutionRecord.workflow_id == wf_exp.id)
            )
        ).scalars().all()
        assert len(execs) == 0


async def test_transient_retry_idempotency_recovery_and_cancellation(orchestration_env) -> None:
    _, _, _, _, _, session_factory, ws_mgr = orchestration_env

    call_counts: dict[str, int] = {}

    async def flaky_handler(action_name: str, machine_id: str, params: dict) -> dict:
        call_counts[action_name] = call_counts.get(action_name, 0) + 1
        # First action succeeds once, second action fails twice transiently then succeeds on retry!
        if action_name == "notify_maintenance_team" and call_counts[action_name] <= 2:
            raise TransientExecutionError("Temporary notification bus glitch")
        return {"simulated": True, "action": action_name, "machine_id": machine_id}

    flaky_adapter = SimulatedExecutionAdapter(custom_handler=flaky_handler)
    orch = ExecutionOrchestrationAgent(
        session_factory=session_factory,
        ws_manager=ws_mgr,
        execution_adapter=flaky_adapter,
        config=OrchestrationConfig(max_retries=2, retry_backoff_seconds=0.01),
    )

    # Non-critical preventive decision executes without human approval & retries transient fault
    d_pm = await _seed_decision(
        session_factory,
        machine_id="M-104",
        category="preventive_maintenance",
        priority="medium",
        requires_approval=False,
    )
    wf_pm, _ = await orch.orchestrate_decision(d_pm.id)
    assert wf_pm.current_state == "completed"
    assert wf_pm.retry_count == 2
    assert len(wf_pm.executions) == 3

    # Test fail -> retry_failed_workflow idempotency (skips already-succeeded steps)
    call_counts.clear()

    async def fail_then_recover_handler(action_name: str, machine_id: str, params: dict) -> dict:
        call_counts[action_name] = call_counts.get(action_name, 0) + 1
        if action_name == "notify_maintenance_team" and call_counts[action_name] <= 3:
            raise TransientExecutionError("Outage beyond initial max_retries")
        return {"simulated": True, "action": action_name}

    orch2 = ExecutionOrchestrationAgent(
        session_factory=session_factory,
        ws_manager=ws_mgr,
        execution_adapter=SimulatedExecutionAdapter(custom_handler=fail_then_recover_handler),
        config=OrchestrationConfig(max_retries=1, retry_backoff_seconds=0.01),
    )
    d_fail = await _seed_decision(
        session_factory,
        machine_id="M-105",
        category="diagnostic_inspection",
        priority="medium",
        requires_approval=False,
    )
    wf_fail, _ = await orch2.orchestrate_decision(d_fail.id)
    assert wf_fail.current_state == "failed"
    assert call_counts["request_machine_inspection"] == 1

    # Now recover: request_machine_inspection must NOT re-execute (idempotency!)
    recovered = await orch2.retry_failed_workflow(wf_fail.id)
    assert recovered.current_state == "completed"
    assert call_counts["request_machine_inspection"] == 1

    # Cancellation test on awaiting_approval workflow
    d_cancel = await _seed_decision(session_factory, machine_id="M-101")
    wf_cancel, _ = await orch2.orchestrate_decision(d_cancel.id)
    cancelled = await orch2.cancel_workflow(wf_cancel.id, "op.dan", "Maintenance window moved")
    assert cancelled.current_state == "cancelled"
    assert cancelled.approval_request.approval_status == "cancelled"


async def test_orchestration_start_stop_duplicate_guard(orchestration_env) -> None:
    orch, _, _, _, _, _, _ = orchestration_env
    st = await orch.start()
    assert st["is_running"] is True
    with pytest.raises(ConflictError):
        await orch.start()
    stopped = await orch.stop()
    assert stopped["is_running"] is False
