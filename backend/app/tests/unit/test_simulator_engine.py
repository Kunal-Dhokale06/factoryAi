"""Async engine tests for sensor generation, start/stop lifecycle, and manual faults."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import ConflictError
from app.db.session import Base
from app.models.factory import FactoryEvent, FactoryMachine, SensorReading
from app.services.simulator.engine import FactorySimulatorEngine


@pytest.fixture
async def engine_fixture(tmp_path: Path):
    db_file = tmp_path / "sim_engine_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    ws_mgr = FactoryWebSocketManager()
    sim = FactorySimulatorEngine(session_factory=session_factory, ws_manager=ws_mgr)
    await sim.initialize_factory()
    try:
        yield sim, session_factory
    finally:
        if sim.is_loop_active:
            await sim.stop()
        await engine.dispose()


async def test_sensor_readings_change_continuously(engine_fixture) -> None:
    sim, session_factory = engine_fixture

    tick1 = await sim.run_single_tick()
    tick2 = await sim.run_single_tick()
    tick3 = await sim.run_single_tick()

    assert len(tick1) == 5
    assert len(tick2) == 5

    # Ensure consecutive readings for M-101 are not identical
    m1_t1 = next(r for r in tick1 if r["machine_id"] == "M-101")["readings"]
    m1_t2 = next(r for r in tick2 if r["machine_id"] == "M-101")["readings"]
    m1_t3 = next(r for r in tick3 if r["machine_id"] == "M-101")["readings"]
    assert m1_t1 != m1_t2
    assert m1_t2 != m1_t3

    async with session_factory() as session:
        stored = (
            await session.execute(
                select(SensorReading).where(SensorReading.machine_id == "M-101")
            )
        ).scalars().all()
        assert len(stored) == 3


async def test_simulation_start_stop_and_duplicate_guard(engine_fixture) -> None:
    sim, _ = engine_fixture

    started = await sim.start(tick_interval_seconds=0.15)
    assert started["is_running"] is True
    assert sim.is_loop_active is True

    with pytest.raises(ConflictError):
        await sim.start()

    await asyncio.sleep(0.35)
    stopped = await sim.stop()
    assert stopped["is_running"] is False
    assert stopped["tick_count"] >= 1
    assert sim.is_loop_active is False


async def test_manual_trigger_event_and_reset(engine_fixture) -> None:
    sim, session_factory = engine_fixture

    event, machine = await sim.trigger_event(
        machine_id="M-102",
        event_type="temperature_anomaly",
        severity="critical",
    )
    assert event.machine_id == "M-102"
    assert event.event_type == "temperature_anomaly"
    assert event.severity == "critical"
    assert machine.health_status == "critical"
    assert machine.health_score < 50.0

    async with session_factory() as session:
        db_event = await session.get(FactoryEvent, event.id)
        assert db_event is not None
        assert db_event.is_active is True

    reset_status = await sim.reset()
    assert reset_status["active_faults"] == {}
    assert reset_status["active_event_count"] == 0

    async with session_factory() as session:
        m102 = await session.get(FactoryMachine, "M-102")
        assert m102 is not None
        assert m102.health_status == "healthy"
        assert m102.operating_status == "running"
