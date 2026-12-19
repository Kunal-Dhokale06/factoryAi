"""Async Smart Factory Simulation Engine with PostgreSQL persistence & WS broadcast."""

from __future__ import annotations

import asyncio
import logging
import math
import random
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError
from app.models.factory import FactoryEvent, FactoryMachine, SensorReading, SimulationState
from app.services.simulator.anomalies import (
    SENSOR_DEFAULT_EVENT_TYPE,
    build_event_description,
    classify_sensor_severity,
    compute_fault_target_value,
    resolve_scenario_sensor,
)
from app.services.simulator.health import calculate_machine_health
from app.services.simulator.machine_configs import (
    DEFAULT_FACTORY_MACHINES,
    MachineSpec,
    SensorSpec,
    get_machine_registry,
)
from app.api.ws.manager import FactoryWebSocketManager

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class FactorySimulatorEngine:
    """Continuous multi-machine telemetry and fault simulator."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        ws_manager: FactoryWebSocketManager,
        machines: Optional[List[MachineSpec]] = None,
        rng: Optional[random.Random] = None,
    ) -> None:
        self._session_factory = session_factory
        self._ws_manager = ws_manager
        self._registry: Dict[str, MachineSpec] = get_machine_registry(machines)
        self._rng = rng or random.Random()
        self._lock = asyncio.Lock()
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        # Internal smooth random-walk offsets per (machine_id, sensor_name)
        self._drift_state: Dict[tuple[str, str], float] = {}
        # Cooldown map to prevent spamming identical automatic threshold events every tick
        self._auto_event_cooldown: Dict[tuple[str, str], int] = {}
        # Event-driven subscribers notified whenever new sensor readings are produced
        self._reading_subscribers: List[Callable[[List[Dict[str, Any]]], Awaitable[None]]] = []

    def subscribe_readings(
        self, callback: Callable[[List[Dict[str, Any]]], Awaitable[None]]
    ) -> None:
        """Register an async listener notified when new sensor readings are produced."""
        if callback not in self._reading_subscribers:
            self._reading_subscribers.append(callback)

    def unsubscribe_readings(
        self, callback: Callable[[List[Dict[str, Any]]], Awaitable[None]]
    ) -> None:
        """Unregister a previously registered sensor reading listener."""
        if callback in self._reading_subscribers:
            self._reading_subscribers.remove(callback)

    async def _notify_reading_subscribers(self, readings_batch: List[Dict[str, Any]]) -> None:
        """Dispatch newly generated readings to registered downstream listeners (e.g. Monitoring Agent)."""
        for callback in list(self._reading_subscribers):
            try:
                await callback(readings_batch)
            except Exception as exc:
                logger.exception("Error notifying reading subscriber %s: %s", callback, exc)

    @property
    def registry(self) -> Dict[str, MachineSpec]:
        return self._registry

    @property
    def is_loop_active(self) -> bool:
        return self._task is not None and not self._task.done()

    def _generate_sensor_value(
        self,
        machine: MachineSpec,
        sensor: SensorSpec,
        tick_count: int,
        operating_status: str,
        active_faults: List[Dict[str, Any]],
        previous_value: Optional[float],
    ) -> float:
        """Compute smoothly varying realistic sensor value respecting active faults."""
        if operating_status == "offline":
            return 0.0

        # Check if any active fault directly targets this sensor or causes breakdown
        for fault in active_faults:
            if fault.get("event_type") == "machine_breakdown":
                if sensor.name in ("rpm", "conveyor_speed", "motor_load"):
                    return 0.0
                if fault.get("sensor_name") == sensor.name:
                    base_target = float(fault["target_value"])
                    jitter = self._rng.gauss(0.0, max(sensor.noise_std * 0.5, 0.05))
                    val = round(max(sensor.hard_min, min(sensor.hard_max, base_target + jitter)), 2)
                    if previous_value is not None and val == previous_value:
                        val = round(val + 0.03, 2)
                    return val
            elif fault.get("sensor_name") == sensor.name:
                base_target = float(fault["target_value"])
                jitter = self._rng.gauss(0.0, max(sensor.noise_std * 0.6, 0.05))
                val = round(max(sensor.hard_min, min(sensor.hard_max, base_target + jitter)), 2)
                if previous_value is not None and val == previous_value:
                    val = round(val + 0.05, 2)
                return val

        # Normal continuous operation: smooth sinusoid + bounded random walk + Gaussian noise
        key = (machine.machine_id, sensor.name)
        prev_drift = self._drift_state.get(key, 0.0)
        span = max(sensor.normal_max - sensor.normal_min, 1.0)
        max_drift = span * 0.18
        new_drift = max(-max_drift, min(max_drift, prev_drift * 0.9 + self._rng.gauss(0.0, sensor.noise_std * 0.4)))
        self._drift_state[key] = new_drift

        phase = (tick_count * 0.25) + (hash(machine.machine_id + sensor.name) % 10) * 0.6
        cyclic = math.sin(phase) * sensor.cycle_amplitude
        noise = self._rng.gauss(0.0, sensor.noise_std)
        raw = sensor.nominal_midpoint + cyclic + new_drift + noise

        # Keep normal operation mostly inside normal_min..normal_max unless drifting naturally
        soft_min = sensor.normal_min + span * 0.02
        soft_max = sensor.normal_max - span * 0.02
        bounded = max(soft_min, min(soft_max, raw))
        val = round(max(sensor.hard_min, min(sensor.hard_max, bounded)), 2)

        # Guarantee non-identical consecutive readings
        if previous_value is not None and val == previous_value:
            delta = round(max(0.02, sensor.noise_std * 0.25), 2)
            val = round(min(soft_max, val + delta) if val + delta <= soft_max else max(soft_min, val - delta), 2)
        return val

    def _build_initial_readings(self, machine: MachineSpec) -> Dict[str, float]:
        readings: Dict[str, float] = {}
        for name, sensor in machine.sensors.items():
            readings[name] = round(
                sensor.nominal_midpoint + self._rng.uniform(-sensor.cycle_amplitude * 0.3, sensor.cycle_amplitude * 0.3),
                2,
            )
        return readings

    async def initialize_factory(self) -> None:
        """Seed factory machines and singleton simulation state idempotently."""
        async with self._session_factory() as session:
            async with session.begin():
                now = _utcnow()
                for spec in self._registry.values():
                    existing = await session.get(FactoryMachine, spec.machine_id)
                    if existing is None:
                        initial_readings = self._build_initial_readings(spec)
                        health = calculate_machine_health(
                            readings=initial_readings,
                            sensor_config=spec.sensor_config_payload(),
                            active_event_severities=[],
                            operating_status="running",
                        )
                        machine = FactoryMachine(
                            id=spec.machine_id,
                            name=spec.name,
                            machine_type=spec.machine_type,
                            line_id=spec.line_id,
                            usd_prim_path=spec.usd_prim_path,
                            operating_status="running",
                            health_status=health.health_status,
                            health_score=health.health_score,
                            production_count=0,
                            sensor_config=spec.sensor_config_payload(),
                            latest_readings=initial_readings,
                            created_at=now,
                            updated_at=now,
                        )
                        session.add(machine)

                sim_state = await session.get(SimulationState, 1)
                default_interval = round(1.0 / get_settings().simulator_tick_hz, 3)
                if sim_state is None:
                    sim_state = SimulationState(
                        id=1,
                        is_running=False,
                        tick_interval_seconds=default_interval,
                        tick_count=0,
                        active_faults={},
                        updated_at=now,
                    )
                    session.add(sim_state)
                elif sim_state.is_running:
                    # On process restart, reset stale running flag cleanly until explicitly started
                    sim_state.is_running = False
                    sim_state.stopped_at = now
                    sim_state.updated_at = now

        logger.info("Factory simulator initialized with %d machines.", len(self._registry))

    async def get_status(self) -> Dict[str, Any]:
        """Return persistent SimulationState combined with live counters."""
        async with self._session_factory() as session:
            sim_state = await session.get(SimulationState, 1)
            machine_count = (await session.execute(select(func.count(FactoryMachine.id)))).scalar_one()
            active_event_count = (
                await session.execute(
                    select(func.count(FactoryEvent.id)).where(FactoryEvent.is_active.is_(True))
                )
            ).scalar_one()

            if sim_state is None:
                return {
                    "is_running": False,
                    "tick_interval_seconds": 1.0,
                    "tick_count": 0,
                    "started_at": None,
                    "stopped_at": None,
                    "last_tick_at": None,
                    "active_faults": {},
                    "machine_count": machine_count,
                    "active_event_count": active_event_count,
                }

            return {
                "is_running": sim_state.is_running and self.is_loop_active,
                "tick_interval_seconds": sim_state.tick_interval_seconds,
                "tick_count": sim_state.tick_count,
                "started_at": sim_state.started_at,
                "stopped_at": sim_state.stopped_at,
                "last_tick_at": sim_state.last_tick_at,
                "active_faults": sim_state.active_faults or {},
                "machine_count": machine_count,
                "active_event_count": active_event_count,
            }

    async def start(self, tick_interval_seconds: Optional[float] = None) -> Dict[str, Any]:
        """Start the background simulation loop safely without duplicate tasks."""
        tick_subscriber_batch: List[Dict[str, Any]] = []
        async with self._lock:
            if self.is_loop_active:
                raise ConflictError(
                    "SIMULATION_ALREADY_RUNNING",
                    "Factory simulation is already running.",
                )

            now = _utcnow()
            async with self._session_factory() as session:
                async with session.begin():
                    sim_state = await session.get(SimulationState, 1)
                    if sim_state is None:
                        sim_state = SimulationState(
                            id=1,
                            is_running=True,
                            tick_interval_seconds=tick_interval_seconds or 1.0,
                            tick_count=0,
                            started_at=now,
                            active_faults={},
                            updated_at=now,
                        )
                        session.add(sim_state)
                    else:
                        if tick_interval_seconds is not None:
                            sim_state.tick_interval_seconds = tick_interval_seconds
                        sim_state.is_running = True
                        sim_state.started_at = now
                        sim_state.updated_at = now
                    interval = sim_state.tick_interval_seconds

            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop(interval), name="factory-simulator-loop")
            logger.info("Simulation started (interval=%.2fs).", interval)

        status_payload = await self.get_status()
        await self._ws_manager.broadcast("simulation_status", self._serialize_status(status_payload))
        return status_payload

    async def stop(self) -> Dict[str, Any]:
        """Stop the background simulation loop cleanly."""
        tick_subscriber_batch: List[Dict[str, Any]] = []
        async with self._lock:
            self._stop_event.set()
            task = self._task
            self._task = None

        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        now = _utcnow()
        async with self._session_factory() as session:
            async with session.begin():
                sim_state = await session.get(SimulationState, 1)
                if sim_state is not None:
                    sim_state.is_running = False
                    sim_state.stopped_at = now
                    sim_state.updated_at = now

        logger.info("Simulation stopped.")
        status_payload = await self.get_status()
        await self._ws_manager.broadcast("simulation_status", self._serialize_status(status_payload))
        return status_payload

    async def reset(self) -> Dict[str, Any]:
        """Stop loop if active, clear active faults/events, and restore machines to nominal state."""
        if self.is_loop_active:
            await self.stop()

        tick_subscriber_batch: List[Dict[str, Any]] = []
        async with self._lock:
            self._drift_state.clear()
            self._auto_event_cooldown.clear()
            now = _utcnow()
            status_changes: List[Dict[str, Any]] = []

            async with self._session_factory() as session:
                async with session.begin():
                    # Resolve active events
                    await session.execute(
                        update(FactoryEvent)
                        .where(FactoryEvent.is_active.is_(True))
                        .values(is_active=False, resolved_at=now)
                    )

                    machines = (await session.execute(select(FactoryMachine))).scalars().all()
                    for machine in machines:
                        spec = self._registry.get(machine.id)
                        if spec is None:
                            continue
                        prev_health_status = machine.health_status
                        prev_op_status = machine.operating_status
                        nominal_readings = self._build_initial_readings(spec)
                        assessment = calculate_machine_health(
                            readings=nominal_readings,
                            sensor_config=machine.sensor_config,
                            active_event_severities=[],
                            operating_status="running",
                        )
                        machine.operating_status = "running"
                        machine.health_status = assessment.health_status
                        machine.health_score = assessment.health_score
                        machine.production_count = 0
                        machine.latest_readings = nominal_readings
                        machine.updated_at = now

                        if prev_health_status != "healthy" or prev_op_status != "running":
                            status_changes.append(
                                {
                                    "machine_id": machine.id,
                                    "previous_status": prev_health_status,
                                    "new_status": machine.health_status,
                                    "operating_status": machine.operating_status,
                                    "health_score": machine.health_score,
                                }
                            )

                    sim_state = await session.get(SimulationState, 1)
                    if sim_state is not None:
                        sim_state.is_running = False
                        sim_state.tick_count = 0
                        sim_state.active_faults = {}
                        sim_state.last_tick_at = None
                        sim_state.stopped_at = now
                        sim_state.updated_at = now

            logger.info("Factory simulation reset to baseline nominal state.")

        for change in status_changes:
            await self._ws_manager.broadcast("machine_status_changed", change)
        status_payload = await self.get_status()
        await self._ws_manager.broadcast("simulation_status", self._serialize_status(status_payload))
        return status_payload

    async def trigger_event(
        self,
        machine_id: str,
        event_type: str,
        severity: str,
    ) -> tuple[FactoryEvent, FactoryMachine]:
        """Manually inject an abnormal event onto a machine, persist to DB, and broadcast."""
        spec = self._registry.get(machine_id)
        if spec is None:
            raise NotFoundError(
                "MACHINE_NOT_FOUND",
                f"Machine '{machine_id}' not found.",
                {"machine_id": machine_id},
            )

        scenario, sensor_spec = resolve_scenario_sensor(spec, event_type)
        target_value = compute_fault_target_value(sensor_spec, scenario.direction, severity)
        description = build_event_description(scenario, spec, sensor_spec, target_value)

        now = _utcnow()
        status_change_payload: Optional[Dict[str, Any]] = None

        tick_subscriber_batch: List[Dict[str, Any]] = []
        async with self._lock:
            async with self._session_factory() as session:
                async with session.begin():
                    machine = await session.get(FactoryMachine, machine_id)
                    if machine is None:
                        raise NotFoundError("MACHINE_NOT_FOUND", f"Machine '{machine_id}' not found.")

                    sim_state = await session.get(SimulationState, 1)
                    if sim_state is None:
                        sim_state = SimulationState(
                            id=1,
                            is_running=False,
                            tick_interval_seconds=1.0,
                            tick_count=0,
                            active_faults={},
                            updated_at=now,
                        )
                        session.add(sim_state)

                    # Store fault override so continuous simulation sustains the abnormality
                    faults = dict(sim_state.active_faults or {})
                    machine_faults = [
                        f for f in faults.get(machine_id, []) if f.get("sensor_name") != sensor_spec.name
                    ]
                    machine_faults.append(
                        {
                            "event_type": event_type,
                            "sensor_name": sensor_spec.name,
                            "severity": severity,
                            "target_value": target_value,
                            "triggered_at": now.isoformat(),
                        }
                    )
                    faults[machine_id] = machine_faults
                    sim_state.active_faults = faults
                    sim_state.updated_at = now

                    # Update sensor readings immediately
                    updated_readings = dict(machine.latest_readings or self._build_initial_readings(spec))
                    updated_readings[sensor_spec.name] = target_value
                    if event_type == "machine_breakdown":
                        for k in ("rpm", "conveyor_speed", "motor_load"):
                            if k in updated_readings:
                                updated_readings[k] = 0.0

                    # Persist new FactoryEvent
                    event = FactoryEvent(
                        id=uuid4(),
                        machine_id=machine_id,
                        event_type=event_type,
                        sensor_name=sensor_spec.name,
                        observed_value=target_value,
                        normal_operating_range={
                            "min": sensor_spec.normal_min,
                            "max": sensor_spec.normal_max,
                            "unit": sensor_spec.unit,
                        },
                        severity=severity,
                        timestamp=now,
                        event_description=description,
                        is_active=True,
                    )
                    session.add(event)

                    # Gather active event severities for health calculation
                    existing_sevs = (
                        await session.execute(
                            select(FactoryEvent.severity).where(
                                FactoryEvent.machine_id == machine_id,
                                FactoryEvent.is_active.is_(True),
                            )
                        )
                    ).scalars().all()
                    all_sevs = list(existing_sevs) + [severity]

                    new_op_status = (
                        "breakdown"
                        if event_type == "machine_breakdown"
                        else ("critical" if severity == "critical" else "warning")
                    )

                    assessment = calculate_machine_health(
                        readings=updated_readings,
                        sensor_config=machine.sensor_config,
                        active_event_severities=all_sevs,
                        operating_status=new_op_status,
                    )

                    prev_health_status = machine.health_status
                    machine.operating_status = new_op_status
                    machine.health_status = assessment.health_status
                    machine.health_score = assessment.health_score
                    machine.latest_readings = updated_readings
                    machine.updated_at = now

                    reading_row = SensorReading(
                        id=uuid4(),
                        machine_id=machine_id,
                        timestamp=now,
                        operating_status=machine.operating_status,
                        production_count=machine.production_count,
                        health_score=machine.health_score,
                        readings=updated_readings,
                        quality_flag="VALID",
                    )
                    session.add(reading_row)

                    if prev_health_status != machine.health_status:
                        status_change_payload = {
                            "machine_id": machine_id,
                            "previous_status": prev_health_status,
                            "new_status": machine.health_status,
                            "operating_status": machine.operating_status,
                            "health_score": machine.health_score,
                        }

        # Broadcast outside transaction
        await self._ws_manager.broadcast(
            "sensor_readings",
            {
                "tick_count": None,
                "readings": [
                    {
                        "machine_id": machine.id,
                        "timestamp": now.isoformat(),
                        "operating_status": machine.operating_status,
                        "health_status": machine.health_status,
                        "health_score": machine.health_score,
                        "production_count": machine.production_count,
                        "readings": machine.latest_readings,
                    }
                ],
            },
        )
        await self._ws_manager.broadcast(
            "factory_event",
            {
                "event_id": str(event.id),
                "machine_id": event.machine_id,
                "event_type": event.event_type,
                "sensor_name": event.sensor_name,
                "observed_value": event.observed_value,
                "normal_operating_range": event.normal_operating_range,
                "severity": event.severity,
                "timestamp": event.timestamp.isoformat(),
                "event_description": event.event_description,
            },
        )
        if status_change_payload is not None:
            await self._ws_manager.broadcast("machine_status_changed", status_change_payload)

        await self._notify_reading_subscribers(
            [
                {
                    "machine_id": machine.id,
                    "machine_name": machine.name,
                    "timestamp": now,
                    "operating_status": machine.operating_status,
                    "health_status": machine.health_status,
                    "health_score": machine.health_score,
                    "production_count": machine.production_count,
                    "readings": machine.latest_readings,
                    "sensor_config": machine.sensor_config,
                    "related_event_id": str(event.id),
                }
            ]
        )

        logger.warning(
            "Triggered %s (%s) on %s: %s", event_type, severity, machine_id, description
        )
        return event, machine

    async def run_single_tick(self) -> List[Dict[str, Any]]:
        """Generate one simulation tick across all factory machines and persist to DB."""
        now = _utcnow()
        tick_readings_payload: List[Dict[str, Any]] = []
        new_events_payload: List[Dict[str, Any]] = []
        status_changes: List[Dict[str, Any]] = []

        tick_subscriber_batch: List[Dict[str, Any]] = []
        async with self._lock:
            async with self._session_factory() as session:
                async with session.begin():
                    sim_state = await session.get(SimulationState, 1)
                    if sim_state is None:
                        sim_state = SimulationState(
                            id=1,
                            is_running=False,
                            tick_interval_seconds=1.0,
                            tick_count=0,
                            active_faults={},
                            updated_at=now,
                        )
                        session.add(sim_state)

                    sim_state.tick_count += 1
                    sim_state.last_tick_at = now
                    sim_state.updated_at = now
                    tick_count = sim_state.tick_count
                    active_faults_map = sim_state.active_faults or {}

                    machines = (
                        await session.execute(select(FactoryMachine).order_by(FactoryMachine.id))
                    ).scalars().all()

                    all_active_events = (
                        await session.execute(
                            select(FactoryEvent).where(FactoryEvent.is_active.is_(True))
                        )
                    ).scalars().all()
                    active_events_by_machine: Dict[str, List[FactoryEvent]] = {}
                    for ev in all_active_events:
                        active_events_by_machine.setdefault(ev.machine_id, []).append(ev)

                    for machine in machines:
                        spec = self._registry.get(machine.id)
                        if spec is None:
                            continue

                        machine_faults = active_faults_map.get(machine.id, [])
                        prev_readings = machine.latest_readings or {}
                        new_readings: Dict[str, float] = {}

                        for sensor_name, sensor_spec in spec.sensors.items():
                            new_readings[sensor_name] = self._generate_sensor_value(
                                machine=spec,
                                sensor=sensor_spec,
                                tick_count=tick_count,
                                operating_status=machine.operating_status,
                                active_faults=machine_faults,
                                previous_value=prev_readings.get(sensor_name),
                            )

                        # Increment production count when actively producing
                        if machine.operating_status not in ("offline", "breakdown", "idle"):
                            if self._rng.random() <= spec.cycle_increment_prob:
                                machine.production_count += 1

                        # Check active DB events for this machine (pre-fetched in batch)
                        active_events = active_events_by_machine.get(machine.id, [])
                        active_sevs = [ev.severity for ev in active_events]

                        # Detect natural threshold violations (if not already active for same sensor)
                        active_sensors = {ev.sensor_name for ev in active_events}
                        for sensor_name, sensor_spec in spec.sensors.items():
                            val = new_readings[sensor_name]
                            sev = classify_sensor_severity(val, sensor_spec)
                            if sev and sensor_name not in active_sensors:
                                cooldown_key = (machine.id, sensor_name)
                                last_tick = self._auto_event_cooldown.get(cooldown_key, -999)
                                if tick_count - last_tick >= 10:
                                    self._auto_event_cooldown[cooldown_key] = tick_count
                                    ev_type = SENSOR_DEFAULT_EVENT_TYPE.get(sensor_name, "temperature_anomaly")
                                    scenario, _ = resolve_scenario_sensor(spec, ev_type)
                                    desc = build_event_description(scenario, spec, sensor_spec, val)
                                    ev = FactoryEvent(
                                        id=uuid4(),
                                        machine_id=machine.id,
                                        event_type=ev_type,
                                        sensor_name=sensor_name,
                                        observed_value=val,
                                        normal_operating_range={
                                            "min": sensor_spec.normal_min,
                                            "max": sensor_spec.normal_max,
                                            "unit": sensor_spec.unit,
                                        },
                                        severity=sev,
                                        timestamp=now,
                                        event_description=desc,
                                        is_active=True,
                                    )
                                    session.add(ev)
                                    active_sevs.append(sev)
                                    new_events_payload.append(
                                        {
                                            "event_id": str(ev.id),
                                            "machine_id": ev.machine_id,
                                            "event_type": ev.event_type,
                                            "sensor_name": ev.sensor_name,
                                            "observed_value": ev.observed_value,
                                            "normal_operating_range": ev.normal_operating_range,
                                            "severity": ev.severity,
                                            "timestamp": ev.timestamp.isoformat(),
                                            "event_description": ev.event_description,
                                        }
                                    )

                        assessment = calculate_machine_health(
                            readings=new_readings,
                            sensor_config=machine.sensor_config,
                            active_event_severities=active_sevs,
                            operating_status=machine.operating_status,
                        )

                        prev_health_status = machine.health_status
                        machine.health_status = assessment.health_status
                        machine.health_score = assessment.health_score
                        machine.latest_readings = new_readings
                        machine.updated_at = now

                        if prev_health_status != machine.health_status:
                            status_changes.append(
                                {
                                    "machine_id": machine.id,
                                    "previous_status": prev_health_status,
                                    "new_status": machine.health_status,
                                    "operating_status": machine.operating_status,
                                    "health_score": machine.health_score,
                                }
                            )

                        session.add(
                            SensorReading(
                                id=uuid4(),
                                machine_id=machine.id,
                                timestamp=now,
                                operating_status=machine.operating_status,
                                production_count=machine.production_count,
                                health_score=machine.health_score,
                                readings=new_readings,
                                quality_flag="VALID",
                            )
                        )

                        tick_readings_payload.append(
                            {
                                "machine_id": machine.id,
                                "timestamp": now.isoformat(),
                                "operating_status": machine.operating_status,
                                "health_status": machine.health_status,
                                "health_score": machine.health_score,
                                "production_count": machine.production_count,
                                "readings": new_readings,
                            }
                        )
                        tick_subscriber_batch.append(
                            {
                                "machine_id": machine.id,
                                "machine_name": machine.name,
                                "timestamp": now,
                                "operating_status": machine.operating_status,
                                "health_status": machine.health_status,
                                "health_score": machine.health_score,
                                "production_count": machine.production_count,
                                "readings": new_readings,
                                "sensor_config": machine.sensor_config,
                                "related_event_id": None,
                            }
                        )

        # Broadcast updates via WebSocket
        await self._ws_manager.broadcast(
            "sensor_readings",
            {"tick_count": tick_count, "readings": tick_readings_payload},
        )
        for ev_payload in new_events_payload:
            await self._ws_manager.broadcast("factory_event", ev_payload)
        for change in status_changes:
            await self._ws_manager.broadcast("machine_status_changed", change)

        await self._notify_reading_subscribers(tick_subscriber_batch)

        return tick_readings_payload

    async def _run_loop(self, interval_seconds: float) -> None:
        """Background asyncio loop generating ticks continuously until stopped."""
        try:
            while not self._stop_event.is_set():
                try:
                    await self.run_single_tick()
                except Exception as exc:
                    logger.exception("Error during simulation tick: %s", exc)

                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=interval_seconds)
                except asyncio.TimeoutError:
                    continue
        except asyncio.CancelledError:
            logger.debug("Simulation background task cancelled.")
            raise

    @staticmethod
    def _serialize_status(status_payload: Dict[str, Any]) -> Dict[str, Any]:
        serialized = dict(status_payload)
        for dt_key in ("started_at", "stopped_at", "last_tick_at"):
            val = serialized.get(dt_key)
            if isinstance(val, datetime):
                serialized[dt_key] = val.isoformat()
        return serialized
