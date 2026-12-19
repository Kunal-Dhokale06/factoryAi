"""Phase 6 Execution & Orchestration Agent: stateful workflow, HIL approval, and safe execution.

Architectural note:
Uses an explicit PostgreSQL-backed deterministic finite-state machine
(VALID_WORKFLOW_TRANSITIONS) rather than an in-memory LangGraph checkpointer so
workflow states, approval TTL expirations, idempotency keys, and audit logs
remain 100% durable across server restarts in Supabase PostgreSQL.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.agents.decision_agent import DecisionMakingAgent
from app.agents.orchestration_config import (
    DISRUPTIVE_ACTIONS,
    SAFE_RETRYABLE_ACTIONS,
    VALID_WORKFLOW_TRANSITIONS,
    OrchestrationConfig,
)
from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import ConflictError, DomainValidationError, NotFoundError
from app.models.decision import ApprovalRecord, DecisionHistory, OperationalDecision
from app.models.monitoring import AgentMessage
from app.models.orchestration import (
    ExecutionRecord,
    ExecutionWorkflow,
    OrchestrationAgentState,
    WorkflowApprovalRequest,
    WorkflowHistory,
)
from app.nvidia.nemotron_service import FactoryReasoningContext, NemotronReasoningService
from app.services.execution_adapter import (
    AdapterExecutionResult,
    SimulatedExecutionAdapter,
    TransientExecutionError,
)

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class ExecutionOrchestrationAgent:
    """Coordinates end-to-end operational workflows, HIL approvals, and simulated execution."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        ws_manager: FactoryWebSocketManager,
        decision_agent: Optional[DecisionMakingAgent] = None,
        execution_adapter: Optional[SimulatedExecutionAdapter] = None,
        config: Optional[OrchestrationConfig] = None,
        nemotron_service: Optional[NemotronReasoningService] = None,
    ) -> None:
        self._session_factory = session_factory
        self._ws_manager = ws_manager
        self._decision_agent = decision_agent
        self._config = config or OrchestrationConfig()
        self._nemotron = nemotron_service
        self._adapter = execution_adapter or SimulatedExecutionAdapter(
            execution_mode=self._config.execution_mode,
            timeout_seconds=self._config.execution_timeout_seconds,
        )

        self._lifecycle_lock = asyncio.Lock()
        self._process_lock = asyncio.Lock()
        self._queue: asyncio.Queue[Dict[str, Any]] = asyncio.Queue(maxsize=256)
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def config(self) -> OrchestrationConfig:
        return self._config

    @property
    def adapter(self) -> SimulatedExecutionAdapter:
        return self._adapter

    async def initialize(self) -> None:
        """Ensure singleton OrchestrationAgentState row exists cleanly in DB."""
        async with self._session_factory() as session:
            async with session.begin():
                state = await session.get(OrchestrationAgentState, 1)
                now = _utcnow()
                if state is None:
                    session.add(
                        OrchestrationAgentState(
                            id=1,
                            is_running=False,
                            execution_mode=self._adapter.execution_mode,
                            updated_at=now,
                        )
                    )
                else:
                    state.execution_mode = self._adapter.execution_mode
                    if state.is_running:
                        state.is_running = False
                        state.stopped_at = now
                    state.updated_at = now

    async def start(self) -> Dict[str, Any]:
        """Start event-driven consumption of Decision-Making Agent messages."""
        async with self._lifecycle_lock:
            if self.is_running:
                raise ConflictError(
                    "ORCHESTRATION_AGENT_ALREADY_RUNNING",
                    "Execution & Orchestration Agent is already running.",
                )

            now = _utcnow()
            pending_backlog: List[Dict[str, Any]] = []
            async with self._session_factory() as session:
                async with session.begin():
                    state = await session.get(OrchestrationAgentState, 1)
                    if state is None:
                        state = OrchestrationAgentState(
                            id=1,
                            is_running=True,
                            execution_mode=self._adapter.execution_mode,
                            started_at=now,
                            updated_at=now,
                        )
                        session.add(state)
                    else:
                        state.is_running = True
                        state.execution_mode = self._adapter.execution_mode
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
            if self._decision_agent is not None:
                self._decision_agent.subscribe_messages(self._enqueue_message)

            self._task = asyncio.create_task(self._consume_loop(), name="orchestration-agent-loop")
            logger.info(
                "Execution & Orchestration Agent started (mode=%s, backlog=%d).",
                self._adapter.execution_mode,
                len(pending_backlog),
            )

        status_payload = await self.get_status()
        await self._ws_manager.broadcast(
            "orchestration_agent_status", self._serialize_status(status_payload)
        )
        return status_payload

    async def stop(self) -> Dict[str, Any]:
        """Stop Orchestration Agent cleanly and unsubscribe from Decision Agent."""
        async with self._lifecycle_lock:
            if self._decision_agent is not None:
                self._decision_agent.unsubscribe_messages(self._enqueue_message)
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
                state = await session.get(OrchestrationAgentState, 1)
                if state is not None:
                    state.is_running = False
                    state.stopped_at = now
                    state.updated_at = now

        logger.info("Execution & Orchestration Agent stopped.")
        status_payload = await self.get_status()
        await self._ws_manager.broadcast(
            "orchestration_agent_status", self._serialize_status(status_payload)
        )
        return status_payload

    async def _enqueue_message(self, message: Dict[str, Any]) -> None:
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
        try:
            while not self._stop_event.is_set():
                try:
                    msg = await asyncio.wait_for(self._queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue

                try:
                    await self.process_incoming_message(msg)
                except Exception as exc:
                    logger.exception("Error processing message in Orchestration Agent: %s", exc)
                finally:
                    self._queue.task_done()
        except asyncio.CancelledError:
            logger.debug("Orchestration Agent consumer loop cancelled.")
            raise

    # ------------------------------------------------------------------
    # State Machine & Action Plan Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def validate_transition(current_state: str, target_state: str) -> None:
        """Enforce explicit finite-state machine transition rules."""
        allowed = VALID_WORKFLOW_TRANSITIONS.get(current_state, set())
        if target_state not in allowed:
            raise ConflictError(
                "INVALID_WORKFLOW_TRANSITION",
                f"Cannot transition workflow from '{current_state}' to '{target_state}'.",
                {"current_state": current_state, "target_state": target_state, "allowed": sorted(allowed)},
            )

    def _transition_workflow(
        self,
        session: AsyncSession,
        workflow: ExecutionWorkflow,
        to_state: str,
        actor: str,
        note: str,
        now: datetime,
    ) -> None:
        from_state = workflow.current_state
        self.validate_transition(from_state, to_state)
        workflow.current_state = to_state
        workflow.updated_at = now
        session.add(
            WorkflowHistory(
                id=uuid4(),
                workflow_id=workflow.id,
                machine_id=workflow.machine_id,
                from_state=from_state,
                to_state=to_state,
                actor=actor,
                note=note,
                recorded_at=now,
            )
        )

    def _build_action_plan(self, decision: OperationalDecision) -> List[Dict[str, Any]]:
        """Derive deterministic safe simulated action steps from an OperationalDecision."""
        cat = decision.decision_category
        prio = decision.decision_priority

        if cat == "emergency_isolation":
            return [
                {
                    "action_name": "simulate_machine_isolation",
                    "parameters": {"reason": decision.recommended_action},
                },
                {
                    "action_name": "simulate_machine_shutdown",
                    "parameters": {"reason": "Controlled thermal shutdown simulation"},
                },
                {
                    "action_name": "create_maintenance_ticket",
                    "parameters": {"priority": prio, "summary": decision.recommended_action},
                },
                {
                    "action_name": "notify_maintenance_team",
                    "parameters": {"message": f"CRITICAL isolation plan for {decision.machine_id}"},
                },
            ]
        if cat == "operational_investigation":
            return [
                {
                    "action_name": "simulate_machine_isolation",
                    "parameters": {"reason": "Isolate offline/breakdown machine pending check"},
                },
                {
                    "action_name": "request_machine_inspection",
                    "parameters": {"scope": "power_safety_and_fault_codes"},
                },
                {
                    "action_name": "create_maintenance_ticket",
                    "parameters": {"priority": prio, "summary": decision.recommended_action},
                },
                {
                    "action_name": "notify_maintenance_team",
                    "parameters": {"message": f"Offline investigation for {decision.machine_id}"},
                },
            ]
        if cat == "corrective_maintenance":
            plan: List[Dict[str, Any]] = []
            if decision.requires_human_approval or prio == "critical":
                plan.append(
                    {
                        "action_name": "simulate_machine_shutdown",
                        "parameters": {"reason": "Controlled halt for mechanical inspection"},
                    }
                )
            plan.extend(
                [
                    {
                        "action_name": "request_machine_inspection",
                        "parameters": {"scope": "bearings_motors_and_mounts"},
                    },
                    {
                        "action_name": "create_maintenance_ticket",
                        "parameters": {"priority": prio, "summary": decision.recommended_action},
                    },
                    {
                        "action_name": "notify_maintenance_team",
                        "parameters": {"message": f"Corrective maintenance queued for {decision.machine_id}"},
                    },
                ]
            )
            return plan
        if cat == "preventive_maintenance":
            return [
                {
                    "action_name": "schedule_preventive_maintenance",
                    "parameters": {"window": "next_shift_or_pm_slot"},
                },
                {
                    "action_name": "create_maintenance_ticket",
                    "parameters": {"priority": prio, "summary": decision.recommended_action},
                },
                {
                    "action_name": "notify_maintenance_team",
                    "parameters": {"message": f"Preventive maintenance scheduled for {decision.machine_id}"},
                },
            ]
        if cat in ("conflict_human_review", "diagnostic_inspection"):
            return [
                {
                    "action_name": "request_machine_inspection",
                    "parameters": {"scope": "sensor_verification_and_diagnostics"},
                },
                {
                    "action_name": "notify_maintenance_team",
                    "parameters": {"message": decision.recommended_action},
                },
            ]
        return [
            {
                "action_name": "notify_maintenance_team",
                "parameters": {"message": f"Routine advisory logged for {decision.machine_id}"},
            }
        ]

    # ------------------------------------------------------------------
    # Message Consumption & Workflow Creation
    # ------------------------------------------------------------------

    async def process_incoming_message(self, message: Dict[str, Any]) -> Optional[ExecutionWorkflow]:
        """Validate Decision Agent message, create/retrieve workflow, and orchestrate."""
        if message.get("sender_agent") != self._config.upstream_agent:
            raise DomainValidationError(
                "INVALID_MESSAGE_SOURCE",
                f"Expected sender '{self._config.upstream_agent}', got '{message.get('sender_agent')}'.",
            )

        payload = message.get("payload") or {}
        decision_id_raw = payload.get("decision_id")
        if not decision_id_raw:
            raise DomainValidationError(
                "INVALID_MESSAGE_PAYLOAD",
                "Decision message payload missing 'decision_id'.",
            )

        try:
            decision_uuid = UUID(str(decision_id_raw))
        except ValueError as exc:
            raise DomainValidationError("INVALID_DECISION_UUID", "Invalid decision_id UUID.") from exc

        msg_uuid: Optional[UUID] = None
        if message.get("message_id"):
            try:
                msg_uuid = UUID(str(message["message_id"]))
            except ValueError:
                msg_uuid = None

        try:
            workflow, _created = await self.orchestrate_decision(
                decision_id=decision_uuid,
                source_message_id=msg_uuid,
            )
            return workflow
        except Exception as exc:
            if msg_uuid is not None:
                async with self._session_factory() as session:
                    async with session.begin():
                        db_msg = await session.get(AgentMessage, msg_uuid)
                        if db_msg is not None:
                            db_msg.status = "failed"
            logger.exception("Failed to orchestrate decision message %s: %s", msg_uuid, exc)
            raise

    async def orchestrate_decision(
        self,
        decision_id: UUID,
        source_message_id: Optional[UUID] = None,
    ) -> Tuple[ExecutionWorkflow, bool]:
        """Create/retrieve workflow for a decision, validate, gate approval, or execute safely."""
        broadcast_items: List[Tuple[str, Dict[str, Any]]] = []

        async with self._process_lock:
            now = _utcnow()
            async with self._session_factory() as session:
                async with session.begin():
                    # Duplicate workflow prevention
                    existing_wf = (
                        await session.execute(
                            select(ExecutionWorkflow)
                            .options(
                                selectinload(ExecutionWorkflow.approval_request),
                                selectinload(ExecutionWorkflow.executions),
                                selectinload(ExecutionWorkflow.history_entries),
                            )
                            .where(ExecutionWorkflow.source_decision_id == decision_id)
                        )
                    ).scalar_one_or_none()
                    if existing_wf is not None:
                        if source_message_id is not None:
                            await self._acknowledge_message(session, source_message_id)
                        return existing_wf, False

                    decision = (
                        await session.execute(
                            select(OperationalDecision)
                            .options(selectinload(OperationalDecision.evidence_items))
                            .where(OperationalDecision.id == decision_id)
                        )
                    ).scalar_one_or_none()
                    if decision is None:
                        raise NotFoundError(
                            "DECISION_NOT_FOUND",
                            f"Operational decision '{decision_id}' not found.",
                            {"decision_id": str(decision_id)},
                        )

                    action_plan = self._build_action_plan(decision)
                    has_disruptive = any(
                        step["action_name"] in DISRUPTIVE_ACTIONS for step in action_plan
                    )
                    requires_approval = (
                        bool(decision.requires_human_approval)
                        or decision.decision_priority == "critical"
                        or decision.has_conflict
                        or has_disruptive
                    )

                    workflow = ExecutionWorkflow(
                        id=uuid4(),
                        source_decision_id=decision.id,
                        source_message_id=source_message_id,
                        machine_id=decision.machine_id,
                        current_state="received",
                        recommended_action=decision.recommended_action,
                        action_plan=action_plan,
                        requires_human_approval=requires_approval,
                        retry_count=0,
                        max_retries=self._config.max_retries,
                        created_at=now,
                        updated_at=now,
                    )
                    session.add(workflow)
                    await session.flush()

                    session.add(
                        WorkflowHistory(
                            id=uuid4(),
                            workflow_id=workflow.id,
                            machine_id=workflow.machine_id,
                            from_state=None,
                            to_state="received",
                            actor=self._config.agent_name,
                            note=f"Received decision {decision.id} ({decision.decision_category}).",
                            recorded_at=now,
                        )
                    )
                    broadcast_items.append(
                        ("workflow_created", self._basic_wf_event(workflow))
                    )

                    # Validate decision & supporting evidence
                    self._transition_workflow(
                        session,
                        workflow,
                        "validating",
                        self._config.agent_name,
                        "Validating decision payload, action plan, and supporting evidence.",
                        now,
                    )

                    is_valid = bool(decision.recommended_action.strip()) and bool(
                        decision.evidence_items
                    ) and bool(action_plan)
                    if not is_valid:
                        workflow.error_message = "Decision validation failed: missing evidence or action plan."
                        self._transition_workflow(
                            session,
                            workflow,
                            "failed",
                            self._config.agent_name,
                            workflow.error_message,
                            now,
                        )
                        broadcast_items.append(
                            (
                                "workflow_validation_failed",
                                {**self._basic_wf_event(workflow), "error": workflow.error_message},
                            )
                        )
                        if source_message_id is not None:
                            await self._acknowledge_message(session, source_message_id)
                        await self._bump_state_counters(
                            session,
                            now=now,
                            consumed=source_message_id is not None,
                            created=True,
                            execution_failed=True,
                        )
                        loaded = await self._reload_workflow(session, workflow.id)
                        return loaded, True

                    broadcast_items.append(
                        ("workflow_validated", self._basic_wf_event(workflow))
                    )

                    if requires_approval:
                        self._transition_workflow(
                            session,
                            workflow,
                            "awaiting_approval",
                            self._config.agent_name,
                            "Critical/disruptive decision requires human approval before execution.",
                            now,
                        )
                        approval = WorkflowApprovalRequest(
                            id=uuid4(),
                            workflow_id=workflow.id,
                            decision_id=decision.id,
                            machine_id=decision.machine_id,
                            requested_action=decision.recommended_action,
                            approval_status="pending",
                            requested_at=now,
                            expires_at=now + timedelta(minutes=self._config.approval_ttl_minutes),
                        )
                        session.add(approval)
                        await session.flush()

                        out_msg = self._build_status_message(
                            workflow=workflow,
                            message_type="workflow_awaiting_approval",
                            priority=decision.decision_priority,
                            extra={"approval_id": str(approval.id)},
                            now=now,
                        )
                        session.add(out_msg)

                        broadcast_items.append(
                            (
                                "approval_requested",
                                {
                                    "approval_id": str(approval.id),
                                    "workflow_id": str(workflow.id),
                                    "decision_id": str(decision.id),
                                    "machine_id": workflow.machine_id,
                                    "requested_action": approval.requested_action,
                                    "expires_at": approval.expires_at.isoformat(),
                                },
                            )
                        )
                        broadcast_items.append(("agent_message", self._serialize_message(out_msg)))

                        if source_message_id is not None:
                            await self._acknowledge_message(session, source_message_id)
                        await self._bump_state_counters(
                            session,
                            now=now,
                            consumed=source_message_id is not None,
                            created=True,
                            approval_requested=True,
                            published=True,
                        )
                    else:
                        # Non-critical, non-disruptive safe actions proceed in simulation mode
                        self._transition_workflow(
                            session,
                            workflow,
                            "approved",
                            self._config.agent_name,
                            "Non-critical safe advisory actions cleared for simulated execution.",
                            now,
                        )
                        await self._execute_workflow_in_session(
                            session=session,
                            workflow=workflow,
                            decision=decision,
                            actor=self._config.agent_name,
                            broadcast_items=broadcast_items,
                            now=now,
                        )
                        if source_message_id is not None:
                            await self._acknowledge_message(session, source_message_id)
                        await self._bump_state_counters(
                            session,
                            now=now,
                            consumed=source_message_id is not None,
                            created=True,
                            execution_succeeded=(workflow.current_state == "completed"),
                            execution_failed=(workflow.current_state == "failed"),
                            published=True,
                        )

                    loaded = await self._reload_workflow(session, workflow.id)

        for ev_type, payload in broadcast_items:
            await self._ws_manager.broadcast(ev_type, payload)

        return loaded, True

    # ------------------------------------------------------------------
    # Human Approval Gate (Approve / Reject / Expiration)
    # ------------------------------------------------------------------

    async def approve_request(
        self,
        approval_id: UUID,
        reviewer_id: str,
        comment: Optional[str] = None,
    ) -> Tuple[WorkflowApprovalRequest, ExecutionWorkflow]:
        """Approve a pending approval request and execute the approved workflow safely."""
        broadcast_items: List[Tuple[str, Dict[str, Any]]] = []
        expired_error: Optional[ConflictError] = None

        async with self._process_lock:
            now = _utcnow()
            async with self._session_factory() as session:
                async with session.begin():
                    approval = await session.get(WorkflowApprovalRequest, approval_id)
                    if approval is None:
                        raise NotFoundError(
                            "APPROVAL_NOT_FOUND",
                            f"Approval request '{approval_id}' not found.",
                            {"approval_id": str(approval_id)},
                        )

                    if approval.approval_status != "pending":
                        raise ConflictError(
                            "APPROVAL_ALREADY_RESOLVED",
                            f"Approval request '{approval_id}' is already '{approval.approval_status}'.",
                            {"approval_status": approval.approval_status},
                        )

                    workflow = await self._reload_workflow(session, approval.workflow_id)
                    decision = await session.get(OperationalDecision, approval.decision_id)

                    # Enforce expiration check: expired approvals must NEVER execute!
                    if _ensure_utc(approval.expires_at) <= now:
                        approval.approval_status = "expired"
                        approval.reviewed_at = now
                        approval.reviewer_id = reviewer_id
                        approval.reviewer_comment = comment or "Approval expired prior to review."
                        workflow.error_message = "Approval request expired; execution blocked."
                        self._transition_workflow(
                            session,
                            workflow,
                            "failed",
                            reviewer_id,
                            "Approval expired prior to review; execution blocked.",
                            now,
                        )
                        if decision is not None:
                            await self._sync_decision_status(
                                session,
                                decision,
                                new_status="cancelled",
                                approval_status="cancelled",
                                reviewer_id=reviewer_id,
                                comment="Approval request expired.",
                                now=now,
                            )
                        broadcast_items.append(
                            (
                                "approval_expired",
                                {
                                    "approval_id": str(approval.id),
                                    "workflow_id": str(workflow.id),
                                    "machine_id": workflow.machine_id,
                                },
                            )
                        )
                        broadcast_items.append(
                            (
                                "workflow_execution_failed",
                                {**self._basic_wf_event(workflow), "error": workflow.error_message},
                            )
                        )
                        expired_error = ConflictError(
                            "APPROVAL_EXPIRED",
                            f"Approval request '{approval_id}' expired at {approval.expires_at.isoformat()} and cannot execute.",
                        )
                    else:
                        approval.approval_status = "approved"
                        approval.reviewed_at = now
                        approval.reviewer_id = reviewer_id
                        approval.reviewer_comment = comment
                        if decision is not None:
                            await self._sync_decision_status(
                                session,
                                decision,
                                new_status="approved",
                                approval_status="approved",
                                reviewer_id=reviewer_id,
                                comment=comment or "Approved by operator.",
                                now=now,
                            )

                        self._transition_workflow(
                            session,
                            workflow,
                            "approved",
                            reviewer_id,
                            f"Human approval granted by {reviewer_id}.",
                            now,
                        )
                        broadcast_items.append(
                            (
                                "approval_granted",
                                {
                                    "approval_id": str(approval.id),
                                    "workflow_id": str(workflow.id),
                                    "machine_id": workflow.machine_id,
                                    "reviewer_id": reviewer_id,
                                },
                            )
                        )

                        await self._execute_workflow_in_session(
                            session=session,
                            workflow=workflow,
                            decision=decision,
                            actor=reviewer_id,
                            broadcast_items=broadcast_items,
                            now=now,
                        )
                        await self._bump_state_counters(
                            session,
                            now=now,
                            approval_granted=True,
                            execution_succeeded=(workflow.current_state == "completed"),
                            execution_failed=(workflow.current_state == "failed"),
                            published=True,
                        )
                        workflow = await self._reload_workflow(session, workflow.id)

        for ev_type, payload in broadcast_items:
            await self._ws_manager.broadcast(ev_type, payload)

        if expired_error is not None:
            raise expired_error

        return approval, workflow

    async def reject_request(
        self,
        approval_id: UUID,
        reviewer_id: str,
        comment: Optional[str] = None,
    ) -> Tuple[WorkflowApprovalRequest, ExecutionWorkflow]:
        """Reject a pending approval request; rejected workflows can NEVER execute."""
        broadcast_items: List[Tuple[str, Dict[str, Any]]] = []

        async with self._process_lock:
            now = _utcnow()
            async with self._session_factory() as session:
                async with session.begin():
                    approval = await session.get(WorkflowApprovalRequest, approval_id)
                    if approval is None:
                        raise NotFoundError(
                            "APPROVAL_NOT_FOUND",
                            f"Approval request '{approval_id}' not found.",
                            {"approval_id": str(approval_id)},
                        )

                    if approval.approval_status != "pending":
                        raise ConflictError(
                            "APPROVAL_ALREADY_RESOLVED",
                            f"Approval request '{approval_id}' is already '{approval.approval_status}'.",
                            {"approval_status": approval.approval_status},
                        )

                    workflow = await self._reload_workflow(session, approval.workflow_id)
                    decision = await session.get(OperationalDecision, approval.decision_id)

                    approval.approval_status = "rejected"
                    approval.reviewed_at = now
                    approval.reviewer_id = reviewer_id
                    approval.reviewer_comment = comment

                    if decision is not None:
                        await self._sync_decision_status(
                            session,
                            decision,
                            new_status="rejected",
                            approval_status="rejected",
                            reviewer_id=reviewer_id,
                            comment=comment or "Rejected by operator.",
                            now=now,
                        )

                    self._transition_workflow(
                        session,
                        workflow,
                        "rejected",
                        reviewer_id,
                        f"Human approval rejected by {reviewer_id}: {comment or 'No comment'}",
                        now,
                    )

                    out_msg = self._build_status_message(
                        workflow=workflow,
                        message_type="workflow_approval_rejected",
                        priority="medium",
                        extra={"reviewer_id": reviewer_id, "comment": comment},
                        now=now,
                    )
                    session.add(out_msg)

                    await self._bump_state_counters(
                        session,
                        now=now,
                        approval_rejected=True,
                        published=True,
                    )

                    broadcast_items.append(
                        (
                            "approval_rejected",
                            {
                                "approval_id": str(approval.id),
                                "workflow_id": str(workflow.id),
                                "machine_id": workflow.machine_id,
                                "reviewer_id": reviewer_id,
                            },
                        )
                    )
                    broadcast_items.append(("agent_message", self._serialize_message(out_msg)))
                    workflow = await self._reload_workflow(session, workflow.id)

        for ev_type, payload in broadcast_items:
            await self._ws_manager.broadcast(ev_type, payload)

        return approval, workflow

    # ------------------------------------------------------------------
    # Simulated Execution, Retries, Cancellation, & Recovery
    # ------------------------------------------------------------------

    async def _execute_workflow_in_session(
        self,
        session: AsyncSession,
        workflow: ExecutionWorkflow,
        decision: Optional[OperationalDecision],
        actor: str,
        broadcast_items: List[Tuple[str, Dict[str, Any]]],
        now: datetime,
    ) -> None:
        """Execute an approved (or recoverable failed) workflow idempotently in simulation mode."""
        if workflow.requires_human_approval:
            approval = workflow.approval_request
            if approval is None or approval.approval_status != "approved":
                raise ConflictError(
                    "APPROVAL_REQUIRED",
                    "Workflow requires human approval before execution.",
                )

        self._transition_workflow(
            session,
            workflow,
            "executing",
            self._config.agent_name,
            f"Starting simulated execution ({self._adapter.execution_mode} mode).",
            now,
        )
        broadcast_items.append(("workflow_execution_started", self._basic_wf_event(workflow)))

        step_summaries: List[Dict[str, Any]] = []
        failed_step_error: Optional[str] = None

        # Pre-load existing successful records for idempotency on recovery retries
        existing_records = (
            await session.execute(
                select(ExecutionRecord).where(ExecutionRecord.workflow_id == workflow.id)
            )
        ).scalars().all()
        records_by_key = {rec.idempotency_key: rec for rec in existing_records}

        for idx, step in enumerate(workflow.action_plan or [], start=1):
            action_name = step["action_name"]
            params = dict(step.get("parameters") or {})
            idem_key = f"{workflow.id}:{idx}:{action_name}"

            existing = records_by_key.get(idem_key)
            if existing is not None and existing.success:
                step_summaries.append(
                    {
                        "action_name": action_name,
                        "idempotency_key": idem_key,
                        "reused_idempotent": True,
                        "result": existing.result,
                    }
                )
                continue

            is_safe_retryable = action_name in SAFE_RETRYABLE_ACTIONS
            max_attempts = (1 + workflow.max_retries) if is_safe_retryable else 1

            attempt = 0
            exec_res: Optional[AdapterExecutionResult] = None
            while attempt < max_attempts:
                attempt += 1
                try:
                    exec_res = await self._adapter.execute_action(
                        action_name=action_name,
                        machine_id=workflow.machine_id,
                        parameters=params,
                    )
                    if exec_res.success:
                        break
                    # Non-transient failure from adapter
                    break
                except TransientExecutionError as exc:
                    if attempt >= max_attempts:
                        exec_res = AdapterExecutionResult(
                            action_name=action_name,
                            execution_mode=self._adapter.execution_mode,
                            success=False,
                            result=None,
                            error_details=f"Transient failure persisted after {attempt} attempts: {exc}",
                        )
                        break
                    workflow.retry_count += 1
                    await asyncio.sleep(self._config.retry_backoff_seconds)

            assert exec_res is not None
            if existing is not None:
                existing.success = exec_res.success
                existing.result = exec_res.result
                existing.error_details = exec_res.error_details
                existing.attempt_number += attempt
                existing.executed_at = _utcnow()
            else:
                session.add(
                    ExecutionRecord(
                        id=uuid4(),
                        workflow_id=workflow.id,
                        machine_id=workflow.machine_id,
                        action_name=action_name,
                        execution_mode=exec_res.execution_mode,
                        idempotency_key=idem_key,
                        input_parameters=params,
                        result=exec_res.result,
                        success=exec_res.success,
                        attempt_number=attempt,
                        error_details=exec_res.error_details,
                        executed_at=_utcnow(),
                    )
                )

            if not exec_res.success:
                failed_step_error = exec_res.error_details or f"Action '{action_name}' failed."
                break

            step_summaries.append(
                {
                    "action_name": action_name,
                    "idempotency_key": idem_key,
                    "attempts": attempt,
                    "result": exec_res.result,
                }
            )

        end_now = _utcnow()
        if failed_step_error is not None:
            workflow.error_message = failed_step_error
            workflow.execution_result = {"completed_steps": step_summaries, "error": failed_step_error}
            self._transition_workflow(
                session,
                workflow,
                "failed",
                self._config.agent_name,
                failed_step_error,
                end_now,
            )
            out_msg = self._build_status_message(
                workflow=workflow,
                message_type="workflow_execution_failed",
                priority="high",
                extra={"error": failed_step_error},
                now=end_now,
            )
            session.add(out_msg)
            broadcast_items.append(
                (
                    "workflow_execution_failed",
                    {**self._basic_wf_event(workflow), "error": failed_step_error},
                )
            )
            broadcast_items.append(("agent_message", self._serialize_message(out_msg)))
            return

        workflow.error_message = None
        workflow.execution_result = {
            "execution_mode": self._adapter.execution_mode,
            "simulated_only": True,
            "executed_steps": step_summaries,
        }
        self._transition_workflow(
            session,
            workflow,
            "completed",
            actor,
            f"Completed {len(step_summaries)} simulated action(s) safely.",
            end_now,
        )

        if decision is not None:
            await self._sync_decision_status(
                session,
                decision,
                new_status="completed",
                approval_status=None,
                reviewer_id=actor,
                comment="Simulated workflow execution completed.",
                now=end_now,
            )

        out_msg = self._build_status_message(
            workflow=workflow,
            message_type="workflow_execution_completed",
            priority="medium",
            extra={"execution_result": workflow.execution_result},
            now=end_now,
        )
        session.add(out_msg)
        broadcast_items.append(
            (
                "workflow_execution_succeeded",
                {**self._basic_wf_event(workflow), "execution_result": workflow.execution_result},
            )
        )
        broadcast_items.append(("workflow_completed", self._basic_wf_event(workflow)))
        broadcast_items.append(("agent_message", self._serialize_message(out_msg)))

    async def cancel_workflow(
        self,
        workflow_id: UUID,
        actor: str,
        reason: str,
    ) -> ExecutionWorkflow:
        """Cancel a non-terminal workflow safely (rejecting invalid transitions)."""
        broadcast_items: List[Tuple[str, Dict[str, Any]]] = []
        async with self._process_lock:
            now = _utcnow()
            async with self._session_factory() as session:
                async with session.begin():
                    workflow = await self._reload_workflow(session, workflow_id)
                    self._transition_workflow(
                        session,
                        workflow,
                        "cancelled",
                        actor,
                        reason,
                        now,
                    )
                    if (
                        workflow.approval_request is not None
                        and workflow.approval_request.approval_status == "pending"
                    ):
                        workflow.approval_request.approval_status = "cancelled"
                        workflow.approval_request.reviewed_at = now
                        workflow.approval_request.reviewer_id = actor
                        workflow.approval_request.reviewer_comment = reason

                    decision = await session.get(OperationalDecision, workflow.source_decision_id)
                    if decision is not None and decision.decision_status not in ("completed", "rejected"):
                        await self._sync_decision_status(
                            session,
                            decision,
                            new_status="cancelled",
                            approval_status="cancelled" if decision.requires_human_approval else None,
                            reviewer_id=actor,
                            comment=reason,
                            now=now,
                        )
                    broadcast_items.append(
                        ("workflow_cancelled", {**self._basic_wf_event(workflow), "reason": reason})
                    )
                    workflow = await self._reload_workflow(session, workflow.id)

        for ev_type, payload in broadcast_items:
            await self._ws_manager.broadcast(ev_type, payload)
        return workflow

    async def retry_failed_workflow(self, workflow_id: UUID, actor: str = "operator") -> ExecutionWorkflow:
        """Recover a failed workflow, never retrying rejected or expired approvals."""
        broadcast_items: List[Tuple[str, Dict[str, Any]]] = []
        async with self._process_lock:
            now = _utcnow()
            async with self._session_factory() as session:
                async with session.begin():
                    workflow = await self._reload_workflow(session, workflow_id)
                    if workflow.current_state != "failed":
                        raise ConflictError(
                            "WORKFLOW_NOT_FAILED",
                            f"Only 'failed' workflows can be retried; current state is '{workflow.current_state}'.",
                        )
                    if (
                        workflow.approval_request is not None
                        and workflow.approval_request.approval_status in ("rejected", "expired", "cancelled")
                    ):
                        raise ConflictError(
                            "APPROVAL_NOT_RETRYABLE",
                            f"Cannot retry workflow with '{workflow.approval_request.approval_status}' approval.",
                        )

                    decision = await session.get(OperationalDecision, workflow.source_decision_id)
                    await self._execute_workflow_in_session(
                        session=session,
                        workflow=workflow,
                        decision=decision,
                        actor=actor,
                        broadcast_items=broadcast_items,
                        now=now,
                    )
                    await self._bump_state_counters(
                        session,
                        now=now,
                        execution_succeeded=(workflow.current_state == "completed"),
                        execution_failed=(workflow.current_state == "failed"),
                        published=True,
                    )
                    workflow = await self._reload_workflow(session, workflow.id)

        for ev_type, payload in broadcast_items:
            await self._ws_manager.broadcast(ev_type, payload)
        return workflow

    # ------------------------------------------------------------------
    # Helpers, Status, & Statistics
    # ------------------------------------------------------------------

    async def _reload_workflow(self, session: AsyncSession, workflow_id: UUID) -> ExecutionWorkflow:
        await session.flush()
        row = (
            await session.execute(
                select(ExecutionWorkflow)
                .options(
                    selectinload(ExecutionWorkflow.approval_request),
                    selectinload(ExecutionWorkflow.executions),
                    selectinload(ExecutionWorkflow.history_entries),
                )
                .execution_options(populate_existing=True)
                .where(ExecutionWorkflow.id == workflow_id)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError(
                "WORKFLOW_NOT_FOUND",
                f"Execution workflow '{workflow_id}' not found.",
                {"workflow_id": str(workflow_id)},
            )
        return row

    async def _sync_decision_status(
        self,
        session: AsyncSession,
        decision: OperationalDecision,
        new_status: str,
        approval_status: Optional[str],
        reviewer_id: str,
        comment: str,
        now: datetime,
    ) -> None:
        prev = decision.decision_status
        decision.decision_status = new_status
        session.add(
            DecisionHistory(
                id=uuid4(),
                decision_id=decision.id,
                machine_id=decision.machine_id,
                previous_status=prev,
                new_status=new_status,
                changed_by=reviewer_id,
                note=comment,
                recorded_at=now,
            )
        )
        if approval_status is not None:
            rec = (
                await session.execute(
                    select(ApprovalRecord).where(ApprovalRecord.decision_id == decision.id)
                )
            ).scalar_one_or_none()
            if rec is not None:
                rec.status = approval_status
                rec.reviewed_by = reviewer_id
                rec.reviewed_at = now
                rec.review_comment = comment

    async def _acknowledge_message(self, session: AsyncSession, message_id: UUID) -> None:
        msg = await session.get(AgentMessage, message_id)
        if msg is not None and msg.status == "published":
            msg.status = "acknowledged"

    def _build_status_message(
        self,
        workflow: ExecutionWorkflow,
        message_type: str,
        priority: str,
        extra: Dict[str, Any],
        now: datetime,
    ) -> AgentMessage:
        return AgentMessage(
            message_id=uuid4(),
            sender_agent=self._config.agent_name,
            receiver_agent=self._config.feedback_receiver_agent,
            message_type=message_type,
            machine_id=workflow.machine_id,
            timestamp=now,
            priority=priority if priority in ("low", "medium", "high", "critical") else "medium",
            payload={
                "workflow_id": str(workflow.id),
                "source_decision_id": str(workflow.source_decision_id),
                "current_state": workflow.current_state,
                "execution_mode": self._adapter.execution_mode,
                **extra,
            },
            status="published",
        )

    async def _bump_state_counters(
        self,
        session: AsyncSession,
        now: datetime,
        consumed: bool = False,
        created: bool = False,
        approval_requested: bool = False,
        approval_granted: bool = False,
        approval_rejected: bool = False,
        execution_succeeded: bool = False,
        execution_failed: bool = False,
        published: bool = False,
    ) -> None:
        state = await session.get(OrchestrationAgentState, 1)
        if state is None:
            state = OrchestrationAgentState(
                id=1,
                is_running=self.is_running,
                execution_mode=self._adapter.execution_mode,
                updated_at=now,
            )
            session.add(state)
        if consumed:
            state.messages_consumed += 1
        if created:
            state.workflows_created += 1
        if approval_requested:
            state.approvals_requested += 1
        if approval_granted:
            state.approvals_granted += 1
        if approval_rejected:
            state.approvals_rejected += 1
        if execution_succeeded:
            state.executions_succeeded += 1
        if execution_failed:
            state.executions_failed += 1
        if published:
            state.messages_published += 1
        state.last_processed_at = now
        state.updated_at = now

    async def get_status(self) -> Dict[str, Any]:
        async with self._session_factory() as session:
            state = await session.get(OrchestrationAgentState, 1)
            awaiting = (
                await session.execute(
                    select(func.count(ExecutionWorkflow.id)).where(
                        ExecutionWorkflow.current_state == "awaiting_approval"
                    )
                )
            ).scalar_one()

            if state is None:
                return {
                    "is_running": self.is_running,
                    "execution_mode": self._adapter.execution_mode,
                    "started_at": None,
                    "stopped_at": None,
                    "last_processed_at": None,
                    "messages_consumed": 0,
                    "workflows_created": 0,
                    "approvals_requested": 0,
                    "approvals_granted": 0,
                    "approvals_rejected": 0,
                    "executions_succeeded": 0,
                    "executions_failed": 0,
                    "messages_published": 0,
                    "awaiting_approval_count": awaiting,
                    "queue_depth": self._queue.qsize(),
                }

            return {
                "is_running": state.is_running and self.is_running,
                "execution_mode": state.execution_mode,
                "started_at": state.started_at,
                "stopped_at": state.stopped_at,
                "last_processed_at": state.last_processed_at,
                "messages_consumed": state.messages_consumed,
                "workflows_created": state.workflows_created,
                "approvals_requested": state.approvals_requested,
                "approvals_granted": state.approvals_granted,
                "approvals_rejected": state.approvals_rejected,
                "executions_succeeded": state.executions_succeeded,
                "executions_failed": state.executions_failed,
                "messages_published": state.messages_published,
                "awaiting_approval_count": awaiting,
                "queue_depth": self._queue.qsize(),
            }

    async def get_statistics(self) -> Dict[str, Any]:
        async with self._session_factory() as session:
            total_wf = (
                await session.execute(select(func.count(ExecutionWorkflow.id)))
            ).scalar_one()
            state_rows = (
                await session.execute(
                    select(
                        ExecutionWorkflow.current_state, func.count(ExecutionWorkflow.id)
                    ).group_by(ExecutionWorkflow.current_state)
                )
            ).all()
            machine_rows = (
                await session.execute(
                    select(
                        ExecutionWorkflow.machine_id, func.count(ExecutionWorkflow.id)
                    ).group_by(ExecutionWorkflow.machine_id)
                )
            ).all()
            pending_approvals = (
                await session.execute(
                    select(func.count(WorkflowApprovalRequest.id)).where(
                        WorkflowApprovalRequest.approval_status == "pending"
                    )
                )
            ).scalar_one()
            total_execs = (
                await session.execute(select(func.count(ExecutionRecord.id)))
            ).scalar_one()
            succ_execs = (
                await session.execute(
                    select(func.count(ExecutionRecord.id)).where(ExecutionRecord.success.is_(True))
                )
            ).scalar_one()
            return {
                "total_workflows": total_wf,
                "by_state": {s: c for s, c in state_rows},
                "pending_approvals": pending_approvals,
                "total_executions": total_execs,
                "successful_executions": succ_execs,
                "failed_executions": total_execs - succ_execs,
                "by_machine": {m: c for m, c in machine_rows},
                "execution_mode": self._adapter.execution_mode,
            }

    @staticmethod
    def _basic_wf_event(workflow: ExecutionWorkflow) -> Dict[str, Any]:
        return {
            "workflow_id": str(workflow.id),
            "source_decision_id": str(workflow.source_decision_id),
            "machine_id": workflow.machine_id,
            "current_state": workflow.current_state,
            "requires_human_approval": workflow.requires_human_approval,
            "updated_at": workflow.updated_at.isoformat(),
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

    async def summarize_workflow_with_ai(
        self,
        workflow: ExecutionWorkflow,
    ) -> Optional[Dict[str, Any]]:
        """Optional Nemotron summary of workflow & simulated outcome; never executes or bypasses HIL."""
        if self._nemotron is None or not self._nemotron.client.settings.nvidia_ai_enabled:
            return None
        ctx = FactoryReasoningContext(
            machine_id=workflow.machine_id,
            workflow_summary={
                "workflow_id": str(workflow.id),
                "current_state": workflow.current_state,
                "requires_human_approval": workflow.requires_human_approval,
                "recommended_action": workflow.recommended_action,
                "execution_result": workflow.execution_result,
            },
            focus_question="Summarize workflow state, approval governance, and simulated outcomes.",
        )
        out = await self._nemotron.reason(ctx, allow_fallback=True)
        return out.model_dump(mode="json")
