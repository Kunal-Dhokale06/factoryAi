"""SQLAlchemy ORM models for Phase 6 Execution & Orchestration Agent."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base

JSONVariant = JSON().with_variant(JSONB(), "postgresql")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ExecutionWorkflow(Base):
    """Stateful workflow coordinating decision validation, approval, and safe execution."""

    __tablename__ = "execution_workflows"
    __table_args__ = (
        Index("ix_exec_workflows_machine_state", "machine_id", "current_state"),
        Index("ix_exec_workflows_created_at", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    source_decision_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("operational_decisions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    source_message_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_messages.message_id", ondelete="SET NULL"),
        nullable=True,
    )
    machine_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("factory_machines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    current_state: Mapped[str] = mapped_column(
        String(32), nullable=False, default="received", index=True
    )
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    action_plan: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONVariant, nullable=False, default=list
    )
    requires_human_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)
    execution_result: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONVariant, nullable=True)

    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    approval_request: Mapped[Optional["WorkflowApprovalRequest"]] = relationship(
        back_populates="workflow",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )
    executions: Mapped[List["ExecutionRecord"]] = relationship(
        back_populates="workflow",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    history_entries: Mapped[List["WorkflowHistory"]] = relationship(
        back_populates="workflow",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class WorkflowApprovalRequest(Base):
    """Human-in-the-loop approval request governing critical/disruptive workflows."""

    __tablename__ = "workflow_approval_requests"
    __table_args__ = (
        Index("ix_wf_approvals_status_exp", "approval_status", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    workflow_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("execution_workflows.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    decision_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("operational_decisions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    machine_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("factory_machines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    requested_action: Mapped[str] = mapped_column(Text, nullable=False)
    approval_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", index=True
    )
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reviewer_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    reviewer_comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    workflow: Mapped["ExecutionWorkflow"] = relationship(back_populates="approval_request")


class ExecutionRecord(Base):
    """Idempotent audit record for each simulated action executed by a workflow."""

    __tablename__ = "execution_records"
    __table_args__ = (
        Index("ix_exec_records_wf_ts", "workflow_id", "executed_at"),
        Index("ix_exec_records_machine_ts", "machine_id", "executed_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    workflow_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("execution_workflows.id", ondelete="CASCADE"),
        nullable=False,
    )
    machine_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("factory_machines.id", ondelete="CASCADE"),
        nullable=False,
    )
    action_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    execution_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="simulation")
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    input_parameters: Mapped[Dict[str, Any]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    result: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONVariant, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    error_details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    workflow: Mapped["ExecutionWorkflow"] = relationship(back_populates="executions")


class WorkflowHistory(Base):
    """Immutable state-transition audit log for ExecutionWorkflow."""

    __tablename__ = "workflow_history"
    __table_args__ = (
        Index("ix_wf_history_wf_ts", "workflow_id", "recorded_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    workflow_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("execution_workflows.id", ondelete="CASCADE"),
        nullable=False,
    )
    machine_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("factory_machines.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_state: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    to_state: Mapped[str] = mapped_column(String(32), nullable=False)
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    workflow: Mapped["ExecutionWorkflow"] = relationship(back_populates="history_entries")


class OrchestrationAgentState(Base):
    """Persistent singleton operational state for the Execution & Orchestration Agent."""

    __tablename__ = "orchestration_agent_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    is_running: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    execution_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="simulation")
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_processed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    messages_consumed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    workflows_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    approvals_requested: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    approvals_granted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    approvals_rejected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    executions_succeeded: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    executions_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    messages_published: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
