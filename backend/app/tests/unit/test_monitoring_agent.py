"""Controlled unit & persistence tests for the Phase 3 Monitoring Agent."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agents.monitoring_agent import MonitoringAgent
from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import ConflictError
from app.db.session import Base
from app.models.monitoring import AgentMessage, MonitoringFinding
from app.services.simulator.engine import FactorySimulatorEngine
from app.services.simulator.machine_configs import get_machine_registry


@pytest.fixture
async def monitoring_env(tmp_path: Path):
    db_file = tmp_path / "monitoring_unit.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    ws_mgr = FactoryWebSocketManager()
    sim = FactorySimulatorEngine(session_factory=session_factory, ws_manager=ws_mgr)
    await sim.initialize_factory()

    agent = MonitoringAgent(session_factory=session_factory, ws_manager=ws_mgr, simulator=sim)
    await agent.initialize()
    try:
        yield agent, sim, session_factory
    finally:
        if agent.is_running:
            await agent.stop()
        if sim.is_loop_active:
            await sim.stop()
        await engine.dispose()


def _snapshot(machine_id: str, readings: dict, operating_status: str = "running") -> dict:
    spec = get_machine_registry()[machine_id]
    return {
        "machine_id": machine_id,
        "machine_name": spec.name,
        "timestamp": datetime.now(timezone.utc),
        "operating_status": operating_status,
        "readings": readings,
        "sensor_config": spec.sensor_config_payload(),
    }


async def test_normal_readings_produce_zero_anomalies(monitoring_env) -> None:
    agent, _, session_factory = monitoring_env

    batch = [
        _snapshot("M-101", {"temperature": 60.0, "vibration": 2.0, "rpm": 3600.0}),
        _snapshot("M-102", {"temperature": 54.0, "hydraulic_pressure": 185.0, "vibration": 1.8}),
        _snapshot("M-103", {"temperature": 48.0, "motor_load": 52.0, "vibration": 1.1}),
        _snapshot("M-104", {"motor_temperature": 50.0, "conveyor_speed": 22.0, "vibration": 1.4}),
        _snapshot("M-105", {"temperature": 50.0, "vibration": 1.2, "motor_load": 45.0}),
    ]
    result = await agent.evaluate_reading_batch(batch)
    assert result["processed"] == 5
    assert result["new_findings"] == 0
    assert result["messages_published"] == 0

    async with session_factory() as session:
        findings = (await session.execute(select(MonitoringFinding))).scalars().all()
        messages = (await session.execute(select(AgentMessage))).scalars().all()
        assert len(findings) == 0
        assert len(messages) == 0


async def test_temperature_vibration_pressure_load_and_shutdown_anomalies(monitoring_env) -> None:
    agent, _, session_factory = monitoring_env

    batch = [
        # M-101 excessive vibration (high)
        _snapshot("M-101", {"temperature": 60.0, "vibration": 6.0, "rpm": 3500.0}),
        # M-102 critical temperature + low hydraulic pressure (critical)
        _snapshot("M-102", {"temperature": 95.0, "hydraulic_pressure": 100.0, "vibration": 1.5}),
        # M-103 excessive motor load (high)
        _snapshot("M-103", {"temperature": 50.0, "motor_load": 88.0, "vibration": 1.0}),
        # M-104 abnormal conveyor speed (warning)
        _snapshot("M-104", {"motor_temperature": 50.0, "conveyor_speed": 15.5, "vibration": 1.2}),
        # M-105 critical machine failure (breakdown)
        _snapshot(
            "M-105",
            {"temperature": 55.0, "vibration": 1.5, "motor_load": 0.0},
            operating_status="breakdown",
        ),
    ]
    result = await agent.evaluate_reading_batch(batch)
    assert result["new_findings"] == 6
    assert result["messages_published"] == 6

    async with session_factory() as session:
        findings = (await session.execute(select(MonitoringFinding))).scalars().all()
        by_type = {(f.machine_id, f.anomaly_type): f for f in findings}

        assert by_type[("M-101", "excessive_vibration")].severity == "high"
        assert by_type[("M-102", "high_temperature")].severity == "critical"
        assert by_type[("M-102", "low_hydraulic_pressure")].severity == "critical"
        assert by_type[("M-103", "excessive_motor_load")].severity == "high"
        assert by_type[("M-104", "abnormal_conveyor_speed")].severity == "warning"
        assert by_type[("M-105", "unexpected_shutdown")].severity == "critical"

        # Verify confidence distinction and ordering across severity levels
        assert by_type[("M-104", "abnormal_conveyor_speed")].confidence_method == "deterministic_rule_based"
        assert (
            by_type[("M-104", "abnormal_conveyor_speed")].confidence_score
            < by_type[("M-101", "excessive_vibration")].confidence_score
            < by_type[("M-102", "high_temperature")].confidence_score
        )

        # Verify standardized agent messages addressed to Predictive Intelligence Agent
        messages = (await session.execute(select(AgentMessage))).scalars().all()
        assert len(messages) == 6
        for msg in messages:
            assert msg.sender_agent == "monitoring_agent"
            assert msg.receiver_agent == "predictive_intelligence_agent"
            assert msg.status == "published"
            assert "anomaly_id" in msg.payload
            assert msg.payload["confidence_method"] == "deterministic_rule_based"


async def test_duplicate_prevention_escalation_and_resolution(monitoring_env) -> None:
    agent, _, session_factory = monitoring_env

    # 1. Initial warning temperature on M-102 (normal_max=68, warning_high=76, critical_high=88)
    r1 = await agent.evaluate_reading_batch(
        [_snapshot("M-102", {"temperature": 71.0, "hydraulic_pressure": 185.0, "vibration": 1.5})]
    )
    assert r1["new_findings"] == 1
    assert r1["messages_published"] == 1

    # 2. Repeated warning reading -> deduplicated, no new finding or duplicate message
    r2 = await agent.evaluate_reading_batch(
        [_snapshot("M-102", {"temperature": 72.5, "hydraulic_pressure": 185.0, "vibration": 1.5})]
    )
    assert r2["new_findings"] == 0
    assert r2["messages_published"] == 0

    async with session_factory() as session:
        rows = (await session.execute(select(MonitoringFinding))).scalars().all()
        assert len(rows) == 1
        assert rows[0].occurrence_count == 2
        assert rows[0].observed_value == 72.5
        assert rows[0].severity == "warning"

    # 3. Escalation to critical -> updates existing finding & publishes escalation message
    r3 = await agent.evaluate_reading_batch(
        [_snapshot("M-102", {"temperature": 93.0, "hydraulic_pressure": 185.0, "vibration": 1.5})]
    )
    assert r3["new_findings"] == 0
    assert r3["messages_published"] == 1

    async with session_factory() as session:
        rows = (await session.execute(select(MonitoringFinding))).scalars().all()
        assert len(rows) == 1
        assert rows[0].severity == "critical"
        assert rows[0].occurrence_count == 3

        msgs = (await session.execute(select(AgentMessage))).scalars().all()
        assert len(msgs) == 2
        assert msgs[1].message_type == "anomaly_escalated"
        assert msgs[1].priority == "critical"

    # 4. Return to normal -> marks active finding resolved
    r4 = await agent.evaluate_reading_batch(
        [_snapshot("M-102", {"temperature": 55.0, "hydraulic_pressure": 185.0, "vibration": 1.5})]
    )
    assert r4["resolved_findings"] == 1

    async with session_factory() as session:
        rows = (await session.execute(select(MonitoringFinding))).scalars().all()
        assert len(rows) == 1
        assert rows[0].status == "resolved"
        assert rows[0].resolved_at is not None


async def test_monitoring_agent_start_stop_and_duplicate_guard(monitoring_env) -> None:
    agent, _, _ = monitoring_env

    started = await agent.start()
    assert started["is_running"] is True
    assert agent.is_running is True

    with pytest.raises(ConflictError) as exc_info:
        await agent.start()
    assert exc_info.value.code == "MONITORING_AGENT_ALREADY_RUNNING"

    stopped = await agent.stop()
    assert stopped["is_running"] is False
    assert agent.is_running is False
