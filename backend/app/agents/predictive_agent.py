"""Phase 4 Predictive Intelligence Agent: historical trend analysis, pattern detection & risk scoring."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.agents.monitoring_agent import MonitoringAgent
from app.agents.predictive_config import PredictiveAgentConfig
from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import ConflictError, NotFoundError
from app.models.factory import FactoryMachine, SensorReading
from app.models.monitoring import AgentMessage, MonitoringFinding
from app.models.predictive import (
    FailurePattern,
    MaintenanceRecommendation,
    PredictiveAgentState,
    PredictiveAssessment,
)
from app.nvidia.nemotron_service import FactoryReasoningContext, NemotronReasoningService

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class PatternCandidate:
    """Intermediate detected failure pattern before DB persistence."""

    pattern_type: str
    severity_signal: str  # low | medium | high | critical
    affected_sensors: List[str]
    evidence: Dict[str, Any]
    explanation: str


class PredictiveIntelligenceAgent:
    """Modular, event-driven Predictive Intelligence Agent."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        ws_manager: FactoryWebSocketManager,
        monitoring_agent: Optional[MonitoringAgent] = None,
        config: Optional[PredictiveAgentConfig] = None,
        nemotron_service: Optional[NemotronReasoningService] = None,
    ) -> None:
        self._session_factory = session_factory
        self._ws_manager = ws_manager
        self._monitoring_agent = monitoring_agent
        self._config = config or PredictiveAgentConfig()
        self._nemotron = nemotron_service

        self._lifecycle_lock = asyncio.Lock()
        self._process_lock = asyncio.Lock()
        self._queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._message_subscribers: List[Callable[[Dict[str, Any]], Awaitable[None]]] = []

    def subscribe_messages(
        self, callback: Callable[[Dict[str, Any]], Awaitable[None]]
    ) -> None:
        """Register an async listener notified when Predictive Agent publishes an AgentMessage."""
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
    def config(self) -> PredictiveAgentConfig:
        return self._config

    async def initialize(self) -> None:
        """Ensure singleton PredictiveAgentState exists cleanly in DB."""
        async with self._session_factory() as session:
            async with session.begin():
                state = await session.get(PredictiveAgentState, 1)
                now = _utcnow()
                if state is None:
                    session.add(
                        PredictiveAgentState(
                            id=1,
                            is_running=False,
                            messages_consumed=0,
                            assessments_generated=0,
                            recommendations_generated=0,
                            messages_published=0,
                            updated_at=now,
                        )
                    )
                elif state.is_running:
                    state.is_running = False
                    state.stopped_at = now
                    state.updated_at = now

    async def start(self) -> Dict[str, Any]:
        """Start event-driven consumption of Monitoring Agent messages without duplicate tasks."""
        async with self._lifecycle_lock:
            if self.is_running:
                raise ConflictError(
                    "PREDICTIVE_AGENT_ALREADY_RUNNING",
                    "Predictive Intelligence Agent is already running.",
                )

            now = _utcnow()
            pending_backlog: List[Dict[str, Any]] = []
            async with self._session_factory() as session:
                async with session.begin():
                    state = await session.get(PredictiveAgentState, 1)
                    if state is None:
                        state = PredictiveAgentState(
                            id=1,
                            is_running=True,
                            started_at=now,
                            updated_at=now,
                        )
                        session.add(state)
                    else:
                        state.is_running = True
                        state.started_at = now
                        state.updated_at = now

                    # Fetch any unpublished/backlog messages addressed to this agent
                    backlog_rows = (
                        await session.execute(
                            select(AgentMessage)
                            .where(
                                AgentMessage.receiver_agent == self._config.agent_name,
                                AgentMessage.status == "published",
                            )
                            .order_by(AgentMessage.timestamp)
                            .limit(50)
                        )
                    ).scalars().all()
                    for row in backlog_rows:
                        pending_backlog.append(self._serialize_message(row))

            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                    self._queue.task_done()
                except asyncio.QueueEmpty:
                    break

            for msg_dict in pending_backlog:
                try:
                    self._queue.put_nowait(msg_dict)
                except asyncio.QueueFull:
                    break

            self._stop_event.clear()
            if self._monitoring_agent is not None:
                self._monitoring_agent.subscribe_messages(self._enqueue_message)

            self._task = asyncio.create_task(self._consume_loop(), name="predictive-agent-loop")
            logger.info(
                "Predictive Intelligence Agent started (backlog_queued=%d).", len(pending_backlog)
            )

        status_payload = await self.get_status()
        await self._ws_manager.broadcast(
            "predictive_agent_status", self._serialize_status(status_payload)
        )
        return status_payload

    async def stop(self) -> Dict[str, Any]:
        """Stop Predictive Intelligence Agent cleanly and unsubscribe from Monitoring Agent."""
        async with self._lifecycle_lock:
            if self._monitoring_agent is not None:
                self._monitoring_agent.unsubscribe_messages(self._enqueue_message)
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
                state = await session.get(PredictiveAgentState, 1)
                if state is not None:
                    state.is_running = False
                    state.stopped_at = now
                    state.updated_at = now

        logger.info("Predictive Intelligence Agent stopped.")
        status_payload = await self.get_status()
        await self._ws_manager.broadcast(
            "predictive_agent_status", self._serialize_status(status_payload)
        )
        return status_payload

    async def _enqueue_message(self, message: Dict[str, Any]) -> None:
        """Event-driven listener for AgentMessage events emitted by Monitoring Agent."""
        if not self.is_running:
            return
        if message.get("receiver_agent") != self._config.agent_name:
            return
        try:
            self._queue.put_nowait(message)
        except asyncio.QueueFull:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except asyncio.QueueEmpty:
                pass
            self._queue.put_nowait(message)

    async def _consume_loop(self) -> None:
        """Single background consumer task processing Monitoring Agent messages."""
        try:
            while not self._stop_event.is_set():
                try:
                    msg = await asyncio.wait_for(self._queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue

                try:
                    await self.process_incoming_message(msg)
                except Exception as exc:
                    logger.exception("Error processing AgentMessage in Predictive Agent: %s", exc)
                finally:
                    self._queue.task_done()
        except asyncio.CancelledError:
            logger.debug("Predictive Intelligence Agent consumer loop cancelled.")
            raise

    async def process_incoming_message(self, message: Dict[str, Any]) -> Optional[PredictiveAssessment]:
        """Consume a Monitoring Agent message, analyze the machine, and update message status."""
        msg_id_raw = message.get("message_id")
        machine_id = message.get("machine_id")
        if not machine_id:
            logger.warning("Received malformed AgentMessage without machine_id: %s", message)
            return None

        source_msg_uuid: Optional[UUID] = None
        if msg_id_raw:
            try:
                source_msg_uuid = UUID(str(msg_id_raw))
            except ValueError:
                source_msg_uuid = None

        source_finding_uuid: Optional[UUID] = None
        payload_data = message.get("payload") or {}
        if payload_data.get("anomaly_id"):
            try:
                source_finding_uuid = UUID(str(payload_data["anomaly_id"]))
            except ValueError:
                source_finding_uuid = None

        try:
            assessment, _created = await self.analyze_machine(
                machine_id=machine_id,
                source_finding_id=source_finding_uuid,
                source_message_id=source_msg_uuid,
                consumed_message_id=source_msg_uuid,
            )
            return assessment
        except Exception as exc:
            if source_msg_uuid is not None:
                async with self._session_factory() as session:
                    async with session.begin():
                        db_msg = await session.get(AgentMessage, source_msg_uuid)
                        if db_msg is not None:
                            db_msg.status = "failed"
            logger.exception("Failed to process message %s: %s", msg_id_raw, exc)
            raise

    # ------------------------------------------------------------------
    # Pure Analytical Functions (Deterministic & Independently Testable)
    # ------------------------------------------------------------------

    def compute_sensor_indicators(
        self,
        readings_asc: List[Tuple[datetime, Dict[str, float]]],
        sensor_config: Dict[str, Dict[str, Any]],
        latest_readings: Dict[str, float],
    ) -> Tuple[Dict[str, Dict[str, Any]], str]:
        """Compute historical average, min/max, std_dev, rate of change, and trend per sensor."""
        w_cfg = self._config.windows
        sample_count = len(readings_asc)
        if sample_count < w_cfg.min_samples_for_trend:
            sufficiency = "insufficient"
        elif sample_count < w_cfg.min_samples_for_sufficient:
            sufficiency = "limited"
        else:
            sufficiency = "sufficient"

        indicators: Dict[str, Dict[str, Any]] = {}
        sensor_names = sorted(set(sensor_config.keys()) | set(latest_readings.keys()))

        for sensor_name in sensor_names:
            cfg = sensor_config.get(sensor_name, {})
            unit = str(cfg.get("unit", ""))
            normal_min = float(cfg.get("normal_min", 0.0))
            normal_max = float(cfg.get("normal_max", 100.0))
            span = max(normal_max - normal_min, 1.0)

            points: List[Tuple[datetime, float]] = []
            for ts, rdict in readings_asc:
                if sensor_name in rdict and rdict[sensor_name] is not None:
                    points.append((_ensure_utc(ts), float(rdict[sensor_name])))

            if not points:
                current_val = float(latest_readings.get(sensor_name, 0.0))
                indicators[sensor_name] = {
                    "sensor_name": sensor_name,
                    "unit": unit,
                    "current_value": round(current_val, 3),
                    "historical_avg": round(current_val, 3),
                    "min_value": round(current_val, 3),
                    "max_value": round(current_val, 3),
                    "std_dev": 0.0,
                    "rate_of_change_per_min": 0.0,
                    "recent_trend": "insufficient_data",
                    "sample_count": 0,
                }
                continue

            values = [v for _, v in points]
            current_val = float(latest_readings.get(sensor_name, values[-1]))
            avg_val = sum(values) / len(values)
            min_val = min(values)
            max_val = max(values)
            variance = sum((v - avg_val) ** 2 for v in values) / len(values)
            std_dev = math.sqrt(variance)

            slope_per_min = 0.0
            if len(points) >= 2:
                t0 = points[0][0]
                xs = [(ts - t0).total_seconds() / 60.0 for ts, _ in points]
                x_mean = sum(xs) / len(xs)
                denom = sum((x - x_mean) ** 2 for x in xs)
                if denom > 1e-9:
                    numer = sum((x - x_mean) * (y - avg_val) for x, y in zip(xs, values))
                    slope_per_min = numer / denom

            # Trend classification
            if len(points) < w_cfg.min_samples_for_trend:
                trend = "insufficient_data"
            else:
                slope_threshold = span * 0.008
                if std_dev >= span * 0.22 and abs(slope_per_min) < slope_threshold:
                    trend = "volatile"
                elif slope_per_min >= slope_threshold:
                    trend = "increasing"
                elif slope_per_min <= -slope_threshold:
                    trend = "decreasing"
                else:
                    trend = "stable"

            indicators[sensor_name] = {
                "sensor_name": sensor_name,
                "unit": unit,
                "current_value": round(current_val, 3),
                "historical_avg": round(avg_val, 3),
                "min_value": round(min_val, 3),
                "max_value": round(max_val, 3),
                "std_dev": round(std_dev, 3),
                "rate_of_change_per_min": round(slope_per_min, 4),
                "recent_trend": trend,
                "sample_count": len(points),
            }

        return indicators, sufficiency

    def detect_failure_patterns(
        self,
        machine_id: str,
        machine_name: str,
        indicators: Dict[str, Dict[str, Any]],
        sensor_config: Dict[str, Dict[str, Any]],
        findings: List[MonitoringFinding],
        readings_statuses: List[str],
    ) -> List[PatternCandidate]:
        """Identify temporal, recurring, and multi-sensor failure patterns from real data."""
        p_cfg = self._config.patterns
        patterns: List[PatternCandidate] = []

        # 1. Gradually increasing temperature (temperature or motor_temperature)
        for temp_key in ("temperature", "motor_temperature"):
            if temp_key in indicators and temp_key in sensor_config:
                ind = indicators[temp_key]
                cfg = sensor_config[temp_key]
                normal_max = float(cfg["normal_max"])
                normal_min = float(cfg["normal_min"])
                unit = cfg.get("unit", "C")
                temp_findings = [f for f in findings if f.sensor_name == temp_key]
                if (
                    ind["rate_of_change_per_min"] >= p_cfg.temp_rising_slope_per_min
                    and ind["current_value"] > (normal_min + normal_max) / 2.0
                ) or (
                    ind["current_value"] > normal_max and ind["recent_trend"] == "increasing"
                ):
                    sev = "critical" if ind["current_value"] >= float(cfg.get("critical_high", normal_max + 20)) else (
                        "high" if ind["current_value"] >= float(cfg.get("warning_high", normal_max + 8)) else "medium"
                    )
                    patterns.append(
                        PatternCandidate(
                            pattern_type="gradual_temperature_increase",
                            severity_signal=sev,
                            affected_sensors=[temp_key],
                            evidence={
                                "current_value": ind["current_value"],
                                "historical_avg": ind["historical_avg"],
                                "rate_of_change_per_min": ind["rate_of_change_per_min"],
                                "normal_max": normal_max,
                                "unit": unit,
                                "related_findings": len(temp_findings),
                            },
                            explanation=(
                                f"{machine_name} ({machine_id}) shows rising {temp_key} "
                                f"(current={ind['current_value']:.2f} {unit}, avg={ind['historical_avg']:.2f} {unit}, "
                                f"rate=+{ind['rate_of_change_per_min']:.3f} {unit}/min vs normal max {normal_max:.2f} {unit})."
                            ),
                        )
                    )

        # 2. Increasing vibration over time
        if "vibration" in indicators and "vibration" in sensor_config:
            ind = indicators["vibration"]
            cfg = sensor_config["vibration"]
            normal_max = float(cfg["normal_max"])
            unit = cfg.get("unit", "mm/s")
            vib_findings = [f for f in findings if f.sensor_name == "vibration"]
            if (
                ind["rate_of_change_per_min"] >= p_cfg.vibration_rising_slope_per_min
                and ind["max_value"] > normal_max * 0.85
            ) or (ind["current_value"] > normal_max and len(vib_findings) >= 1):
                sev = "critical" if ind["current_value"] >= float(cfg.get("critical_high", normal_max + 4)) else (
                    "high" if ind["current_value"] >= float(cfg.get("warning_high", normal_max + 1.5)) else "medium"
                )
                patterns.append(
                    PatternCandidate(
                        pattern_type="increasing_vibration_trend",
                        severity_signal=sev,
                        affected_sensors=["vibration"],
                        evidence={
                            "current_value": ind["current_value"],
                            "historical_avg": ind["historical_avg"],
                            "rate_of_change_per_min": ind["rate_of_change_per_min"],
                            "normal_max": normal_max,
                            "unit": unit,
                            "related_findings": len(vib_findings),
                        },
                        explanation=(
                            f"{machine_name} ({machine_id}) exhibits elevated/increasing vibration "
                            f"(current={ind['current_value']:.2f} {unit}, avg={ind['historical_avg']:.2f} {unit}, "
                            f"rate={ind['rate_of_change_per_min']:+.3f} {unit}/min)."
                        ),
                    )
                )

        # 3. Repeated hydraulic pressure drops
        if "hydraulic_pressure" in indicators and "hydraulic_pressure" in sensor_config:
            ind = indicators["hydraulic_pressure"]
            cfg = sensor_config["hydraulic_pressure"]
            normal_min = float(cfg["normal_min"])
            unit = cfg.get("unit", "bar")
            pressure_findings = [
                f for f in findings if f.anomaly_type == "low_hydraulic_pressure" or f.sensor_name == "hydraulic_pressure"
            ]
            if (
                ind["rate_of_change_per_min"] <= p_cfg.pressure_falling_slope_per_min
                or len(pressure_findings) >= p_cfg.repeated_anomaly_min_count
                or (ind["current_value"] < normal_min and ind["min_value"] < normal_min)
            ):
                sev = "critical" if ind["current_value"] <= float(cfg.get("critical_low", normal_min - 40)) else (
                    "high" if len(pressure_findings) >= 2 or ind["current_value"] <= float(cfg.get("warning_low", normal_min - 20)) else "medium"
                )
                patterns.append(
                    PatternCandidate(
                        pattern_type="repeated_hydraulic_pressure_drops",
                        severity_signal=sev,
                        affected_sensors=["hydraulic_pressure"],
                        evidence={
                            "current_value": ind["current_value"],
                            "min_value": ind["min_value"],
                            "historical_avg": ind["historical_avg"],
                            "rate_of_change_per_min": ind["rate_of_change_per_min"],
                            "normal_min": normal_min,
                            "unit": unit,
                            "anomaly_count": len(pressure_findings),
                        },
                        explanation=(
                            f"{machine_name} ({machine_id}) shows declining/low hydraulic pressure "
                            f"(current={ind['current_value']:.2f} {unit}, min={ind['min_value']:.2f} {unit}, "
                            f"rate={ind['rate_of_change_per_min']:+.3f} {unit}/min, anomalies={len(pressure_findings)})."
                        ),
                    )
                )

        # 4. Repeated motor overload
        if "motor_load" in indicators and "motor_load" in sensor_config:
            ind = indicators["motor_load"]
            cfg = sensor_config["motor_load"]
            normal_max = float(cfg["normal_max"])
            unit = cfg.get("unit", "%")
            load_findings = [f for f in findings if f.anomaly_type == "excessive_motor_load"]
            if (
                len(load_findings) >= p_cfg.repeated_anomaly_min_count
                or ind["historical_avg"] >= normal_max * p_cfg.motor_load_high_avg_ratio
                or (ind["current_value"] > normal_max and len(load_findings) >= 1)
            ):
                sev = "critical" if ind["current_value"] >= float(cfg.get("critical_high", normal_max + 20)) else (
                    "high" if len(load_findings) >= 2 or ind["current_value"] >= float(cfg.get("warning_high", normal_max + 10)) else "medium"
                )
                patterns.append(
                    PatternCandidate(
                        pattern_type="repeated_motor_overload",
                        severity_signal=sev,
                        affected_sensors=["motor_load"],
                        evidence={
                            "current_value": ind["current_value"],
                            "historical_avg": ind["historical_avg"],
                            "max_value": ind["max_value"],
                            "normal_max": normal_max,
                            "unit": unit,
                            "anomaly_count": len(load_findings),
                        },
                        explanation=(
                            f"{machine_name} ({machine_id}) shows sustained or repeated motor overload "
                            f"(current={ind['current_value']:.2f} {unit}, avg={ind['historical_avg']:.2f} {unit}, "
                            f"max={ind['max_value']:.2f} {unit}, anomalies={len(load_findings)})."
                        ),
                    )
                )

        # 5. Unstable conveyor speed
        if "conveyor_speed" in indicators and "conveyor_speed" in sensor_config:
            ind = indicators["conveyor_speed"]
            cfg = sensor_config["conveyor_speed"]
            unit = cfg.get("unit", "m/min")
            speed_findings = [f for f in findings if f.anomaly_type == "abnormal_conveyor_speed"]
            cv = ind["std_dev"] / max(abs(ind["historical_avg"]), 1.0)
            if (
                ind["std_dev"] >= p_cfg.conveyor_speed_std_threshold
                or cv >= p_cfg.conveyor_speed_cv_threshold
                or len(speed_findings) >= p_cfg.repeated_anomaly_min_count
            ):
                sev = "high" if len(speed_findings) >= 2 or ind["std_dev"] >= p_cfg.conveyor_speed_std_threshold * 1.8 else "medium"
                patterns.append(
                    PatternCandidate(
                        pattern_type="unstable_conveyor_speed",
                        severity_signal=sev,
                        affected_sensors=["conveyor_speed"],
                        evidence={
                            "current_value": ind["current_value"],
                            "min_value": ind["min_value"],
                            "max_value": ind["max_value"],
                            "std_dev": ind["std_dev"],
                            "unit": unit,
                            "anomaly_count": len(speed_findings),
                        },
                        explanation=(
                            f"{machine_name} ({machine_id}) exhibits unstable conveyor speed "
                            f"(range {ind['min_value']:.2f}-{ind['max_value']:.2f} {unit}, "
                            f"std_dev={ind['std_dev']:.2f} {unit}, anomalies={len(speed_findings)})."
                        ),
                    )
                )

        # 6. Recurring machine shutdowns
        shutdown_findings = [f for f in findings if f.anomaly_type == "unexpected_shutdown"]
        shutdown_samples = sum(1 for st in readings_statuses if st.lower() in ("offline", "breakdown"))
        if len(shutdown_findings) >= p_cfg.repeated_shutdown_min_count or shutdown_samples >= 2:
            patterns.append(
                PatternCandidate(
                    pattern_type="recurring_machine_shutdowns",
                    severity_signal="critical",
                    affected_sensors=["operating_status"],
                    evidence={
                        "shutdown_findings": len(shutdown_findings),
                        "shutdown_samples": shutdown_samples,
                    },
                    explanation=(
                        f"{machine_name} ({machine_id}) recorded recurring shutdown/breakdown states "
                        f"({len(shutdown_findings)} shutdown findings, {shutdown_samples} offline/breakdown samples)."
                    ),
                )
            )

        # 7. Compound hydraulic + thermal correlation
        pattern_types = {p.pattern_type for p in patterns}
        if (
            "repeated_hydraulic_pressure_drops" in pattern_types
            and "gradual_temperature_increase" in pattern_types
        ):
            patterns.append(
                PatternCandidate(
                    pattern_type="hydraulic_thermal_degradation",
                    severity_signal="critical",
                    affected_sensors=["hydraulic_pressure", "temperature"],
                    evidence={
                        "hydraulic_pressure": indicators.get("hydraulic_pressure", {}),
                        "temperature": indicators.get("temperature", {}),
                    },
                    explanation=(
                        f"{machine_name} ({machine_id}) shows declining hydraulic pressure "
                        f"({indicators['hydraulic_pressure']['current_value']:.2f} bar) combined with rising "
                        f"temperature ({indicators['temperature']['current_value']:.2f} C), indicating "
                        f"elevated risk of hydraulic system failure."
                    ),
                )
            )

        return patterns

    def calculate_predictive_risk(
        self,
        machine_id: str,
        machine_name: str,
        operating_status: str,
        indicators: Dict[str, Dict[str, Any]],
        sensor_config: Dict[str, Dict[str, Any]],
        findings: List[MonitoringFinding],
        patterns: List[PatternCandidate],
        abnormal_duration_minutes: float,
    ) -> Tuple[float, str, str, Dict[str, float]]:
        """Transparent weighted risk scoring (0..100), explicitly non-ML deterministic."""
        w = self._config.weights

        # 1. Current sensor deviations (0 .. 30)
        max_excursion_pts = 0.0
        for sname, cfg in sensor_config.items():
            if sname not in indicators:
                continue
            val = float(indicators[sname]["current_value"])
            nmin = float(cfg["normal_min"])
            nmax = float(cfg["normal_max"])
            span = max(nmax - nmin, 1.0)
            if val > nmax:
                ratio = min((val - nmax) / (span * 0.8), 1.0)
                max_excursion_pts = max(max_excursion_pts, ratio * w.max_current_deviation_score)
            elif val < nmin:
                ratio = min((nmin - val) / (span * 0.8), 1.0)
                max_excursion_pts = max(max_excursion_pts, ratio * w.max_current_deviation_score)

        active_sevs = [f.severity for f in findings if f.status == "active"]
        if "critical" in active_sevs:
            max_excursion_pts = max(max_excursion_pts, w.max_current_deviation_score * 0.9)
        elif "high" in active_sevs:
            max_excursion_pts = max(max_excursion_pts, w.max_current_deviation_score * 0.65)
        elif "warning" in active_sevs:
            max_excursion_pts = max(max_excursion_pts, w.max_current_deviation_score * 0.35)

        # 2. Historical trends & patterns (0 .. 25)
        trend_pts = 0.0
        for p in patterns:
            if p.severity_signal == "critical":
                trend_pts += 12.0
            elif p.severity_signal == "high":
                trend_pts += 8.0
            else:
                trend_pts += 5.0
        trend_pts = min(trend_pts, w.max_historical_trend_score)

        # 3. Repeated anomaly frequency (0 .. 20)
        total_occurrences = sum(max(f.occurrence_count, 1) for f in findings)
        freq_pts = min(
            (len(findings) * 4.5) + max(total_occurrences - len(findings), 0) * 1.0,
            w.max_anomaly_frequency_score,
        )

        # 4. Duration of abnormal conditions (0 .. 15)
        duration_pts = min((abnormal_duration_minutes / 30.0) * w.max_abnormal_duration_score, w.max_abnormal_duration_score)

        # 5. Machine operating state (0 .. 10)
        st = operating_status.lower()
        if st in ("breakdown", "offline"):
            state_pts = w.max_operating_state_score
        elif st == "critical":
            state_pts = w.max_operating_state_score * 0.85
        elif st == "warning":
            state_pts = w.max_operating_state_score * 0.5
        elif st == "idle":
            state_pts = w.max_operating_state_score * 0.1
        else:
            state_pts = 0.0

        breakdown = {
            "current_deviation": round(max_excursion_pts, 2),
            "historical_trend": round(trend_pts, 2),
            "anomaly_frequency": round(freq_pts, 2),
            "abnormal_duration": round(duration_pts, 2),
            "operating_state": round(state_pts, 2),
        }
        total_score = round(min(100.0, max(0.0, sum(breakdown.values()))), 2)

        if total_score >= w.critical_threshold:
            risk_level = "critical"
        elif total_score >= w.high_threshold:
            risk_level = "high"
        elif total_score >= w.medium_threshold:
            risk_level = "medium"
        else:
            risk_level = "low"

        failure_category = self._infer_failure_category(
            operating_status=st,
            patterns=patterns,
            findings=findings,
            risk_level=risk_level,
        )

        return total_score, risk_level, failure_category, breakdown

    def _infer_failure_category(
        self,
        operating_status: str,
        patterns: List[PatternCandidate],
        findings: List[MonitoringFinding],
        risk_level: str,
    ) -> str:
        pattern_types = {p.pattern_type for p in patterns}
        anomaly_types = {f.anomaly_type for f in findings if f.status == "active"} | {
            f.anomaly_type for f in findings
        }

        if (
            "hydraulic_thermal_degradation" in pattern_types
            or "repeated_hydraulic_pressure_drops" in pattern_types
            or "low_hydraulic_pressure" in anomaly_types
        ):
            return "hydraulic_system_failure"
        if (
            "recurring_machine_shutdowns" in pattern_types
            or operating_status in ("breakdown", "offline")
            or "unexpected_shutdown" in anomaly_types
        ):
            return "critical_system_breakdown"
        if (
            "gradual_temperature_increase" in pattern_types
            or "high_temperature" in anomaly_types
        ):
            return "thermal_overload_or_cooling_failure"
        if (
            "increasing_vibration_trend" in pattern_types
            or "excessive_vibration" in anomaly_types
        ):
            return "bearing_or_mechanical_imbalance"
        if (
            "repeated_motor_overload" in pattern_types
            or "excessive_motor_load" in anomaly_types
        ):
            return "motor_drive_overload"
        if (
            "unstable_conveyor_speed" in pattern_types
            or "abnormal_conveyor_speed" in anomaly_types
        ):
            return "conveyor_drive_instability"
        if risk_level == "low":
            return "nominal_operation"
        return "general_equipment_degradation"

    async def analyze_machine(
        self,
        machine_id: str,
        window_minutes: Optional[int] = None,
        source_finding_id: Optional[UUID] = None,
        source_message_id: Optional[UUID] = None,
        consumed_message_id: Optional[UUID] = None,
        force: bool = False,
    ) -> Tuple[PredictiveAssessment, bool]:
        """Analyze historical sensor data & findings for a machine, persist assessment, and publish."""
        w_min = window_minutes or self._config.windows.default_analysis_window_minutes
        broadcast_items: List[Tuple[str, Dict[str, Any]]] = []

        async with self._process_lock:
            now = _utcnow()
            async with self._session_factory() as session:
                async with session.begin():
                    machine = await session.get(FactoryMachine, machine_id)
                    if machine is None:
                        raise NotFoundError(
                            "MACHINE_NOT_FOUND",
                            f"Machine '{machine_id}' not found.",
                            {"machine_id": machine_id},
                        )

                    long_cutoff = now - timedelta(minutes=self._config.windows.long_window_minutes)
                    analysis_cutoff = now - timedelta(minutes=w_min)
                    short_cutoff = now - timedelta(minutes=self._config.windows.short_window_minutes)

                    all_readings = (
                        await session.execute(
                            select(SensorReading)
                            .where(
                                SensorReading.machine_id == machine_id,
                                SensorReading.timestamp >= long_cutoff,
                            )
                            .order_by(SensorReading.timestamp)
                        )
                    ).scalars().all()

                    window_readings = [
                        r for r in all_readings if _ensure_utc(r.timestamp) >= analysis_cutoff
                    ]
                    short_count = sum(
                        1 for r in all_readings if _ensure_utc(r.timestamp) >= short_cutoff
                    )

                    findings = (
                        await session.execute(
                            select(MonitoringFinding)
                            .where(
                                MonitoringFinding.machine_id == machine_id,
                                MonitoringFinding.detection_timestamp >= long_cutoff,
                            )
                            .order_by(desc(MonitoringFinding.detection_timestamp))
                        )
                    ).scalars().all()

                    readings_pairs = [(r.timestamp, r.readings or {}) for r in window_readings]
                    readings_statuses = [r.operating_status for r in window_readings]

                    indicators, sufficiency = self.compute_sensor_indicators(
                        readings_asc=readings_pairs,
                        sensor_config=machine.sensor_config or {},
                        latest_readings=machine.latest_readings or {},
                    )

                    # Abnormal condition duration across active/recent findings
                    abnormal_duration_min = 0.0
                    for f in findings:
                        end_dt = _ensure_utc(f.resolved_at) if f.resolved_at else now
                        start_dt = _ensure_utc(f.detection_timestamp)
                        abnormal_duration_min += max((end_dt - start_dt).total_seconds() / 60.0, 0.25)

                    patterns = self.detect_failure_patterns(
                        machine_id=machine.id,
                        machine_name=machine.name,
                        indicators=indicators,
                        sensor_config=machine.sensor_config or {},
                        findings=list(findings),
                        readings_statuses=readings_statuses,
                    )

                    risk_score, risk_level, failure_category, breakdown = (
                        self.calculate_predictive_risk(
                            machine_id=machine.id,
                            machine_name=machine.name,
                            operating_status=machine.operating_status,
                            indicators=indicators,
                            sensor_config=machine.sensor_config or {},
                            findings=list(findings),
                            patterns=patterns,
                            abnormal_duration_minutes=abnormal_duration_min,
                        )
                    )

                    latest_reading_ts = (
                        _ensure_utc(all_readings[-1].timestamp).isoformat()
                        if all_readings
                        else "none"
                    )
                    fingerprint_payload = {
                        "machine_id": machine.id,
                        "operating_status": machine.operating_status,
                        "latest_readings": {
                            k: round(float(v), 1)
                            for k, v in sorted((machine.latest_readings or {}).items())
                        },
                        "findings": [
                            (str(f.id), f.status, f.severity, f.occurrence_count)
                            for f in findings[:20]
                        ],
                        "patterns": sorted(p.pattern_type for p in patterns),
                        "risk_level": risk_level,
                        "latest_reading_ts": latest_reading_ts,
                    }
                    fingerprint = hashlib.sha256(
                        json.dumps(fingerprint_payload, sort_keys=True).encode("utf-8")
                    ).hexdigest()

                    # Duplicate assessment prevention
                    latest_assessment = (
                        await session.execute(
                            select(PredictiveAssessment)
                            .options(
                                selectinload(PredictiveAssessment.patterns),
                                selectinload(PredictiveAssessment.recommendations),
                            )
                            .where(PredictiveAssessment.machine_id == machine_id)
                            .order_by(desc(PredictiveAssessment.prediction_timestamp))
                            .limit(1)
                        )
                    ).scalar_one_or_none()

                    if latest_assessment is not None and not force:
                        score_diff = abs(latest_assessment.failure_risk_score - risk_score)
                        if (
                            latest_assessment.input_fingerprint == fingerprint
                            or (
                                score_diff < self._config.weights.material_score_delta
                                and latest_assessment.risk_level == risk_level
                                and latest_assessment.potential_failure_category == failure_category
                                and len(findings) == len(latest_assessment.contributing_anomalies)
                            )
                        ):
                            if consumed_message_id is not None:
                                await self._mark_consumed_message(session, consumed_message_id, now)
                            return latest_assessment, False

                    template = self._config.category_templates.get(
                        failure_category,
                        self._config.category_templates["nominal_operation"],
                    )
                    recommended_action = template.maintenance_action
                    urgency = template.urgency_by_risk.get(risk_level, "within_24_hours")
                    priority = self._config.risk_to_priority.get(risk_level, "medium")

                    explanation = self._build_assessment_explanation(
                        machine_id=machine.id,
                        machine_name=machine.name,
                        risk_score=risk_score,
                        risk_level=risk_level,
                        failure_category=failure_category,
                        patterns=patterns,
                        findings=list(findings),
                        indicators=indicators,
                        sufficiency=sufficiency,
                    )

                    evidence_payload = {
                        "sensor_indicators": indicators,
                        "window_coverage": {
                            "15m_samples": short_count,
                            f"{w_min}m_samples": len(window_readings),
                            "24h_samples": len(all_readings),
                        },
                        "abnormal_duration_minutes": round(abnormal_duration_min, 2),
                    }
                    contributing_list = [
                        {
                            "anomaly_id": str(f.id),
                            "anomaly_type": f.anomaly_type,
                            "sensor_name": f.sensor_name,
                            "severity": f.severity,
                            "status": f.status,
                            "occurrence_count": f.occurrence_count,
                        }
                        for f in findings
                    ]

                    assessment = PredictiveAssessment(
                        id=uuid4(),
                        machine_id=machine.id,
                        machine_name=machine.name,
                        failure_risk_score=risk_score,
                        risk_level=risk_level,
                        potential_failure_category=failure_category,
                        scoring_methodology="deterministic_weighted_risk_model",
                        data_sufficiency=sufficiency,
                        analysis_window_minutes=w_min,
                        supporting_sensor_evidence=evidence_payload,
                        contributing_anomalies=contributing_list,
                        score_breakdown=breakdown,
                        explanation=explanation,
                        recommended_action=recommended_action,
                        input_fingerprint=fingerprint,
                        source_finding_id=source_finding_id,
                        source_message_id=source_message_id,
                        prediction_timestamp=now,
                    )
                    session.add(assessment)
                    await session.flush()

                    pattern_models: List[FailurePattern] = []
                    for pat in patterns:
                        pm = FailurePattern(
                            id=uuid4(),
                            assessment_id=assessment.id,
                            machine_id=machine.id,
                            pattern_type=pat.pattern_type,
                            severity_signal=pat.severity_signal,
                            affected_sensors=pat.affected_sensors,
                            evidence=pat.evidence,
                            explanation=pat.explanation,
                            detected_at=now,
                        )
                        session.add(pm)
                        pattern_models.append(pm)

                    rec = MaintenanceRecommendation(
                        id=uuid4(),
                        assessment_id=assessment.id,
                        machine_id=machine.id,
                        potential_failure=failure_category,
                        risk_level=risk_level,
                        evidence={
                            "failure_risk_score": risk_score,
                            "score_breakdown": breakdown,
                            "patterns": [p.pattern_type for p in patterns],
                            "contributing_anomaly_count": len(contributing_list),
                        },
                        recommended_maintenance_action=recommended_action,
                        priority=priority,
                        suggested_inspection_urgency=urgency,
                        reason=explanation,
                        status="pending_decision",
                        created_at=now,
                    )
                    session.add(rec)
                    await session.flush()

                    # Publish structured message to Decision-Making Agent (never marked processed!)
                    out_msg = AgentMessage(
                        message_id=uuid4(),
                        sender_agent=self._config.agent_name,
                        receiver_agent=self._config.downstream_agent,
                        message_type="predictive_risk_assessed",
                        machine_id=machine.id,
                        finding_id=source_finding_id,
                        timestamp=now,
                        priority=self._config.risk_to_message_priority.get(risk_level, "medium"),
                        payload={
                            "assessment_id": str(assessment.id),
                            "recommendation_id": str(rec.id),
                            "machine_id": machine.id,
                            "machine_name": machine.name,
                            "failure_risk_score": risk_score,
                            "risk_level": risk_level,
                            "potential_failure_category": failure_category,
                            "scoring_methodology": "deterministic_weighted_risk_model",
                            "recommended_maintenance_action": recommended_action,
                            "suggested_inspection_urgency": urgency,
                            "detected_patterns": [p.pattern_type for p in patterns],
                            "explanation": explanation,
                        },
                        status="published",
                    )
                    session.add(out_msg)

                    if consumed_message_id is not None:
                        await self._mark_consumed_message(session, consumed_message_id, now)

                    state = await session.get(PredictiveAgentState, 1)
                    if state is None:
                        state = PredictiveAgentState(
                            id=1,
                            is_running=self.is_running,
                            messages_consumed=1 if consumed_message_id else 0,
                            assessments_generated=1,
                            recommendations_generated=1,
                            messages_published=1,
                            last_processed_at=now,
                            updated_at=now,
                        )
                        session.add(state)
                    else:
                        if consumed_message_id:
                            state.messages_consumed += 1
                        state.assessments_generated += 1
                        state.recommendations_generated += 1
                        state.messages_published += 1
                        state.last_processed_at = now
                        state.updated_at = now

                    # Reload relationships cleanly for return
                    loaded = (
                        await session.execute(
                            select(PredictiveAssessment)
                            .options(
                                selectinload(PredictiveAssessment.patterns),
                                selectinload(PredictiveAssessment.recommendations),
                            )
                            .where(PredictiveAssessment.id == assessment.id)
                        )
                    ).scalar_one()

                    broadcast_items.append(
                        ("predictive_assessment", self._serialize_assessment(loaded))
                    )
                    broadcast_items.append(("agent_message", self._serialize_message(out_msg)))

        for ev_type, payload in broadcast_items:
            await self._ws_manager.broadcast(ev_type, payload)
            if ev_type == "agent_message":
                for callback in list(self._message_subscribers):
                    try:
                        await callback(payload)
                    except Exception as exc:
                        logger.exception("Error notifying message subscriber %s: %s", callback, exc)

        return loaded, True

    async def explain_risk_with_ai(
        self,
        assessment: PredictiveAssessment,
    ) -> Optional[Dict[str, Any]]:
        """Optional advisory synthesis of predictive risk patterns via NVIDIA Nemotron."""
        if self._nemotron is None or not self._nemotron.client.settings.nvidia_ai_enabled:
            return None
        ctx = FactoryReasoningContext(
            machine_id=assessment.machine_id,
            machine_name=assessment.machine_name,
            sensor_readings=assessment.supporting_sensor_evidence.get("sensor_indicators", {}),
            monitoring_findings=assessment.contributing_anomalies,
            predictive_assessments=[
                {
                    "assessment_id": str(assessment.id),
                    "failure_risk_score": assessment.failure_risk_score,
                    "risk_level": assessment.risk_level,
                    "potential_failure_category": assessment.potential_failure_category,
                    "explanation": assessment.explanation,
                }
            ],
            focus_question="Explain the observed historical risk trends and potential failure modes.",
        )
        out = await self._nemotron.reason(ctx, allow_fallback=True)
        return out.model_dump(mode="json")

    async def _mark_consumed_message(
        self,
        session: AsyncSession,
        consumed_message_id: UUID,
        now: datetime,
    ) -> None:
        db_msg = await session.get(AgentMessage, consumed_message_id)
        if db_msg is not None and db_msg.status == "published":
            db_msg.status = "acknowledged"
        state = await session.get(PredictiveAgentState, 1)
        if state is not None and state.last_processed_at is None:
            state.last_processed_at = now

    def _build_assessment_explanation(
        self,
        machine_id: str,
        machine_name: str,
        risk_score: float,
        risk_level: str,
        failure_category: str,
        patterns: List[PatternCandidate],
        findings: List[MonitoringFinding],
        indicators: Dict[str, Dict[str, Any]],
        sufficiency: str,
    ) -> str:
        if patterns:
            pattern_summary = " ".join(p.explanation for p in patterns[:2])
        elif findings:
            latest = findings[0]
            pattern_summary = (
                f"Active/recent anomaly '{latest.anomaly_type}' on {latest.sensor_name} "
                f"(observed={latest.observed_value}, severity={latest.severity})."
            )
        else:
            sensor_bits = ", ".join(
                f"{k}={v['current_value']} {v['unit']} ({v['recent_trend']})"
                for k, v in sorted(indicators.items())
            )
            pattern_summary = f"Observed telemetry ({sensor_bits}) remains within normal limits."

        sufficiency_note = (
            " Note: limited historical samples available; score relies primarily on current state."
            if sufficiency != "sufficient"
            else ""
        )
        return (
            f"{machine_name} ({machine_id}) assessed at {risk_level.upper()} risk "
            f"(score {risk_score:.2f}/100, category: {failure_category}) using deterministic weighted rules. "
            f"{pattern_summary}{sufficiency_note}"
        )

    async def get_status(self) -> Dict[str, Any]:
        """Return operational status and counters for the Predictive Intelligence Agent."""
        async with self._session_factory() as session:
            state = await session.get(PredictiveAgentState, 1)
            if state is None:
                return {
                    "is_running": self.is_running,
                    "started_at": None,
                    "stopped_at": None,
                    "last_processed_at": None,
                    "messages_consumed": 0,
                    "assessments_generated": 0,
                    "recommendations_generated": 0,
                    "messages_published": 0,
                    "queue_depth": self._queue.qsize(),
                }
            return {
                "is_running": state.is_running and self.is_running,
                "started_at": state.started_at,
                "stopped_at": state.stopped_at,
                "last_processed_at": state.last_processed_at,
                "messages_consumed": state.messages_consumed,
                "assessments_generated": state.assessments_generated,
                "recommendations_generated": state.recommendations_generated,
                "messages_published": state.messages_published,
                "queue_depth": self._queue.qsize(),
            }

    async def get_statistics(self) -> Dict[str, Any]:
        """Return aggregated assessment, pattern, recommendation, and message statistics."""
        async with self._session_factory() as session:
            total_assessments = (
                await session.execute(select(func.count(PredictiveAssessment.id)))
            ).scalar_one()
            total_patterns = (
                await session.execute(select(func.count(FailurePattern.id)))
            ).scalar_one()
            total_recs = (
                await session.execute(select(func.count(MaintenanceRecommendation.id)))
            ).scalar_one()

            risk_rows = (
                await session.execute(
                    select(
                        PredictiveAssessment.risk_level,
                        func.count(PredictiveAssessment.id),
                    ).group_by(PredictiveAssessment.risk_level)
                )
            ).all()
            cat_rows = (
                await session.execute(
                    select(
                        PredictiveAssessment.potential_failure_category,
                        func.count(PredictiveAssessment.id),
                    ).group_by(PredictiveAssessment.potential_failure_category)
                )
            ).all()
            machine_rows = (
                await session.execute(
                    select(
                        PredictiveAssessment.machine_id,
                        func.count(PredictiveAssessment.id),
                    ).group_by(PredictiveAssessment.machine_id)
                )
            ).all()
            state = await session.get(PredictiveAgentState, 1)

            return {
                "total_assessments": total_assessments,
                "total_patterns_detected": total_patterns,
                "total_recommendations": total_recs,
                "by_risk_level": {r: c for r, c in risk_rows},
                "by_failure_category": {cat: c for cat, c in cat_rows},
                "by_machine": {mid: c for mid, c in machine_rows},
                "messages_consumed": state.messages_consumed if state else 0,
                "messages_published": state.messages_published if state else 0,
            }

    @staticmethod
    def _serialize_assessment(assessment: PredictiveAssessment) -> Dict[str, Any]:
        return {
            "assessment_id": str(assessment.id),
            "machine_id": assessment.machine_id,
            "machine_name": assessment.machine_name,
            "failure_risk_score": assessment.failure_risk_score,
            "risk_level": assessment.risk_level,
            "potential_failure_category": assessment.potential_failure_category,
            "scoring_methodology": assessment.scoring_methodology,
            "data_sufficiency": assessment.data_sufficiency,
            "score_breakdown": assessment.score_breakdown,
            "explanation": assessment.explanation,
            "recommended_action": assessment.recommended_action,
            "prediction_timestamp": assessment.prediction_timestamp.isoformat(),
            "patterns": [p.pattern_type for p in (assessment.patterns or [])],
            "recommendations": [
                {
                    "recommendation_id": str(r.id),
                    "priority": r.priority,
                    "suggested_inspection_urgency": r.suggested_inspection_urgency,
                }
                for r in (assessment.recommendations or [])
            ],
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
