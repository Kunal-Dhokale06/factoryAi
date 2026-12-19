"""Phase 3 Monitoring Agent: real-time threshold anomaly detection, deduplication, and messaging."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.monitoring_config import MonitoringThresholdsConfig, SensorAnomalyRule
from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import ConflictError
from app.models.factory import FactoryEvent, FactoryMachine
from app.models.monitoring import AgentMessage, MonitoringAgentState, MonitoringFinding
from app.nvidia.nemotron_service import FactoryReasoningContext, NemotronReasoningService
from app.services.simulator.engine import FactorySimulatorEngine

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class DetectedAnomalyCandidate:
    """Intermediate deterministic anomaly candidate produced for a machine snapshot."""

    machine_id: str
    machine_name: str
    sensor_name: str
    observed_value: float
    expected_operating_range: Dict[str, Any]
    anomaly_type: str
    severity: str  # warning | high | critical
    excursion_ratio: float
    explanation: str
    recommended_next_investigation: str
    detection_timestamp: datetime


class MonitoringAgent:
    """Independent event-driven Monitoring Agent for smart factory machines."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        ws_manager: FactoryWebSocketManager,
        simulator: Optional[FactorySimulatorEngine] = None,
        config: Optional[MonitoringThresholdsConfig] = None,
        nemotron_service: Optional[NemotronReasoningService] = None,
    ) -> None:
        self._session_factory = session_factory
        self._ws_manager = ws_manager
        self._simulator = simulator
        self._config = config or MonitoringThresholdsConfig()
        self._nemotron = nemotron_service

        self._lifecycle_lock = asyncio.Lock()
        self._process_lock = asyncio.Lock()
        self._queue: asyncio.Queue[List[Dict[str, Any]]] = asyncio.Queue(maxsize=256)
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._message_subscribers: List[Callable[[Dict[str, Any]], Awaitable[None]]] = []

    def subscribe_messages(
        self, callback: Callable[[Dict[str, Any]], Awaitable[None]]
    ) -> None:
        """Register an async listener notified when an AgentMessage is published."""
        if callback not in self._message_subscribers:
            self._message_subscribers.append(callback)

    def unsubscribe_messages(
        self, callback: Callable[[Dict[str, Any]], Awaitable[None]]
    ) -> None:
        """Unregister a previously registered AgentMessage listener."""
        if callback in self._message_subscribers:
            self._message_subscribers.remove(callback)

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def config(self) -> MonitoringThresholdsConfig:
        return self._config

    async def initialize(self) -> None:
        """Ensure singleton MonitoringAgentState row exists cleanly in DB."""
        async with self._session_factory() as session:
            async with session.begin():
                state = await session.get(MonitoringAgentState, 1)
                now = _utcnow()
                if state is None:
                    session.add(
                        MonitoringAgentState(
                            id=1,
                            is_running=False,
                            readings_processed=0,
                            anomalies_detected=0,
                            messages_published=0,
                            updated_at=now,
                        )
                    )
                elif state.is_running:
                    state.is_running = False
                    state.stopped_at = now
                    state.updated_at = now

    async def start(self) -> Dict[str, Any]:
        """Start event-driven consumption of live simulator readings without duplicate tasks."""
        async with self._lifecycle_lock:
            if self.is_running:
                raise ConflictError(
                    "MONITORING_AGENT_ALREADY_RUNNING",
                    "Monitoring Agent is already running.",
                )

            now = _utcnow()
            async with self._session_factory() as session:
                async with session.begin():
                    state = await session.get(MonitoringAgentState, 1)
                    if state is None:
                        state = MonitoringAgentState(
                            id=1,
                            is_running=True,
                            started_at=now,
                            readings_processed=0,
                            anomalies_detected=0,
                            messages_published=0,
                            updated_at=now,
                        )
                        session.add(state)
                    else:
                        state.is_running = True
                        state.started_at = now
                        state.updated_at = now

            # Drain stale items if any existed from a previous run
            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                    self._queue.task_done()
                except asyncio.QueueEmpty:
                    break

            self._stop_event.clear()
            if self._simulator is not None:
                self._simulator.subscribe_readings(self._enqueue_readings)

            self._task = asyncio.create_task(self._consume_loop(), name="monitoring-agent-loop")
            logger.info("Monitoring Agent started (event-driven subscription active).")

        status_payload = await self.get_status()
        await self._ws_manager.broadcast(
            "monitoring_agent_status", self._serialize_status(status_payload)
        )
        return status_payload

    async def stop(self) -> Dict[str, Any]:
        """Stop Monitoring Agent cleanly and unsubscribe from simulator events."""
        async with self._lifecycle_lock:
            if self._simulator is not None:
                self._simulator.unsubscribe_readings(self._enqueue_readings)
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
                state = await session.get(MonitoringAgentState, 1)
                if state is not None:
                    state.is_running = False
                    state.stopped_at = now
                    state.updated_at = now

        logger.info("Monitoring Agent stopped.")
        status_payload = await self.get_status()
        await self._ws_manager.broadcast(
            "monitoring_agent_status", self._serialize_status(status_payload)
        )
        return status_payload

    async def _enqueue_readings(self, readings_batch: List[Dict[str, Any]]) -> None:
        """Non-blocking callback registered on FactorySimulatorEngine."""
        if not self.is_running:
            return
        try:
            self._queue.put_nowait(readings_batch)
        except asyncio.QueueFull:
            # Drop oldest batch to stay real-time if consumer falls behind
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except asyncio.QueueEmpty:
                pass
            self._queue.put_nowait(readings_batch)

    async def _consume_loop(self) -> None:
        """Single background consumer task processing simulator reading batches."""
        try:
            while not self._stop_event.is_set():
                try:
                    batch = await asyncio.wait_for(self._queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue

                try:
                    await self.evaluate_reading_batch(batch)
                except Exception as exc:
                    logger.exception("Error processing telemetry batch in Monitoring Agent: %s", exc)
                finally:
                    self._queue.task_done()
        except asyncio.CancelledError:
            logger.debug("Monitoring Agent consumer loop cancelled.")
            raise

    def detect_anomalies_for_snapshot(
        self,
        machine_id: str,
        machine_name: str,
        readings: Dict[str, float],
        sensor_config: Dict[str, Dict[str, Any]],
        operating_status: str,
        timestamp: Optional[datetime] = None,
    ) -> List[DetectedAnomalyCandidate]:
        """Pure deterministic rule-based anomaly detector for a single machine reading snapshot."""
        ts = timestamp or _utcnow()
        candidates: List[DetectedAnomalyCandidate] = []
        status_lower = operating_status.lower()
        is_shutdown = status_lower in self._config.shutdown_statuses

        if is_shutdown:
            candidates.append(
                DetectedAnomalyCandidate(
                    machine_id=machine_id,
                    machine_name=machine_name,
                    sensor_name="operating_status",
                    observed_value=0.0,
                    expected_operating_range={
                        "min": 1.0,
                        "max": 1.0,
                        "unit": "state",
                        "expected_status": "running",
                        "observed_status": operating_status,
                    },
                    anomaly_type="unexpected_shutdown",
                    severity="critical",
                    excursion_ratio=1.0,
                    explanation=(
                        f"{machine_name} ({machine_id}) entered unexpected '{operating_status}' status."
                    ),
                    recommended_next_investigation=self._config.shutdown_investigation,
                    detection_timestamp=ts,
                )
            )

        for sensor_name, cfg in sensor_config.items():
            if sensor_name not in readings:
                continue
            value = float(readings[sensor_name])

            # When a machine is already shut down/broken down, zero speed/RPM is expected
            # and already captured by 'unexpected_shutdown' above.
            if is_shutdown and sensor_name in ("rpm", "conveyor_speed", "motor_load") and value <= 0.0:
                continue

            candidate = self._evaluate_single_sensor(
                machine_id=machine_id,
                machine_name=machine_name,
                sensor_name=sensor_name,
                value=value,
                cfg=cfg,
                timestamp=ts,
            )
            if candidate is not None:
                candidates.append(candidate)

        return candidates

    def _evaluate_single_sensor(
        self,
        machine_id: str,
        machine_name: str,
        sensor_name: str,
        value: float,
        cfg: Dict[str, Any],
        timestamp: datetime,
    ) -> Optional[DetectedAnomalyCandidate]:
        """Classify threshold breaches for a single sensor using configurable rules."""
        normal_min = float(cfg["normal_min"])
        normal_max = float(cfg["normal_max"])
        unit = str(cfg.get("unit", ""))
        span = max(normal_max - normal_min, 1.0)

        rule: SensorAnomalyRule = self._config.sensor_rules.get(
            sensor_name, SensorAnomalyRule()
        )

        warn_high = cfg.get("warning_high")
        if warn_high is None:
            warn_high = normal_max + span * rule.default_warning_margin_ratio
        else:
            warn_high = float(warn_high)

        crit_high = cfg.get("critical_high")
        if crit_high is None:
            crit_high = normal_max + span * rule.default_critical_margin_ratio
        else:
            crit_high = float(crit_high)

        warn_low = cfg.get("warning_low")
        if warn_low is not None:
            warn_low = float(warn_low)
        elif rule.low_anomaly_type is not None:
            warn_low = normal_min - span * rule.default_warning_margin_ratio

        crit_low = cfg.get("critical_low")
        if crit_low is not None:
            crit_low = float(crit_low)
        elif rule.low_anomaly_type is not None:
            crit_low = normal_min - span * rule.default_critical_margin_ratio

        severity: Optional[str] = None
        direction: Optional[str] = None
        excursion_ratio = 0.0

        if value >= crit_high:
            severity = "critical"
            direction = "high"
            excursion_ratio = min((value - crit_high) / span, 1.0)
        elif crit_low is not None and value <= crit_low:
            severity = "critical"
            direction = "low"
            excursion_ratio = min((crit_low - value) / span, 1.0)
        elif value >= warn_high:
            severity = "high"
            direction = "high"
            excursion_ratio = min((value - warn_high) / max(crit_high - warn_high, 1.0), 1.0)
        elif warn_low is not None and value <= warn_low:
            severity = "high"
            direction = "low"
            excursion_ratio = min((warn_low - value) / max(warn_low - (crit_low or warn_low - span), 1.0), 1.0)
        elif value > normal_max:
            severity = "warning"
            direction = "high"
            excursion_ratio = min((value - normal_max) / max(warn_high - normal_max, 1.0), 1.0)
        elif value < normal_min:
            severity = "warning"
            direction = "low"
            excursion_ratio = min((normal_min - value) / max(normal_min - (warn_low or normal_min - span), 1.0), 1.0)

        if severity is None or direction is None:
            return None

        if direction == "high":
            anomaly_type = rule.high_anomaly_type or f"high_{sensor_name}"
            investigation = rule.high_investigation
            dir_phrase = "above"
        else:
            anomaly_type = rule.low_anomaly_type or f"low_{sensor_name}"
            investigation = rule.low_investigation
            dir_phrase = "below"

        explanation = (
            f"{machine_name} ({machine_id}) reported {sensor_name}={value:.2f} {unit}, "
            f"which is {dir_phrase} expected operating range {normal_min:.2f}-{normal_max:.2f} {unit} "
            f"(severity: {severity})."
        )

        return DetectedAnomalyCandidate(
            machine_id=machine_id,
            machine_name=machine_name,
            sensor_name=sensor_name,
            observed_value=round(value, 2),
            expected_operating_range={
                "min": normal_min,
                "max": normal_max,
                "unit": unit,
                "warning_high": warn_high,
                "critical_high": crit_high,
                "warning_low": warn_low,
                "critical_low": crit_low,
            },
            anomaly_type=anomaly_type,
            severity=severity,
            excursion_ratio=round(max(0.0, excursion_ratio), 4),
            explanation=explanation,
            recommended_next_investigation=investigation,
            detection_timestamp=timestamp,
        )

    def calculate_rule_confidence(
        self,
        severity: str,
        excursion_ratio: float,
        occurrence_count: int = 1,
    ) -> float:
        """Compute deterministic rule-based confidence score (0..0.99), distinct from ML predictions."""
        c_cfg = self._config.confidence_rules
        base = c_cfg.base_by_severity.get(severity, 0.60)
        excursion_bonus = min(max(excursion_ratio, 0.0), 1.0) * c_cfg.max_excursion_bonus
        persistence_bonus = min(
            max(occurrence_count - 1, 0) * c_cfg.persistence_bonus_step,
            c_cfg.max_persistence_bonus,
        )
        return round(min(c_cfg.max_confidence, base + excursion_bonus + persistence_bonus), 4)

    async def evaluate_reading_batch(self, readings_batch: List[Dict[str, Any]]) -> Dict[str, int]:
        """Evaluate a batch of machine reading snapshots, deduplicate, resolve, persist, and publish."""
        if not readings_batch:
            return {"processed": 0, "new_findings": 0, "resolved_findings": 0, "messages_published": 0}

        broadcast_queue: List[Tuple[str, Dict[str, Any]]] = []
        summary = {"processed": 0, "new_findings": 0, "resolved_findings": 0, "messages_published": 0}

        async with self._process_lock:
            now = _utcnow()
            async with self._session_factory() as session:
                async with session.begin():
                    batch_machine_ids = list({item["machine_id"] for item in readings_batch})
                    all_active_rows = (
                        await session.execute(
                            select(MonitoringFinding).where(
                                MonitoringFinding.machine_id.in_(batch_machine_ids),
                                MonitoringFinding.status == "active",
                            )
                        )
                    ).scalars().all()
                    active_by_machine: Dict[str, Dict[Tuple[str, str], MonitoringFinding]] = {}
                    for row in all_active_rows:
                        active_by_machine.setdefault(row.machine_id, {})[
                            (row.sensor_name, row.anomaly_type)
                        ] = row

                    active_events_by_key: Optional[Dict[Tuple[str, str], UUID]] = None

                    for item in readings_batch:
                        machine_id = item["machine_id"]
                        machine_name = item.get("machine_name")
                        sensor_config = item.get("sensor_config")
                        if machine_name is None or sensor_config is None:
                            machine_row = await session.get(FactoryMachine, machine_id)
                            if machine_row is None:
                                continue
                            machine_name = machine_row.name
                            sensor_config = machine_row.sensor_config

                        raw_ts = item.get("timestamp")
                        if isinstance(raw_ts, str):
                            ts = datetime.fromisoformat(raw_ts)
                        elif isinstance(raw_ts, datetime):
                            ts = raw_ts
                        else:
                            ts = now

                        candidates = self.detect_anomalies_for_snapshot(
                            machine_id=machine_id,
                            machine_name=machine_name,
                            readings=item.get("readings", {}),
                            sensor_config=sensor_config or {},
                            operating_status=item.get("operating_status", "running"),
                            timestamp=ts,
                        )
                        summary["processed"] += 1

                        active_by_key = active_by_machine.get(machine_id, {})

                        candidate_keys = {(c.sensor_name, c.anomaly_type) for c in candidates}

                        # 1. Resolve previously active incidents that have returned to normal
                        for key, existing in active_by_key.items():
                            if key not in candidate_keys:
                                existing.status = "resolved"
                                existing.resolved_at = ts
                                summary["resolved_findings"] += 1
                                broadcast_queue.append(
                                    (
                                        "monitoring_finding_resolved",
                                        {
                                            "anomaly_id": str(existing.id),
                                            "machine_id": existing.machine_id,
                                            "sensor_name": existing.sensor_name,
                                            "anomaly_type": existing.anomaly_type,
                                            "resolved_at": ts.isoformat(),
                                        },
                                    )
                                )

                        # 2. Create or deduplicate active anomalies
                        related_event_uuid: Optional[UUID] = None
                        if item.get("related_event_id"):
                            try:
                                related_event_uuid = UUID(str(item["related_event_id"]))
                            except ValueError:
                                related_event_uuid = None

                        for candidate in candidates:
                            key = (candidate.sensor_name, candidate.anomaly_type)
                            existing = active_by_key.get(key)

                            if existing is not None:
                                # Deduplicate ongoing incident; update latest observation
                                prev_severity = existing.severity
                                existing.observed_value = candidate.observed_value
                                existing.last_observed_at = ts
                                existing.occurrence_count += 1
                                existing.confidence_score = self.calculate_rule_confidence(
                                    candidate.severity,
                                    candidate.excursion_ratio,
                                    existing.occurrence_count,
                                )
                                existing.explanation = candidate.explanation

                                if prev_severity != candidate.severity:
                                    existing.severity = candidate.severity
                                    msg = self._build_agent_message(
                                        finding=existing,
                                        message_type="anomaly_escalated",
                                        timestamp=ts,
                                    )
                                    session.add(msg)
                                    summary["messages_published"] += 1
                                    broadcast_queue.append(
                                        ("monitoring_finding", self._serialize_finding(existing))
                                    )
                                    broadcast_queue.append(
                                        ("agent_message", self._serialize_message(msg))
                                    )
                                continue

                            # Correlate with active FactoryEvent if not provided directly
                            ev_id = related_event_uuid
                            if ev_id is None:
                                if active_events_by_key is None:
                                    ev_rows = (
                                        await session.execute(
                                            select(
                                                FactoryEvent.id,
                                                FactoryEvent.machine_id,
                                                FactoryEvent.sensor_name,
                                            ).where(
                                                FactoryEvent.machine_id.in_(batch_machine_ids),
                                                FactoryEvent.is_active.is_(True),
                                            )
                                        )
                                    ).all()
                                    active_events_by_key = {
                                        (m_id, s_name): eid for eid, m_id, s_name in ev_rows
                                    }
                                ev_id = active_events_by_key.get((machine_id, candidate.sensor_name))

                            confidence = self.calculate_rule_confidence(
                                candidate.severity,
                                candidate.excursion_ratio,
                                occurrence_count=1,
                            )
                            finding = MonitoringFinding(
                                id=uuid4(),
                                machine_id=candidate.machine_id,
                                machine_name=candidate.machine_name,
                                sensor_name=candidate.sensor_name,
                                observed_value=candidate.observed_value,
                                expected_operating_range=candidate.expected_operating_range,
                                anomaly_type=candidate.anomaly_type,
                                severity=candidate.severity,
                                confidence_score=confidence,
                                confidence_method="deterministic_rule_based",
                                detection_timestamp=ts,
                                last_observed_at=ts,
                                occurrence_count=1,
                                explanation=candidate.explanation,
                                recommended_next_investigation=candidate.recommended_next_investigation,
                                status="active",
                                related_event_id=ev_id,
                            )
                            session.add(finding)
                            await session.flush()
                            summary["new_findings"] += 1

                            msg = self._build_agent_message(
                                finding=finding,
                                message_type="anomaly_detected",
                                timestamp=ts,
                            )
                            session.add(msg)
                            summary["messages_published"] += 1

                            broadcast_queue.append(
                                ("monitoring_finding", self._serialize_finding(finding))
                            )
                            broadcast_queue.append(("agent_message", self._serialize_message(msg)))

                    state = await session.get(MonitoringAgentState, 1)
                    if state is None:
                        state = MonitoringAgentState(
                            id=1,
                            is_running=self.is_running,
                            readings_processed=summary["processed"],
                            anomalies_detected=summary["new_findings"],
                            messages_published=summary["messages_published"],
                            last_processed_at=now,
                            updated_at=now,
                        )
                        session.add(state)
                    else:
                        state.readings_processed += summary["processed"]
                        state.anomalies_detected += summary["new_findings"]
                        state.messages_published += summary["messages_published"]
                        state.last_processed_at = now
                        state.updated_at = now

        for event_type, payload in broadcast_queue:
            await self._ws_manager.broadcast(event_type, payload)
            if event_type == "agent_message":
                for callback in list(self._message_subscribers):
                    try:
                        await callback(payload)
                    except Exception as exc:
                        logger.exception("Error notifying message subscriber %s: %s", callback, exc)

        return summary

    async def explain_finding_with_ai(
        self,
        finding: MonitoringFinding,
        readings: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Optional advisory explanation via NVIDIA Nemotron; never replaces deterministic rules."""
        if self._nemotron is None or not self._nemotron.client.settings.nvidia_ai_enabled:
            return None
        ctx = FactoryReasoningContext(
            machine_id=finding.machine_id,
            machine_name=finding.machine_name,
            sensor_readings=readings or {},
            monitoring_findings=[
                {
                    "anomaly_id": str(finding.id),
                    "anomaly_type": finding.anomaly_type,
                    "sensor_name": finding.sensor_name,
                    "observed_value": finding.observed_value,
                    "severity": finding.severity,
                    "explanation": finding.explanation,
                }
            ],
            focus_question="Explain the detected machine abnormality and key inspection checks.",
        )
        out = await self._nemotron.reason(ctx, allow_fallback=True)
        return out.model_dump(mode="json")

    def _build_agent_message(
        self,
        finding: MonitoringFinding,
        message_type: str,
        timestamp: datetime,
    ) -> AgentMessage:
        priority = self._config.severity_to_priority.get(finding.severity, "medium")
        return AgentMessage(
            message_id=uuid4(),
            sender_agent=self._config.sender_agent,
            receiver_agent=self._config.receiver_agent,
            message_type=message_type,
            machine_id=finding.machine_id,
            finding_id=finding.id,
            timestamp=timestamp,
            priority=priority,
            payload={
                "anomaly_id": str(finding.id),
                "machine_name": finding.machine_name,
                "sensor_name": finding.sensor_name,
                "observed_value": finding.observed_value,
                "expected_operating_range": finding.expected_operating_range,
                "anomaly_type": finding.anomaly_type,
                "severity": finding.severity,
                "confidence_score": finding.confidence_score,
                "confidence_method": finding.confidence_method,
                "explanation": finding.explanation,
                "recommended_next_investigation": finding.recommended_next_investigation,
            },
            # Never claim another agent processed it before Predictive Intelligence Agent exists
            status="published",
        )

    async def get_status(self) -> Dict[str, Any]:
        """Return operational status and counters for the Monitoring Agent."""
        async with self._session_factory() as session:
            state = await session.get(MonitoringAgentState, 1)
            active_findings = (
                await session.execute(
                    select(func.count(MonitoringFinding.id)).where(
                        MonitoringFinding.status == "active"
                    )
                )
            ).scalar_one()

            if state is None:
                return {
                    "is_running": self.is_running,
                    "started_at": None,
                    "stopped_at": None,
                    "last_processed_at": None,
                    "readings_processed": 0,
                    "anomalies_detected": 0,
                    "messages_published": 0,
                    "active_findings_count": active_findings,
                    "queue_depth": self._queue.qsize(),
                }

            return {
                "is_running": state.is_running and self.is_running,
                "started_at": state.started_at,
                "stopped_at": state.stopped_at,
                "last_processed_at": state.last_processed_at,
                "readings_processed": state.readings_processed,
                "anomalies_detected": state.anomalies_detected,
                "messages_published": state.messages_published,
                "active_findings_count": active_findings,
                "queue_depth": self._queue.qsize(),
            }

    async def get_statistics(self) -> Dict[str, Any]:
        """Return aggregated monitoring findings and communication metrics."""
        async with self._session_factory() as session:
            total_findings = (
                await session.execute(select(func.count(MonitoringFinding.id)))
            ).scalar_one()
            active_findings = (
                await session.execute(
                    select(func.count(MonitoringFinding.id)).where(
                        MonitoringFinding.status == "active"
                    )
                )
            ).scalar_one()
            resolved_findings = total_findings - active_findings

            sev_rows = (
                await session.execute(
                    select(MonitoringFinding.severity, func.count(MonitoringFinding.id)).group_by(
                        MonitoringFinding.severity
                    )
                )
            ).all()
            machine_rows = (
                await session.execute(
                    select(MonitoringFinding.machine_id, func.count(MonitoringFinding.id)).group_by(
                        MonitoringFinding.machine_id
                    )
                )
            ).all()
            type_rows = (
                await session.execute(
                    select(
                        MonitoringFinding.anomaly_type, func.count(MonitoringFinding.id)
                    ).group_by(MonitoringFinding.anomaly_type)
                )
            ).all()
            total_messages = (
                await session.execute(select(func.count(AgentMessage.message_id)))
            ).scalar_one()
            state = await session.get(MonitoringAgentState, 1)

            return {
                "total_findings": total_findings,
                "active_findings": active_findings,
                "resolved_findings": resolved_findings,
                "by_severity": {sev: count for sev, count in sev_rows},
                "by_machine": {mid: count for mid, count in machine_rows},
                "by_anomaly_type": {atype: count for atype, count in type_rows},
                "total_messages_published": total_messages,
                "readings_processed": state.readings_processed if state else 0,
            }

    @staticmethod
    def _serialize_finding(finding: MonitoringFinding) -> Dict[str, Any]:
        return {
            "anomaly_id": str(finding.id),
            "machine_id": finding.machine_id,
            "machine_name": finding.machine_name,
            "sensor_name": finding.sensor_name,
            "observed_value": finding.observed_value,
            "expected_operating_range": finding.expected_operating_range,
            "anomaly_type": finding.anomaly_type,
            "severity": finding.severity,
            "confidence_score": finding.confidence_score,
            "confidence_method": finding.confidence_method,
            "detection_timestamp": finding.detection_timestamp.isoformat(),
            "last_observed_at": finding.last_observed_at.isoformat(),
            "occurrence_count": finding.occurrence_count,
            "explanation": finding.explanation,
            "recommended_next_investigation": finding.recommended_next_investigation,
            "status": finding.status,
            "related_event_id": str(finding.related_event_id) if finding.related_event_id else None,
        }

    @staticmethod
    def _serialize_message(msg: AgentMessage) -> Dict[str, Any]:
        return {
            "message_id": str(msg.message_id),
            "sender_agent": msg.sender_agent,
            "receiver_agent": msg.receiver_agent,
            "message_type": msg.message_type,
            "machine_id": msg.machine_id,
            "timestamp": msg.timestamp.isoformat(),
            "priority": msg.priority,
            "payload": msg.payload,
            "status": msg.status,
        }

    @staticmethod
    def _serialize_status(status_payload: Dict[str, Any]) -> Dict[str, Any]:
        serialized = dict(status_payload)
        for key in ("started_at", "stopped_at", "last_processed_at"):
            val = serialized.get(key)
            if isinstance(val, datetime):
                serialized[key] = val.isoformat()
        return serialized
