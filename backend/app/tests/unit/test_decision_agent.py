"""Deterministic unit & persistence tests for Phase 5 Decision-Making Agent."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agents.decision_agent import DecisionMakingAgent
from app.agents.monitoring_agent import MonitoringAgent
from app.agents.predictive_agent import PredictiveIntelligenceAgent
from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import ConflictError
from app.db.session import Base
from app.models.decision import (
    ApprovalRecord,
    DecisionHistory,
    OperationalDecision,
    RuleEvaluationResult,
)
from app.models.factory import FactoryMachine, SensorReading
from app.models.monitoring import AgentMessage, MonitoringFinding
from app.models.predictive import PredictiveAssessment
from app.services.simulator.engine import FactorySimulatorEngine


@pytest.fixture
async def decision_env(tmp_path: Path):
    db_file = tmp_path / "decision_unit.db"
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
    try:
        yield dec, pred, mon, sim, session_factory
    finally:
        if dec.is_running:
            await dec.stop()
        if pred.is_running:
            await pred.stop()
        if mon.is_running:
            await mon.stop()
        if sim.is_loop_active:
            await sim.stop()
        await engine.dispose()


async def test_rule_a_critical_temperature_requires_human_approval(decision_env) -> None:
    dec, _, _, _, session_factory = decision_env
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        async with session.begin():
            m102 = await session.get(FactoryMachine, "M-102")
            assert m102 is not None
            m102.operating_status = "critical"
            m102.health_status = "critical"
            m102.health_score = 32.0
            m102.latest_readings = {"temperature": 96.0, "hydraulic_pressure": 185.0, "vibration": 1.5}
            session.add(
                MonitoringFinding(
                    id=uuid4(),
                    machine_id="M-102",
                    machine_name="Hydraulic Press",
                    sensor_name="temperature",
                    observed_value=96.0,
                    expected_operating_range={"min": 40.0, "max": 68.0, "unit": "C"},
                    anomaly_type="high_temperature",
                    severity="critical",
                    confidence_score=0.94,
                    detection_timestamp=now,
                    last_observed_at=now,
                    occurrence_count=1,
                    explanation="Critical temp 96.0 C",
                    recommended_next_investigation="Inspect cooling",
                    status="active",
                )
            )

    decision, created = await dec.evaluate_machine_decision("M-102")
    assert created is True
    assert decision.decision_category == "emergency_isolation"
    assert decision.decision_priority == "critical"
    assert decision.requires_human_approval is True
    assert decision.decision_status == "pending_approval"
    assert decision.approval_record is not None
    assert decision.approval_record.status == "pending"
    assert len(decision.history_entries) == 1
    assert decision.history_entries[0].new_status == "pending_approval"

    matched_rules = {r.rule_id for r in decision.rule_evaluations if r.matched}
    assert "RULE_A_CRITICAL_TEMPERATURE" in matched_rules


async def test_rule_b_high_vibration_and_rule_d_repeated_anomalies(decision_env) -> None:
    dec, _, _, _, session_factory = decision_env
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        async with session.begin():
            m101 = await session.get(FactoryMachine, "M-101")
            assert m101 is not None
            m101.operating_status = "critical"
            m101.health_status = "critical"
            m101.health_score = 40.0
            m101.latest_readings = {"temperature": 62.0, "vibration": 8.6, "rpm": 3500.0}
            session.add(
                MonitoringFinding(
                    id=uuid4(),
                    machine_id="M-101",
                    machine_name="CNC Cutting Machine",
                    sensor_name="vibration",
                    observed_value=8.6,
                    expected_operating_range={"min": 0.8, "max": 3.5, "unit": "mm/s"},
                    anomaly_type="excessive_vibration",
                    severity="critical",
                    confidence_score=0.92,
                    detection_timestamp=now - timedelta(minutes=10),
                    last_observed_at=now,
                    occurrence_count=4,
                    explanation="Excessive vibration 8.6 mm/s",
                    recommended_next_investigation="Inspect bearings",
                    status="active",
                )
            )
            session.add(
                MonitoringFinding(
                    id=uuid4(),
                    machine_id="M-101",
                    machine_name="CNC Cutting Machine",
                    sensor_name="rpm",
                    observed_value=2100.0,
                    expected_operating_range={"min": 2800.0, "max": 4500.0, "unit": "RPM"},
                    anomaly_type="abnormal_rpm",
                    severity="warning",
                    confidence_score=0.65,
                    detection_timestamp=now - timedelta(minutes=20),
                    last_observed_at=now - timedelta(minutes=15),
                    occurrence_count=2,
                    explanation="Low RPM warning",
                    recommended_next_investigation="Inspect drive belt",
                    status="resolved",
                    resolved_at=now - timedelta(minutes=14),
                )
            )

    decision, _ = await dec.evaluate_machine_decision("M-101")
    matched = {r.rule_id for r in decision.rule_evaluations if r.matched}
    assert "RULE_B_HIGH_VIBRATION" in matched
    assert "RULE_D_REPEATED_ANOMALIES" in matched
    assert decision.decision_category == "corrective_maintenance"
    assert decision.decision_priority == "critical"
    assert "bearings" in decision.recommended_action.lower()


async def test_rule_c_high_predictive_risk_and_production_impact_scoring(decision_env) -> None:
    dec, pred, _, _, session_factory = decision_env
    now = datetime.now(timezone.utc)

    # Seed M-104 (production impact = 1.0) vs M-103 (production impact = 0.8) with identical high predictive risk
    async with session_factory() as session:
        async with session.begin():
            for mid, readings in (
                ("M-104", {"motor_temperature": 76.0, "conveyor_speed": 12.0, "vibration": 2.0}),
                ("M-103", {"temperature": 73.0, "motor_load": 86.0, "vibration": 1.5}),
            ):
                m = await session.get(FactoryMachine, mid)
                m.operating_status = "warning"
                m.health_status = "warning"
                m.health_score = 65.0
                m.latest_readings = readings
                session.add(
                    MonitoringFinding(
                        id=uuid4(),
                        machine_id=mid,
                        machine_name=m.name,
                        sensor_name=list(readings.keys())[1],
                        observed_value=list(readings.values())[1],
                        expected_operating_range={"min": 18.0, "max": 26.0},
                        anomaly_type="abnormal_conveyor_speed" if mid == "M-104" else "excessive_motor_load",
                        severity="high",
                        confidence_score=0.82,
                        detection_timestamp=now,
                        last_observed_at=now,
                        occurrence_count=1,
                        explanation="High severity anomaly",
                        recommended_next_investigation="Inspect drive",
                        status="active",
                    )
                )
                session.add(
                    PredictiveAssessment(
                        id=uuid4(),
                        machine_id=mid,
                        machine_name=m.name,
                        failure_risk_score=72.0,
                        risk_level="high",
                        potential_failure_category="conveyor_drive_instability" if mid == "M-104" else "motor_drive_overload",
                        scoring_methodology="deterministic_weighted_risk_model",
                        data_sufficiency="sufficient",
                        analysis_window_minutes=60,
                        supporting_sensor_evidence={},
                        contributing_anomalies=[{"anomaly_type": "abnormal_conveyor_speed" if mid == "M-104" else "excessive_motor_load"}],
                        score_breakdown={},
                        explanation="High predictive risk",
                        recommended_action="Perform preventive drive maintenance.",
                        input_fingerprint=f"fp-{mid}",
                        prediction_timestamp=now,
                    )
                )

    d104, _ = await dec.evaluate_machine_decision("M-104")
    d103, _ = await dec.evaluate_machine_decision("M-103")

    assert d104.decision_category == "preventive_maintenance"
    assert d104.priority_breakdown["production_impact"] > d103.priority_breakdown["production_impact"]
    assert d104.priority_score > d103.priority_score
    assert "RULE_C_HIGH_PREDICTIVE_RISK" in {r.rule_id for r in d104.rule_evaluations if r.matched}


async def test_rule_e_offline_and_rule_f_conflicting_findings(decision_env) -> None:
    dec, _, _, _, session_factory = decision_env
    now = datetime.now(timezone.utc)

    # Case 1: M-105 offline -> Rule E
    async with session_factory() as session:
        async with session.begin():
            m105 = await session.get(FactoryMachine, "M-105")
            m105.operating_status = "offline"
            m105.health_status = "offline"
            m105.health_score = 0.0

    d105, _ = await dec.evaluate_machine_decision("M-105")
    assert "RULE_E_OFFLINE_MACHINE" in {r.rule_id for r in d105.rule_evaluations if r.matched}
    assert d105.decision_category == "operational_investigation"
    assert d105.requires_human_approval is True

    # Case 2: M-103 conflicting findings (Monitoring critical vs Predictive low risk) -> Rule F
    async with session_factory() as session:
        async with session.begin():
            m103 = await session.get(FactoryMachine, "M-103")
            m103.operating_status = "critical"
            m103.health_status = "critical"
            m103.health_score = 45.0
            session.add(
                MonitoringFinding(
                    id=uuid4(),
                    machine_id="M-103",
                    machine_name="Robotic Arm",
                    sensor_name="motor_load",
                    observed_value=96.0,
                    expected_operating_range={"min": 30.0, "max": 75.0, "unit": "%"},
                    anomaly_type="excessive_motor_load",
                    severity="critical",
                    confidence_score=0.92,
                    detection_timestamp=now,
                    last_observed_at=now,
                    occurrence_count=1,
                    explanation="Critical motor overload",
                    recommended_next_investigation="Inspect servo",
                    status="active",
                )
            )
            session.add(
                PredictiveAssessment(
                    id=uuid4(),
                    machine_id="M-103",
                    machine_name="Robotic Arm",
                    failure_risk_score=12.0,
                    risk_level="low",
                    potential_failure_category="nominal_operation",
                    scoring_methodology="deterministic_weighted_risk_model",
                    data_sufficiency="sufficient",
                    analysis_window_minutes=60,
                    supporting_sensor_evidence={},
                    contributing_anomalies=[],
                    score_breakdown={},
                    explanation="Low risk",
                    recommended_action="Continue normal operation",
                    input_fingerprint="fp-conflict",
                    prediction_timestamp=now,
                )
            )

    d103, _ = await dec.evaluate_machine_decision("M-103")
    assert d103.has_conflict is True
    assert d103.conflict_details is not None
    assert d103.decision_category == "conflict_human_review"
    assert d103.requires_human_approval is True
    assert d103.decision_status == "pending_approval"
    assert "RULE_F_CONFLICTING_FINDINGS" in {r.rule_id for r in d103.rule_evaluations if r.matched}


async def test_message_consumption_duplicate_prevention_and_publishing(decision_env) -> None:
    dec, pred, mon, _, session_factory = decision_env
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        m102 = await session.get(FactoryMachine, "M-102")
        assert m102 is not None
        m102_cfg = m102.sensor_config

    await mon.evaluate_reading_batch(
        [
            {
                "machine_id": "M-102",
                "machine_name": "Hydraulic Press",
                "timestamp": now,
                "operating_status": "critical",
                "readings": {"temperature": 95.0, "hydraulic_pressure": 185.0, "vibration": 1.5},
                "sensor_config": m102_cfg,
            }
        ]
    )

    async with session_factory() as session:
        mon_msg = (
            await session.execute(
                select(AgentMessage).where(AgentMessage.sender_agent == "monitoring_agent")
            )
        ).scalar_one()

    # Predictive processes Monitoring message and publishes to Decision Agent
    await pred.process_incoming_message(pred._serialize_message(mon_msg))

    async with session_factory() as session:
        pred_msg = (
            await session.execute(
                select(AgentMessage).where(
                    AgentMessage.sender_agent == "predictive_intelligence_agent",
                    AgentMessage.receiver_agent == "decision_making_agent",
                )
            )
        ).scalar_one()
        assert pred_msg.status == "published"

    d1 = await dec.process_incoming_message(dec._serialize_message(pred_msg))
    assert d1 is not None

    # Duplicate evaluation with unchanged inputs -> no duplicate decision
    d2, created2 = await dec.evaluate_machine_decision("M-102")
    assert created2 is False
    assert d2.id == d1.id

    async with session_factory() as session:
        acked_pred_msg = await session.get(AgentMessage, pred_msg.message_id)
        assert acked_pred_msg is not None
        assert acked_pred_msg.status == "acknowledged"

        exec_msgs = (
            await session.execute(
                select(AgentMessage).where(
                    AgentMessage.sender_agent == "decision_making_agent",
                    AgentMessage.receiver_agent == "execution_orchestration_agent",
                )
            )
        ).scalars().all()
        assert len(exec_msgs) == 1
        assert exec_msgs[0].status == "published"
        assert exec_msgs[0].payload["decision_status"] != "executed"

        decisions = (await session.execute(select(OperationalDecision))).scalars().all()
        assert len(decisions) == 1


async def test_decision_agent_start_stop_and_duplicate_guard(decision_env) -> None:
    dec, _, _, _, _ = decision_env
    st = await dec.start()
    assert st["is_running"] is True

    with pytest.raises(ConflictError) as exc_info:
        await dec.start()
    assert exc_info.value.code == "DECISION_AGENT_ALREADY_RUNNING"

    stopped = await dec.stop()
    assert stopped["is_running"] is False
