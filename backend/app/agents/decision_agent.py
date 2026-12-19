"""Phase 5 Decision-Making Agent: multi-agent correlation, business rules A-F, and HIL preparation."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.agents.decision_config import DecisionAgentConfig
from app.agents.monitoring_agent import MonitoringAgent
from app.agents.predictive_agent import PredictiveIntelligenceAgent
from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import ConflictError, NotFoundError
from app.models.decision import (
    ApprovalRecord,
    DecisionAgentState,
    DecisionEvidence,
    DecisionHistory,
    OperationalDecision,
    RuleEvaluationResult,
)
from app.models.factory import FactoryMachine
from app.models.monitoring import AgentMessage, MonitoringFinding
from app.models.predictive import MaintenanceRecommendation, PredictiveAssessment
from app.nvidia.nemotron_service import FactoryReasoningContext, NemotronReasoningService
from app.services.rag.rag_service import FactoryKnowledgeRagService

logger = logging.getLogger(__name__)

_PRIORITY_ORDER = ["low", "medium", "high", "critical"]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _max_priority(p1: str, p2: str) -> str:
    idx1 = _PRIORITY_ORDER.index(p1) if p1 in _PRIORITY_ORDER else 0
    idx2 = _PRIORITY_ORDER.index(p2) if p2 in _PRIORITY_ORDER else 0
    return _PRIORITY_ORDER[max(idx1, idx2)]


def _bump_priority(p: str) -> str:
    idx = _PRIORITY_ORDER.index(p) if p in _PRIORITY_ORDER else 0
    return _PRIORITY_ORDER[min(idx + 1, len(_PRIORITY_ORDER) - 1)]


@dataclass(frozen=True)
class RuleEvalCandidate:
    """Result of evaluating one configurable business rule."""

    rule_id: str
    rule_name: str
    matched: bool
    priority_impact: str
    requires_human_approval: bool
    rationale: str


class DecisionMakingAgent:
    """Independent event-driven Decision-Making Agent."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        ws_manager: FactoryWebSocketManager,
        monitoring_agent: Optional[MonitoringAgent] = None,
        predictive_agent: Optional[PredictiveIntelligenceAgent] = None,
        config: Optional[DecisionAgentConfig] = None,
        nemotron_service: Optional[NemotronReasoningService] = None,
        rag_service: Optional[FactoryKnowledgeRagService] = None,
    ) -> None:
        self._session_factory = session_factory
        self._ws_manager = ws_manager
        self._monitoring_agent = monitoring_agent
        self._predictive_agent = predictive_agent
        self._config = config or DecisionAgentConfig()
        self._nemotron = nemotron_service
        self._rag = rag_service

        self._lifecycle_lock = asyncio.Lock()
        self._process_lock = asyncio.Lock()
        self._queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        # Per-machine recent correlated upstream messages
        self._correlated_messages: Dict[str, List[Dict[str, Any]]] = {}
        self._message_subscribers: List[Callable[[Dict[str, Any]], Awaitable[None]]] = []

    def subscribe_messages(
        self, callback: Callable[[Dict[str, Any]], Awaitable[None]]
    ) -> None:
        """Register an async listener notified when Decision Agent publishes an AgentMessage."""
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
    def config(self) -> DecisionAgentConfig:
        return self._config

    async def initialize(self) -> None:
        """Ensure singleton DecisionAgentState row exists cleanly in DB."""
        async with self._session_factory() as session:
            async with session.begin():
                state = await session.get(DecisionAgentState, 1)
                now = _utcnow()
                if state is None:
                    session.add(
                        DecisionAgentState(
                            id=1,
                            is_running=False,
                            updated_at=now,
                        )
                    )
                elif state.is_running:
                    state.is_running = False
                    state.stopped_at = now
                    state.updated_at = now

    async def start(self) -> Dict[str, Any]:
        """Start event-driven consumption of Monitoring and Predictive Agent messages."""
        async with self._lifecycle_lock:
            if self.is_running:
                raise ConflictError(
                    "DECISION_AGENT_ALREADY_RUNNING",
                    "Decision-Making Agent is already running.",
                )

            now = _utcnow()
            pending_backlog: List[Dict[str, Any]] = []
            async with self._session_factory() as session:
                async with session.begin():
                    state = await session.get(DecisionAgentState, 1)
                    if state is None:
                        state = DecisionAgentState(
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
            if self._predictive_agent is not None:
                self._predictive_agent.subscribe_messages(self._enqueue_message)

            self._task = asyncio.create_task(self._consume_loop(), name="decision-agent-loop")
            logger.info(
                "Decision-Making Agent started (subscribed to Monitoring & Predictive; backlog=%d).",
                len(pending_backlog),
            )

        status_payload = await self.get_status()
        await self._ws_manager.broadcast(
            "decision_agent_status", self._serialize_status(status_payload)
        )
        return status_payload

    async def stop(self) -> Dict[str, Any]:
        """Stop Decision-Making Agent cleanly and unsubscribe from upstream agents."""
        async with self._lifecycle_lock:
            if self._monitoring_agent is not None:
                self._monitoring_agent.unsubscribe_messages(self._enqueue_message)
            if self._predictive_agent is not None:
                self._predictive_agent.unsubscribe_messages(self._enqueue_message)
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
                state = await session.get(DecisionAgentState, 1)
                if state is not None:
                    state.is_running = False
                    state.stopped_at = now
                    state.updated_at = now

        logger.info("Decision-Making Agent stopped.")
        status_payload = await self.get_status()
        await self._ws_manager.broadcast(
            "decision_agent_status", self._serialize_status(status_payload)
        )
        return status_payload

    async def _enqueue_message(self, message: Dict[str, Any]) -> None:
        """Accept events from Monitoring Agent and Predictive Intelligence Agent."""
        if not self.is_running:
            return
        sender = message.get("sender_agent")
        receiver = message.get("receiver_agent")
        is_from_monitoring = sender == self._config.monitoring_agent_name
        is_for_decision = receiver == self._config.agent_name
        if not (is_from_monitoring or is_for_decision):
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
        """Single background consumer task processing upstream agent messages."""
        try:
            while not self._stop_event.is_set():
                try:
                    msg = await asyncio.wait_for(self._queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue

                try:
                    await self.process_incoming_message(msg)
                except Exception as exc:
                    logger.exception("Error processing message in Decision Agent: %s", exc)
                finally:
                    self._queue.task_done()
        except asyncio.CancelledError:
            logger.debug("Decision-Making Agent consumer loop cancelled.")
            raise

    async def process_incoming_message(self, message: Dict[str, Any]) -> Optional[OperationalDecision]:
        """Correlate Monitoring/Predictive message by machine and evaluate operational decision."""
        machine_id = message.get("machine_id")
        if not machine_id:
            logger.warning("Decision Agent received message without machine_id: %s", message)
            return None

        sender = message.get("sender_agent", "")
        receiver = message.get("receiver_agent", "")
        msg_id_str = str(message.get("message_id", ""))

        # Record in correlation window (bounded last 10 per machine)
        corr = self._correlated_messages.setdefault(machine_id, [])
        if not any(str(m.get("message_id")) == msg_id_str and msg_id_str for m in corr):
            corr.append(
                {
                    "message_id": msg_id_str,
                    "sender_agent": sender,
                    "receiver_agent": receiver,
                    "message_type": message.get("message_type"),
                    "timestamp": message.get("timestamp"),
                    "priority": message.get("priority"),
                }
            )
            if len(corr) > 10:
                del corr[:-10]

        consumed_uuid: Optional[UUID] = None
        if receiver == self._config.agent_name and msg_id_str:
            try:
                consumed_uuid = UUID(msg_id_str)
            except ValueError:
                consumed_uuid = None

        try:
            decision, _created = await self.evaluate_machine_decision(
                machine_id=machine_id,
                incoming_sender=sender,
                consumed_message_id=consumed_uuid,
            )
            return decision
        except Exception as exc:
            if consumed_uuid is not None:
                async with self._session_factory() as session:
                    async with session.begin():
                        db_msg = await session.get(AgentMessage, consumed_uuid)
                        if db_msg is not None:
                            db_msg.status = "failed"
            logger.exception("Decision evaluation failed for message %s: %s", msg_id_str, exc)
            raise

    # ------------------------------------------------------------------
    # Pure Business Rules Engine & Priority Calculation
    # ------------------------------------------------------------------

    def evaluate_business_rules(
        self,
        machine: FactoryMachine,
        active_findings: List[MonitoringFinding],
        recent_findings: List[MonitoringFinding],
        latest_assessment: Optional[PredictiveAssessment],
    ) -> Tuple[List[RuleEvalCandidate], bool, Optional[Dict[str, Any]]]:
        """Evaluate configurable Rules A-F deterministically against real evidence."""
        t_cfg = self._config.thresholds
        rules_by_id = {r.rule_id: r for r in self._config.rules}
        results: List[RuleEvalCandidate] = []

        # Rule A — Critical temperature
        rule_a = rules_by_id["RULE_A_CRITICAL_TEMPERATURE"]
        crit_temp_findings = [
            f
            for f in active_findings
            if f.anomaly_type == "high_temperature" and f.severity == "critical"
        ]
        temp_cfg = (machine.sensor_config or {}).get("temperature") or (
            machine.sensor_config or {}
        ).get("motor_temperature")
        curr_temp = (machine.latest_readings or {}).get("temperature")
        if curr_temp is None:
            curr_temp = (machine.latest_readings or {}).get("motor_temperature")
        crit_temp_thresh = (
            float(temp_cfg["critical_high"])
            if temp_cfg and temp_cfg.get("critical_high") is not None
            else t_cfg.critical_temperature_fallback
        )
        matched_a = bool(crit_temp_findings) or (
            curr_temp is not None and float(curr_temp) >= crit_temp_thresh
        )
        results.append(
            RuleEvalCandidate(
                rule_id=rule_a.rule_id,
                rule_name=rule_a.rule_name,
                matched=matched_a and rule_a.enabled,
                priority_impact=rule_a.default_priority_impact if matched_a else "none",
                requires_human_approval=rule_a.requires_human_approval if matched_a else False,
                rationale=(
                    f"Critical thermal condition on {machine.id} "
                    f"(observed temp={curr_temp}, threshold={crit_temp_thresh}): recommend immediate machine stop/isolation pending human approval."
                    if matched_a
                    else "No critical temperature anomaly detected."
                ),
            )
        )

        # Rule B — High / critical vibration
        rule_b = rules_by_id["RULE_B_HIGH_VIBRATION"]
        vib_cfg = (machine.sensor_config or {}).get("vibration")
        curr_vib = (machine.latest_readings or {}).get("vibration")
        crit_vib_thresh = (
            float(vib_cfg["critical_high"])
            if vib_cfg and vib_cfg.get("critical_high") is not None
            else t_cfg.critical_vibration_fallback
        )
        crit_vib_findings = [
            f
            for f in active_findings
            if f.anomaly_type == "excessive_vibration" and f.severity == "critical"
        ]
        matched_b = bool(crit_vib_findings) or (
            curr_vib is not None and float(curr_vib) >= crit_vib_thresh
        )
        results.append(
            RuleEvalCandidate(
                rule_id=rule_b.rule_id,
                rule_name=rule_b.rule_name,
                matched=matched_b and rule_b.enabled,
                priority_impact=rule_b.default_priority_impact if matched_b else "none",
                requires_human_approval=rule_b.requires_human_approval if matched_b else False,
                rationale=(
                    f"Vibration on {machine.id} exceeded critical threshold "
                    f"(observed={curr_vib}, critical>={crit_vib_thresh}): inspect bearings, shaft alignment, and motor mounts."
                    if matched_b
                    else "Vibration within non-critical bounds."
                ),
            )
        )

        # Rule C — High predicted failure risk
        rule_c = rules_by_id["RULE_C_HIGH_PREDICTIVE_RISK"]
        matched_c = latest_assessment is not None and latest_assessment.risk_level in (
            "high",
            "critical",
        )
        results.append(
            RuleEvalCandidate(
                rule_id=rule_c.rule_id,
                rule_name=rule_c.rule_name,
                matched=matched_c and rule_c.enabled,
                priority_impact=(
                    "critical"
                    if latest_assessment and latest_assessment.risk_level == "critical"
                    else (rule_c.default_priority_impact if matched_c else "none")
                ),
                requires_human_approval=(
                    True
                    if (matched_c and latest_assessment and latest_assessment.risk_level == "critical")
                    else False
                ),
                rationale=(
                    f"Predictive Intelligence Agent reported {latest_assessment.risk_level.upper()} risk "
                    f"(score={latest_assessment.failure_risk_score:.2f}, category={latest_assessment.potential_failure_category}): "
                    f"schedule preventive maintenance prioritized by production impact."
                    if matched_c and latest_assessment
                    else "Predictive failure risk is below high threshold."
                ),
            )
        )

        # Rule D — Repeated anomalies
        rule_d = rules_by_id["RULE_D_REPEATED_ANOMALIES"]
        max_occ = max((f.occurrence_count for f in recent_findings), default=0)
        matched_d = (
            len(recent_findings) >= t_cfg.repeated_finding_count_threshold
            or max_occ >= t_cfg.repeated_occurrence_threshold
        )
        results.append(
            RuleEvalCandidate(
                rule_id=rule_d.rule_id,
                rule_name=rule_d.rule_name,
                matched=matched_d and rule_d.enabled,
                priority_impact=rule_d.default_priority_impact if matched_d else "none",
                requires_human_approval=False,
                rationale=(
                    f"Machine {machine.id} experienced repeated anomalies "
                    f"(findings={len(recent_findings)}, max_occurrences={max_occ}): escalate priority and conduct detailed inspection."
                    if matched_d
                    else "No repeated anomaly threshold reached."
                ),
            )
        )

        # Rule E — Offline / breakdown machine
        rule_e = rules_by_id["RULE_E_OFFLINE_MACHINE"]
        shutdown_findings = [
            f for f in active_findings if f.anomaly_type == "unexpected_shutdown"
        ]
        matched_e = (
            machine.operating_status.lower() in ("offline", "breakdown")
            or bool(shutdown_findings)
        )
        results.append(
            RuleEvalCandidate(
                rule_id=rule_e.rule_id,
                rule_name=rule_e.rule_name,
                matched=matched_e and rule_e.enabled,
                priority_impact=rule_e.default_priority_impact if matched_e else "none",
                requires_human_approval=rule_e.requires_human_approval if matched_e else False,
                rationale=(
                    f"Machine {machine.id} is in '{machine.operating_status}' state: "
                    f"flag potential production disruption and require human approval before restart/intervention."
                    if matched_e
                    else "Machine is online/operational."
                ),
            )
        )

        # Rule F — Conflicting agent findings
        rule_f = rules_by_id["RULE_F_CONFLICTING_FINDINGS"]
        has_conflict, conflict_details = self._detect_agent_conflict(
            machine=machine,
            active_findings=active_findings,
            latest_assessment=latest_assessment,
        )
        results.append(
            RuleEvalCandidate(
                rule_id=rule_f.rule_id,
                rule_name=rule_f.rule_name,
                matched=has_conflict and rule_f.enabled,
                priority_impact=rule_f.default_priority_impact if has_conflict else "none",
                requires_human_approval=rule_f.requires_human_approval if has_conflict else False,
                rationale=(
                    conflict_details["disagreement_reason"]
                    if has_conflict and conflict_details
                    else "Monitoring and Predictive findings are consistent."
                ),
            )
        )

        return results, has_conflict, conflict_details

    def _detect_agent_conflict(
        self,
        machine: FactoryMachine,
        active_findings: List[MonitoringFinding],
        latest_assessment: Optional[PredictiveAssessment],
    ) -> Tuple[bool, Optional[Dict[str, Any]]]:
        """Detect material disagreements between Monitoring Agent and Predictive Agent."""
        if latest_assessment is None:
            return False, None

        active_sevs = [f.severity for f in active_findings]
        has_high_or_crit_monitoring = any(s in ("high", "critical") for s in active_sevs)

        # Case 1: Monitoring flags high/critical anomaly while Predictive assesses low risk
        if has_high_or_crit_monitoring and latest_assessment.risk_level == "low":
            top_f = active_findings[0]
            return True, {
                "conflict_type": "severity_vs_risk_mismatch",
                "monitoring_summary": f"Active {top_f.severity} {top_f.anomaly_type} on {top_f.sensor_name}",
                "predictive_summary": (
                    f"Low risk ({latest_assessment.failure_risk_score:.2f}/100, "
                    f"{latest_assessment.potential_failure_category})"
                ),
                "disagreement_reason": (
                    f"Conflict detected: Monitoring Agent reports active {top_f.severity} "
                    f"{top_f.anomaly_type}, whereas Predictive Agent assessed LOW risk "
                    f"({latest_assessment.failure_risk_score:.2f}/100). Require human review."
                ),
            }

        # Case 2: Monitoring reports healthy/no active findings while Predictive assesses high/critical risk
        if (
            not active_findings
            and machine.health_status == "healthy"
            and latest_assessment.risk_level in ("high", "critical")
        ):
            return True, {
                "conflict_type": "healthy_monitoring_vs_high_predictive_risk",
                "monitoring_summary": "No active Monitoring anomalies; machine currently healthy",
                "predictive_summary": (
                    f"{latest_assessment.risk_level.upper()} risk ({latest_assessment.failure_risk_score:.2f}/100, "
                    f"{latest_assessment.potential_failure_category})"
                ),
                "disagreement_reason": (
                    f"Conflict detected: Monitoring Agent reports zero active anomalies and healthy status, "
                    f"whereas Predictive Agent assessed {latest_assessment.risk_level.upper()} risk "
                    f"({latest_assessment.failure_risk_score:.2f}/100). Require human review before disruptive action."
                ),
            }

        # Case 3: Active critical finding domain contradicts Predictive failure category
        domain_map = {
            "high_temperature": "thermal_overload_or_cooling_failure",
            "excessive_vibration": "bearing_or_mechanical_imbalance",
            "low_hydraulic_pressure": "hydraulic_system_failure",
            "excessive_motor_load": "motor_drive_overload",
            "abnormal_conveyor_speed": "conveyor_drive_instability",
            "unexpected_shutdown": "critical_system_breakdown",
        }
        expected_cats = {
            domain_map[f.anomaly_type]
            for f in active_findings
            if f.severity == "critical" and f.anomaly_type in domain_map
        }
        if (
            expected_cats
            and latest_assessment.potential_failure_category not in expected_cats
            and not (
                "low_hydraulic_pressure" in {f.anomaly_type for f in active_findings}
                and latest_assessment.potential_failure_category == "hydraulic_system_failure"
            )
            and latest_assessment.potential_failure_category != "nominal_operation"
        ):
            # Only flag category conflict if Monitoring's active critical sensor category is absent from Predictive's assessment
            pred_anoms = {
                a.get("anomaly_type") for a in (latest_assessment.contributing_anomalies or [])
            }
            if not any(f.anomaly_type in pred_anoms for f in active_findings if f.severity == "critical"):
                return True, {
                    "conflict_type": "failure_category_disagreement",
                    "monitoring_summary": f"Active critical findings: {[f.anomaly_type for f in active_findings]}",
                    "predictive_summary": (
                        f"Category {latest_assessment.potential_failure_category} "
                        f"(risk {latest_assessment.risk_level})"
                    ),
                    "disagreement_reason": (
                        f"Conflict detected: Monitoring Agent critical findings ({sorted(expected_cats)}) "
                        f"differ from Predictive Agent failure category '{latest_assessment.potential_failure_category}'. "
                        f"Deferring automatic decision to human review."
                    ),
                }

        return False, None

    def calculate_priority_score(
        self,
        machine: FactoryMachine,
        active_findings: List[MonitoringFinding],
        recent_findings: List[MonitoringFinding],
        latest_assessment: Optional[PredictiveAssessment],
        rule_evals: List[RuleEvalCandidate],
    ) -> Tuple[float, str, Dict[str, float]]:
        """Transparent weighted priority calculation (0..100), distinct from failure probability."""
        w = self._config.weights

        # 1. Anomaly severity (0..25)
        sevs = [f.severity for f in active_findings]
        if "critical" in sevs:
            sev_pts = w.max_anomaly_severity_score
        elif "high" in sevs:
            sev_pts = w.max_anomaly_severity_score * 0.68
        elif "warning" in sevs:
            sev_pts = w.max_anomaly_severity_score * 0.36
        else:
            sev_pts = 0.0

        # 2. Predictive risk (0..25)
        pred_risk = float(latest_assessment.failure_risk_score) if latest_assessment else 0.0
        pred_pts = (min(max(pred_risk, 0.0), 100.0) / 100.0) * w.max_predictive_risk_score

        # 3. Machine health score inversion (0..20)
        health_deficit = max(0.0, 100.0 - float(machine.health_score)) / 100.0
        health_pts = health_deficit * w.max_machine_health_score

        # 4. Repeated incidents (0..15)
        total_occ = sum(max(f.occurrence_count, 1) for f in recent_findings)
        rep_pts = min(
            (len(recent_findings) * 3.0) + max(total_occ - len(recent_findings), 0) * 1.0,
            w.max_repeated_incidents_score,
        )

        # 5. Potential production impact (0..15)
        impact_factor = self._config.machine_production_impact.get(machine.id, 0.8)
        st = machine.operating_status.lower()
        disruption_mult = (
            1.0
            if st in ("offline", "breakdown", "critical") or "critical" in sevs
            else (0.65 if st == "warning" or "high" in sevs else 0.25)
        )
        impact_pts = impact_factor * disruption_mult * w.max_production_impact_score

        breakdown = {
            "anomaly_severity": round(sev_pts, 2),
            "predictive_risk": round(pred_pts, 2),
            "machine_health": round(health_pts, 2),
            "repeated_incidents": round(rep_pts, 2),
            "production_impact": round(impact_pts, 2),
        }
        score = round(min(100.0, max(0.0, sum(breakdown.values()))), 2)

        if score >= w.critical_threshold:
            priority = "critical"
        elif score >= w.high_threshold:
            priority = "high"
        elif score >= w.medium_threshold:
            priority = "medium"
        else:
            priority = "low"

        # Apply deterministic rule escalations
        for r in rule_evals:
            if not r.matched:
                continue
            if r.priority_impact == "escalate_one_tier":
                priority = _bump_priority(priority)
            elif r.priority_impact in _PRIORITY_ORDER:
                priority = _max_priority(priority, r.priority_impact)

        return score, priority, breakdown

    def _synthesize_decision_plan(
        self,
        machine: FactoryMachine,
        active_findings: List[MonitoringFinding],
        latest_assessment: Optional[PredictiveAssessment],
        latest_rec: Optional[MaintenanceRecommendation],
        rule_evals: List[RuleEvalCandidate],
        has_conflict: bool,
        conflict_details: Optional[Dict[str, Any]],
        priority: str,
        priority_score: float,
    ) -> Tuple[str, str, str, bool]:
        """Determine decision_category, recommended_action, explanation, and approval requirement."""
        matched_ids = {r.rule_id for r in rule_evals if r.matched}
        requires_approval = (
            any(r.matched and r.requires_human_approval for r in rule_evals)
            or priority == "critical"
            or has_conflict
        )

        if has_conflict and conflict_details:
            category = "conflict_human_review"
            action = (
                f"Hold automated changes on {machine.id}; route Monitoring and Predictive "
                f"disagreement to human operator review and physical sensor verification."
            )
            requires_approval = True
        elif "RULE_A_CRITICAL_TEMPERATURE" in matched_ids:
            category = "emergency_isolation"
            action = (
                f"Recommend controlled stop and thermal isolation of {machine.name} ({machine.id}), "
                f"followed by cooling and lubrication inspection upon human approval."
            )
            requires_approval = True
        elif "RULE_E_OFFLINE_MACHINE" in matched_ids:
            category = "operational_investigation"
            action = (
                f"Initiate immediate operational investigation for {machine.name} ({machine.id}) "
                f"status '{machine.operating_status}', flag line disruption, and require operator sign-off before restart."
            )
            requires_approval = True
        elif "RULE_B_HIGH_VIBRATION" in matched_ids:
            category = "corrective_maintenance"
            action = (
                f"Schedule priority mechanical inspection of bearings, drive motor, and mounts on "
                f"{machine.name} ({machine.id}); prepare controlled halt pending human approval."
            )
            requires_approval = True
        elif "RULE_C_HIGH_PREDICTIVE_RISK" in matched_ids:
            category = "preventive_maintenance"
            action = (
                latest_rec.recommended_maintenance_action
                if latest_rec
                else (
                    latest_assessment.recommended_action
                    if latest_assessment
                    else f"Schedule preventive maintenance for {machine.name} ({machine.id})."
                )
            )
        elif active_findings or "RULE_D_REPEATED_ANOMALIES" in matched_ids:
            category = "diagnostic_inspection"
            action = (
                f"Perform targeted diagnostic inspection on {machine.name} ({machine.id}) for active/repeated "
                f"anomalies ({', '.join(sorted({f.anomaly_type for f in active_findings}) or ['recent_anomalies'])})."
            )
        else:
            category = "routine_monitoring"
            action = (
                latest_rec.recommended_maintenance_action
                if latest_rec
                else f"Continue normal operation and monitoring on {machine.name} ({machine.id})."
            )

        matched_names = [r.rule_name for r in rule_evals if r.matched]
        rules_text = ", ".join(matched_names) if matched_names else "None (nominal baseline)"
        pred_text = (
            f"Predictive risk={latest_assessment.risk_level} ({latest_assessment.failure_risk_score:.2f}/100, "
            f"category={latest_assessment.potential_failure_category})."
            if latest_assessment
            else "No predictive assessment available yet."
        )
        mon_text = (
            f"Active Monitoring findings ({len(active_findings)}): "
            + "; ".join(f"{f.anomaly_type}({f.severity}, obs={f.observed_value})" for f in active_findings[:3])
            + "."
            if active_findings
            else "No active Monitoring findings."
        )
        approval_text = (
            "Human approval is REQUIRED before any operational execution."
            if requires_approval
            else "Non-disruptive advisory; no machine stop required."
        )
        explanation = (
            f"Decision for {machine.name} ({machine.id}) categorized as '{category}' with "
            f"{priority.upper()} priority (priority score {priority_score:.2f}/100). "
            f"{mon_text} {pred_text} Matched rules: {rules_text}. {approval_text}"
        )
        return category, action, explanation, requires_approval

    async def evaluate_machine_decision(
        self,
        machine_id: str,
        incoming_sender: Optional[str] = None,
        consumed_message_id: Optional[UUID] = None,
        force: bool = False,
    ) -> Tuple[OperationalDecision, bool]:
        """Correlate Monitoring & Predictive state for a machine, apply rules, and persist decision."""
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

                    cutoff_24h = now - timedelta(hours=24)
                    recent_findings = (
                        await session.execute(
                            select(MonitoringFinding)
                            .where(
                                MonitoringFinding.machine_id == machine_id,
                                MonitoringFinding.detection_timestamp >= cutoff_24h,
                            )
                            .order_by(desc(MonitoringFinding.detection_timestamp))
                        )
                    ).scalars().all()
                    active_findings = [f for f in recent_findings if f.status == "active"]

                    latest_assessment = (
                        await session.execute(
                            select(PredictiveAssessment)
                            .where(PredictiveAssessment.machine_id == machine_id)
                            .order_by(desc(PredictiveAssessment.prediction_timestamp))
                            .limit(1)
                        )
                    ).scalar_one_or_none()

                    latest_rec: Optional[MaintenanceRecommendation] = None
                    if latest_assessment is not None:
                        latest_rec = (
                            await session.execute(
                                select(MaintenanceRecommendation)
                                .where(MaintenanceRecommendation.assessment_id == latest_assessment.id)
                                .limit(1)
                            )
                        ).scalar_one_or_none()

                    rule_evals, has_conflict, conflict_details = self.evaluate_business_rules(
                        machine=machine,
                        active_findings=active_findings,
                        recent_findings=list(recent_findings),
                        latest_assessment=latest_assessment,
                    )

                    priority_score, priority, priority_breakdown = self.calculate_priority_score(
                        machine=machine,
                        active_findings=active_findings,
                        recent_findings=list(recent_findings),
                        latest_assessment=latest_assessment,
                        rule_evals=rule_evals,
                    )

                    category, action, explanation, requires_approval = self._synthesize_decision_plan(
                        machine=machine,
                        active_findings=active_findings,
                        latest_assessment=latest_assessment,
                        latest_rec=latest_rec,
                        rule_evals=rule_evals,
                        has_conflict=has_conflict,
                        conflict_details=conflict_details,
                        priority=priority,
                        priority_score=priority_score,
                    )

                    matched_rule_ids = sorted(r.rule_id for r in rule_evals if r.matched)
                    fingerprint_data = {
                        "machine_id": machine.id,
                        "operating_status": machine.operating_status,
                        "active_findings": [
                            (str(f.id), f.severity, f.occurrence_count) for f in active_findings
                        ],
                        "assessment_id": str(latest_assessment.id) if latest_assessment else None,
                        "assessment_risk": latest_assessment.risk_level if latest_assessment else None,
                        "matched_rules": matched_rule_ids,
                        "category": category,
                        "priority": priority,
                        "requires_approval": requires_approval,
                    }
                    fingerprint = hashlib.sha256(
                        json.dumps(fingerprint_data, sort_keys=True).encode("utf-8")
                    ).hexdigest()

                    latest_decision = (
                        await session.execute(
                            select(OperationalDecision)
                            .options(
                                selectinload(OperationalDecision.evidence_items),
                                selectinload(OperationalDecision.rule_evaluations),
                                selectinload(OperationalDecision.approval_record),
                                selectinload(OperationalDecision.history_entries),
                            )
                            .where(OperationalDecision.machine_id == machine_id)
                            .order_by(desc(OperationalDecision.created_at))
                            .limit(1)
                        )
                    ).scalar_one_or_none()

                    if latest_decision is not None and not force:
                        if latest_decision.input_fingerprint == fingerprint or (
                            latest_decision.decision_category == category
                            and latest_decision.decision_priority == priority
                            and latest_decision.requires_human_approval == requires_approval
                            and abs(latest_decision.priority_score - priority_score)
                            < self._config.weights.material_priority_delta
                            and len(active_findings)
                            == sum(
                                1
                                for ev in latest_decision.evidence_items
                                if ev.evidence_type == "monitoring_finding"
                            )
                            and (
                                (latest_assessment is None)
                                or any(
                                    ev.source_id == str(latest_assessment.id)
                                    for ev in latest_decision.evidence_items
                                )
                            )
                        ):
                            if consumed_message_id is not None:
                                await self._acknowledge_message(session, consumed_message_id)
                            await self._update_agent_counters(
                                session=session,
                                incoming_sender=incoming_sender,
                                created=False,
                                approval_requested=False,
                                conflict_detected=False,
                                now=now,
                            )
                            return latest_decision, False

                    decision_status = "pending_approval" if requires_approval else "approved"
                    corr_msgs = list(self._correlated_messages.get(machine_id, []))
                    if not corr_msgs:
                        db_msgs = (
                            await session.execute(
                                select(AgentMessage)
                                .where(
                                    AgentMessage.machine_id == machine_id,
                                    AgentMessage.sender_agent.in_(
                                        [
                                            self._config.monitoring_agent_name,
                                            self._config.predictive_agent_name,
                                        ]
                                    ),
                                )
                                .order_by(desc(AgentMessage.timestamp))
                                .limit(6)
                            )
                        ).scalars().all()
                        corr_msgs = [
                            {
                                "message_id": str(m.message_id),
                                "sender_agent": m.sender_agent,
                                "receiver_agent": m.receiver_agent,
                                "message_type": m.message_type,
                                "timestamp": m.timestamp.isoformat(),
                            }
                            for m in db_msgs
                        ]

                    decision = OperationalDecision(
                        id=uuid4(),
                        machine_id=machine.id,
                        machine_name=machine.name,
                        decision_category=category,
                        decision_priority=priority,
                        priority_score=priority_score,
                        priority_breakdown=priority_breakdown,
                        recommended_action=action,
                        reasoning_explanation=explanation,
                        requires_human_approval=requires_approval,
                        decision_status=decision_status,
                        has_conflict=has_conflict,
                        conflict_details=conflict_details,
                        source_agent_messages=corr_msgs,
                        input_fingerprint=fingerprint,
                        created_at=now,
                    )
                    session.add(decision)
                    await session.flush()

                    # Persist structured evidence records
                    session.add(
                        DecisionEvidence(
                            id=uuid4(),
                            decision_id=decision.id,
                            machine_id=machine.id,
                            evidence_type="machine_state",
                            source_id=machine.id,
                            summary=(
                                f"Machine {machine.id} status={machine.operating_status}, "
                                f"health={machine.health_status} ({machine.health_score}/100)"
                            ),
                            details={
                                "operating_status": machine.operating_status,
                                "health_status": machine.health_status,
                                "health_score": machine.health_score,
                                "latest_readings": machine.latest_readings or {},
                            },
                            created_at=now,
                        )
                    )
                    for f in active_findings:
                        session.add(
                            DecisionEvidence(
                                id=uuid4(),
                                decision_id=decision.id,
                                machine_id=machine.id,
                                evidence_type="monitoring_finding",
                                source_id=str(f.id),
                                summary=f.explanation,
                                details={
                                    "anomaly_type": f.anomaly_type,
                                    "sensor_name": f.sensor_name,
                                    "severity": f.severity,
                                    "observed_value": f.observed_value,
                                    "occurrence_count": f.occurrence_count,
                                },
                                created_at=now,
                            )
                        )
                    if latest_assessment is not None:
                        session.add(
                            DecisionEvidence(
                                id=uuid4(),
                                decision_id=decision.id,
                                machine_id=machine.id,
                                evidence_type="predictive_assessment",
                                source_id=str(latest_assessment.id),
                                summary=latest_assessment.explanation,
                                details={
                                    "failure_risk_score": latest_assessment.failure_risk_score,
                                    "risk_level": latest_assessment.risk_level,
                                    "potential_failure_category": latest_assessment.potential_failure_category,
                                },
                                created_at=now,
                            )
                        )
                    if latest_rec is not None:
                        session.add(
                            DecisionEvidence(
                                id=uuid4(),
                                decision_id=decision.id,
                                machine_id=machine.id,
                                evidence_type="maintenance_recommendation",
                                source_id=str(latest_rec.id),
                                summary=latest_rec.recommended_maintenance_action,
                                details={
                                    "priority": latest_rec.priority,
                                    "urgency": latest_rec.suggested_inspection_urgency,
                                },
                                created_at=now,
                            )
                        )
                    if has_conflict and conflict_details:
                        session.add(
                            DecisionEvidence(
                                id=uuid4(),
                                decision_id=decision.id,
                                machine_id=machine.id,
                                evidence_type="conflict_analysis",
                                source_id=str(decision.id),
                                summary=conflict_details["disagreement_reason"],
                                details=conflict_details,
                                created_at=now,
                            )
                        )

                    for rev in rule_evals:
                        session.add(
                            RuleEvaluationResult(
                                id=uuid4(),
                                decision_id=decision.id,
                                rule_id=rev.rule_id,
                                rule_name=rev.rule_name,
                                matched=rev.matched,
                                priority_impact=rev.priority_impact,
                                requires_human_approval=rev.requires_human_approval,
                                rationale=rev.rationale,
                                evaluated_at=now,
                            )
                        )

                    if requires_approval:
                        session.add(
                            ApprovalRecord(
                                id=uuid4(),
                                decision_id=decision.id,
                                machine_id=machine.id,
                                status="pending",
                                approval_reason=(
                                    conflict_details["disagreement_reason"]
                                    if has_conflict and conflict_details
                                    else f"Critical/disruptive decision ({category}) requires human sign-off."
                                ),
                                requested_at=now,
                            )
                        )

                    session.add(
                        DecisionHistory(
                            id=uuid4(),
                            decision_id=decision.id,
                            machine_id=machine.id,
                            previous_status=None,
                            new_status=decision_status,
                            changed_by=self._config.agent_name,
                            note=explanation,
                            recorded_at=now,
                        )
                    )

                    # Publish structured message for Execution & Orchestration Agent (status="published")
                    out_msg = AgentMessage(
                        message_id=uuid4(),
                        sender_agent=self._config.agent_name,
                        receiver_agent=self._config.downstream_agent,
                        message_type="operational_decision_created",
                        machine_id=machine.id,
                        finding_id=active_findings[0].id if active_findings else None,
                        timestamp=now,
                        priority=priority,
                        payload={
                            "decision_id": str(decision.id),
                            "machine_id": machine.id,
                            "machine_name": machine.name,
                            "decision_category": category,
                            "decision_priority": priority,
                            "priority_score": priority_score,
                            "recommended_action": action,
                            "requires_human_approval": requires_approval,
                            "decision_status": decision_status,
                            "has_conflict": has_conflict,
                            "matched_rules": matched_rule_ids,
                        },
                        status="published",
                    )
                    session.add(out_msg)

                    if consumed_message_id is not None:
                        await self._acknowledge_message(session, consumed_message_id)

                    await self._update_agent_counters(
                        session=session,
                        incoming_sender=incoming_sender,
                        created=True,
                        approval_requested=requires_approval,
                        conflict_detected=has_conflict,
                        now=now,
                    )

                    loaded = (
                        await session.execute(
                            select(OperationalDecision)
                            .options(
                                selectinload(OperationalDecision.evidence_items),
                                selectinload(OperationalDecision.rule_evaluations),
                                selectinload(OperationalDecision.approval_record),
                                selectinload(OperationalDecision.history_entries),
                            )
                            .where(OperationalDecision.id == decision.id)
                        )
                    ).scalar_one()

                    broadcast_items.append(
                        ("operational_decision", self._serialize_decision(loaded))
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

    async def generate_ai_advisory(
        self,
        decision: OperationalDecision,
    ) -> Optional[Dict[str, Any]]:
        """Optional Nemotron + RAG decision-support advisory; rules and HIL approval remain authoritative."""
        if self._nemotron is None or not self._nemotron.client.settings.nvidia_ai_enabled:
            return None
        rag_matches: List[Dict[str, Any]] = []
        if self._rag is not None:
            try:
                rag_res = await self._rag.search(
                    query=f"{decision.machine_id} {decision.decision_category} {decision.recommended_action}",
                    top_k=3,
                )
                rag_matches = rag_res.get("matches", [])
            except Exception as exc:
                logger.debug("Optional RAG lookup skipped: %s", exc)

        ctx = FactoryReasoningContext(
            machine_id=decision.machine_id,
            machine_name=decision.machine_name,
            operational_decisions=[
                {
                    "decision_id": str(decision.id),
                    "decision_category": decision.decision_category,
                    "decision_priority": decision.decision_priority,
                    "requires_human_approval": decision.requires_human_approval,
                    "recommended_action": decision.recommended_action,
                    "reasoning_explanation": decision.reasoning_explanation,
                }
            ],
            rag_context=rag_matches,
            focus_question="Provide decision-support considerations while respecting human approval requirements.",
        )
        out = await self._nemotron.reason(ctx, allow_fallback=True)
        return out.model_dump(mode="json")

    async def _acknowledge_message(self, session: AsyncSession, message_id: UUID) -> None:
        db_msg = await session.get(AgentMessage, message_id)
        if db_msg is not None and db_msg.status == "published":
            db_msg.status = "acknowledged"

    async def _update_agent_counters(
        self,
        session: AsyncSession,
        incoming_sender: Optional[str],
        created: bool,
        approval_requested: bool,
        conflict_detected: bool,
        now: datetime,
    ) -> None:
        state = await session.get(DecisionAgentState, 1)
        if state is None:
            state = DecisionAgentState(
                id=1,
                is_running=self.is_running,
                monitoring_messages_received=1 if incoming_sender == self._config.monitoring_agent_name else 0,
                predictive_messages_received=1 if incoming_sender == self._config.predictive_agent_name else 0,
                decisions_generated=1 if created else 0,
                approvals_requested=1 if approval_requested else 0,
                conflicts_detected=1 if conflict_detected else 0,
                messages_published=1 if created else 0,
                last_processed_at=now,
                updated_at=now,
            )
            session.add(state)
        else:
            if incoming_sender == self._config.monitoring_agent_name:
                state.monitoring_messages_received += 1
            elif incoming_sender == self._config.predictive_agent_name:
                state.predictive_messages_received += 1
            if created:
                state.decisions_generated += 1
                state.messages_published += 1
            if approval_requested:
                state.approvals_requested += 1
            if conflict_detected:
                state.conflicts_detected += 1
            state.last_processed_at = now
            state.updated_at = now

    async def get_status(self) -> Dict[str, Any]:
        """Return operational status and counters for the Decision-Making Agent."""
        async with self._session_factory() as session:
            state = await session.get(DecisionAgentState, 1)
            pending_approvals = (
                await session.execute(
                    select(func.count(ApprovalRecord.id)).where(ApprovalRecord.status == "pending")
                )
            ).scalar_one()

            if state is None:
                return {
                    "is_running": self.is_running,
                    "started_at": None,
                    "stopped_at": None,
                    "last_processed_at": None,
                    "monitoring_messages_received": 0,
                    "predictive_messages_received": 0,
                    "decisions_generated": 0,
                    "approvals_requested": 0,
                    "conflicts_detected": 0,
                    "messages_published": 0,
                    "pending_approvals_count": pending_approvals,
                    "queue_depth": self._queue.qsize(),
                }

            return {
                "is_running": state.is_running and self.is_running,
                "started_at": state.started_at,
                "stopped_at": state.stopped_at,
                "last_processed_at": state.last_processed_at,
                "monitoring_messages_received": state.monitoring_messages_received,
                "predictive_messages_received": state.predictive_messages_received,
                "decisions_generated": state.decisions_generated,
                "approvals_requested": state.approvals_requested,
                "conflicts_detected": state.conflicts_detected,
                "messages_published": state.messages_published,
                "pending_approvals_count": pending_approvals,
                "queue_depth": self._queue.qsize(),
            }

    async def get_statistics(self) -> Dict[str, Any]:
        """Return aggregated decision, approval, and conflict statistics."""
        async with self._session_factory() as session:
            total_decisions = (
                await session.execute(select(func.count(OperationalDecision.id)))
            ).scalar_one()
            pending_approval = (
                await session.execute(
                    select(func.count(OperationalDecision.id)).where(
                        OperationalDecision.decision_status == "pending_approval"
                    )
                )
            ).scalar_one()
            approved = (
                await session.execute(
                    select(func.count(OperationalDecision.id)).where(
                        OperationalDecision.decision_status == "approved"
                    )
                )
            ).scalar_one()
            conflicts = (
                await session.execute(
                    select(func.count(OperationalDecision.id)).where(
                        OperationalDecision.has_conflict.is_(True)
                    )
                )
            ).scalar_one()

            prio_rows = (
                await session.execute(
                    select(
                        OperationalDecision.decision_priority,
                        func.count(OperationalDecision.id),
                    ).group_by(OperationalDecision.decision_priority)
                )
            ).all()
            cat_rows = (
                await session.execute(
                    select(
                        OperationalDecision.decision_category,
                        func.count(OperationalDecision.id),
                    ).group_by(OperationalDecision.decision_category)
                )
            ).all()
            machine_rows = (
                await session.execute(
                    select(
                        OperationalDecision.machine_id,
                        func.count(OperationalDecision.id),
                    ).group_by(OperationalDecision.machine_id)
                )
            ).all()
            state = await session.get(DecisionAgentState, 1)

            return {
                "total_decisions": total_decisions,
                "pending_approval_decisions": pending_approval,
                "approved_decisions": approved,
                "conflicts_detected": conflicts,
                "by_priority": {p: c for p, c in prio_rows},
                "by_category": {cat: c for cat, c in cat_rows},
                "by_machine": {mid: c for mid, c in machine_rows},
                "messages_published": state.messages_published if state else 0,
            }

    @staticmethod
    def _serialize_decision(decision: OperationalDecision) -> Dict[str, Any]:
        return {
            "decision_id": str(decision.id),
            "machine_id": decision.machine_id,
            "machine_name": decision.machine_name,
            "decision_category": decision.decision_category,
            "decision_priority": decision.decision_priority,
            "priority_score": decision.priority_score,
            "priority_breakdown": decision.priority_breakdown,
            "recommended_action": decision.recommended_action,
            "reasoning_explanation": decision.reasoning_explanation,
            "requires_human_approval": decision.requires_human_approval,
            "decision_status": decision.decision_status,
            "has_conflict": decision.has_conflict,
            "conflict_details": decision.conflict_details,
            "matched_rules": [
                r.rule_id for r in (decision.rule_evaluations or []) if r.matched
            ],
            "created_at": decision.created_at.isoformat(),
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
