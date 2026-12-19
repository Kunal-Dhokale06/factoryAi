"""Deterministic unit & persistence tests for Phase 4 Predictive Intelligence Agent."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agents.monitoring_agent import MonitoringAgent
from app.agents.predictive_agent import PredictiveIntelligenceAgent
from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import ConflictError
from app.db.session import Base
from app.models.factory import FactoryMachine, SensorReading
from app.models.monitoring import AgentMessage, MonitoringFinding
from app.models.predictive import FailurePattern, MaintenanceRecommendation, PredictiveAssessment
from app.services.simulator.engine import FactorySimulatorEngine


@pytest.fixture
async def predictive_env(tmp_path: Path):
    db_file = tmp_path / "predictive_unit.db"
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
    try:
        yield pred, mon, sim, session_factory
    finally:
        if pred.is_running:
            await pred.stop()
        if mon.is_running:
            await mon.stop()
        if sim.is_loop_active:
            await sim.stop()
        await engine.dispose()


async def test_insufficient_historical_data_handled_gracefully(predictive_env) -> None:
    pred, _, _, _ = predictive_env
    # M-101 has 0 SensorReading rows initially
    assessment, created = await pred.analyze_machine("M-101")
    assert created is True
    assert assessment.machine_id == "M-101"
    assert assessment.data_sufficiency == "insufficient"
    assert assessment.risk_level == "low"
    assert 0.0 <= assessment.failure_risk_score < 25.0
    assert assessment.scoring_methodology == "deterministic_weighted_risk_model"
    assert len(assessment.recommendations) == 1
    assert assessment.recommendations[0].status == "pending_decision"


async def test_trend_rate_of_change_and_hydraulic_thermal_patterns(predictive_env) -> None:
    pred, _, _, session_factory = predictive_env
    now = datetime.now(timezone.utc)

    # Seed deterministic degrading hydraulic pressure + rising temperature on M-102 over 10 minutes
    async with session_factory() as session:
        async with session.begin():
            m102 = await session.get(FactoryMachine, "M-102")
            assert m102 is not None
            for i in range(6):
                ts = now - timedelta(minutes=(10 - i * 2))
                temp = 58.0 + i * 5.0  # +2.5 C/min -> ends at 83.0 C
                pres = 185.0 - i * 13.0  # -6.5 bar/min -> ends at 120.0 bar
                readings = {"temperature": temp, "hydraulic_pressure": pres, "vibration": 1.6}
                session.add(
                    SensorReading(
                        id=uuid4(),
                        machine_id="M-102",
                        timestamp=ts,
                        operating_status="warning",
                        production_count=i * 3,
                        health_score=65.0 - i * 5.0,
                        readings=readings,
                    )
                )
            m102.operating_status = "critical"
            m102.latest_readings = {"temperature": 83.0, "hydraulic_pressure": 120.0, "vibration": 1.6}

            # Add repeated MonitoringFindings
            f1 = MonitoringFinding(
                id=uuid4(),
                machine_id="M-102",
                machine_name="Hydraulic Press",
                sensor_name="hydraulic_pressure",
                observed_value=120.0,
                expected_operating_range={"min": 160.0, "max": 210.0, "unit": "bar"},
                anomaly_type="low_hydraulic_pressure",
                severity="high",
                confidence_score=0.82,
                detection_timestamp=now - timedelta(minutes=8),
                last_observed_at=now - timedelta(minutes=1),
                occurrence_count=4,
                explanation="Low hydraulic pressure",
                recommended_next_investigation="Check seals",
                status="active",
            )
            f2 = MonitoringFinding(
                id=uuid4(),
                machine_id="M-102",
                machine_name="Hydraulic Press",
                sensor_name="temperature",
                observed_value=83.0,
                expected_operating_range={"min": 40.0, "max": 68.0, "unit": "C"},
                anomaly_type="high_temperature",
                severity="high",
                confidence_score=0.80,
                detection_timestamp=now - timedelta(minutes=5),
                last_observed_at=now,
                occurrence_count=3,
                explanation="High temperature",
                recommended_next_investigation="Check cooling",
                status="active",
            )
            session.add_all([f1, f2])

    assessment, created = await pred.analyze_machine("M-102")
    assert created is True
    assert assessment.data_sufficiency == "sufficient"
    assert assessment.risk_level in ("high", "critical")
    assert assessment.failure_risk_score >= 55.0
    assert assessment.potential_failure_category == "hydraulic_system_failure"

    ind = assessment.supporting_sensor_evidence["sensor_indicators"]
    assert ind["temperature"]["recent_trend"] == "increasing"
    assert ind["temperature"]["rate_of_change_per_min"] > 2.0
    assert ind["hydraulic_pressure"]["recent_trend"] == "decreasing"
    assert ind["hydraulic_pressure"]["rate_of_change_per_min"] < -5.0

    pattern_types = {p.pattern_type for p in assessment.patterns}
    assert "gradual_temperature_increase" in pattern_types
    assert "repeated_hydraulic_pressure_drops" in pattern_types
    assert "hydraulic_thermal_degradation" in pattern_types
    assert len(assessment.recommendations) == 1
    assert assessment.recommendations[0].priority in ("high", "urgent")
    assert "Hydraulic" in assessment.explanation


async def test_vibration_motor_overload_conveyor_and_shutdown_patterns(predictive_env) -> None:
    pred, _, _, session_factory = predictive_env
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        async with session.begin():
            # M-101 rising vibration
            m101 = await session.get(FactoryMachine, "M-101")
            for i in range(5):
                session.add(
                    SensorReading(
                        id=uuid4(),
                        machine_id="M-101",
                        timestamp=now - timedelta(minutes=(8 - i * 2)),
                        operating_status="running",
                        production_count=i,
                        health_score=90.0,
                        readings={"temperature": 60.0, "vibration": 1.8 + i * 0.9, "rpm": 3500.0},
                    )
                )
            m101.latest_readings = {"temperature": 60.0, "vibration": 5.4, "rpm": 3500.0}

            # M-103 motor overload
            m103 = await session.get(FactoryMachine, "M-103")
            for i in range(5):
                session.add(
                    SensorReading(
                        id=uuid4(),
                        machine_id="M-103",
                        timestamp=now - timedelta(minutes=(8 - i * 2)),
                        operating_status="warning",
                        production_count=i,
                        health_score=75.0,
                        readings={"temperature": 50.0, "motor_load": 86.0 + i, "vibration": 1.0},
                    )
                )
            m103.latest_readings = {"temperature": 50.0, "motor_load": 90.0, "vibration": 1.0}

            # M-104 unstable conveyor speed (oscillating)
            m104 = await session.get(FactoryMachine, "M-104")
            speeds = [14.0, 29.0, 13.0, 30.0, 15.0]
            for i, spd in enumerate(speeds):
                session.add(
                    SensorReading(
                        id=uuid4(),
                        machine_id="M-104",
                        timestamp=now - timedelta(minutes=(8 - i * 2)),
                        operating_status="warning",
                        production_count=i,
                        health_score=78.0,
                        readings={"motor_temperature": 52.0, "conveyor_speed": spd, "vibration": 1.4},
                    )
                )
            m104.latest_readings = {"motor_temperature": 52.0, "conveyor_speed": 15.0, "vibration": 1.4}

            # M-105 recurring shutdowns
            m105 = await session.get(FactoryMachine, "M-105")
            for i in range(4):
                session.add(
                    SensorReading(
                        id=uuid4(),
                        machine_id="M-105",
                        timestamp=now - timedelta(minutes=(6 - i * 2)),
                        operating_status="breakdown" if i % 2 == 0 else "offline",
                        production_count=0,
                        health_score=10.0,
                        readings={"temperature": 48.0, "vibration": 0.5, "motor_load": 0.0},
                    )
                )
            m105.operating_status = "breakdown"
            m105.latest_readings = {"temperature": 48.0, "vibration": 0.5, "motor_load": 0.0}

    a1, _ = await pred.analyze_machine("M-101")
    a3, _ = await pred.analyze_machine("M-103")
    a4, _ = await pred.analyze_machine("M-104")
    a5, _ = await pred.analyze_machine("M-105")

    assert "increasing_vibration_trend" in {p.pattern_type for p in a1.patterns}
    assert "repeated_motor_overload" in {p.pattern_type for p in a3.patterns}
    assert "unstable_conveyor_speed" in {p.pattern_type for p in a4.patterns}
    assert "recurring_machine_shutdowns" in {p.pattern_type for p in a5.patterns}
    assert a5.potential_failure_category == "critical_system_breakdown"


async def test_duplicate_assessment_prevention_and_message_handoff(predictive_env) -> None:
    pred, mon, _, session_factory = predictive_env
    now = datetime.now(timezone.utc)

    async with session_factory() as session:
        m102 = await session.get(FactoryMachine, "M-102")
        assert m102 is not None
        m102_cfg = m102.sensor_config

    # Trigger Monitoring Agent on a controlled critical temperature snapshot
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
        in_msg = (
            await session.execute(
                select(AgentMessage).where(
                    AgentMessage.receiver_agent == "predictive_intelligence_agent"
                )
            )
        ).scalar_one()
        assert in_msg.status == "published"

    assessment1 = await pred.process_incoming_message(pred._serialize_message(in_msg))
    assert assessment1 is not None

    # Re-analyze with identical unchanged inputs -> duplicate prevented
    assessment2, created2 = await pred.analyze_machine("M-102")
    assert created2 is False
    assert assessment2.id == assessment1.id

    async with session_factory() as session:
        updated_in = await session.get(AgentMessage, in_msg.message_id)
        assert updated_in is not None
        assert updated_in.status == "acknowledged"

        out_msgs = (
            await session.execute(
                select(AgentMessage).where(
                    AgentMessage.sender_agent == "predictive_intelligence_agent",
                    AgentMessage.receiver_agent == "decision_making_agent",
                )
            )
        ).scalars().all()
        assert len(out_msgs) == 1
        assert out_msgs[0].status == "published"
        assert out_msgs[0].payload["assessment_id"] == str(assessment1.id)

        all_assessments = (await session.execute(select(PredictiveAssessment))).scalars().all()
        all_recs = (await session.execute(select(MaintenanceRecommendation))).scalars().all()
        assert len(all_assessments) == 1
        assert len(all_recs) == 1


async def test_predictive_start_stop_and_duplicate_guard(predictive_env) -> None:
    pred, _, _, _ = predictive_env
    started = await pred.start()
    assert started["is_running"] is True

    with pytest.raises(ConflictError) as exc_info:
        await pred.start()
    assert exc_info.value.code == "PREDICTIVE_AGENT_ALREADY_RUNNING"

    stopped = await pred.stop()
    assert stopped["is_running"] is False
