"""Pydantic v2 schemas for Phase 6 Execution & Orchestration Agent and Approvals."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

WorkflowState = Literal[
    "received",
    "validating",
    "awaiting_approval",
    "approved",
    "rejected",
    "executing",
    "completed",
    "failed",
    "cancelled",
]
ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "cancelled"]


class WorkflowApprovalRequestResponse(BaseModel):
    """Human approval request details.

    NOTE: reviewer_id is a prototype placeholder until full RBAC/auth is integrated.
    """

    model_config = ConfigDict(from_attributes=True)

    approval_id: UUID = Field(validation_alias="id")
    workflow_id: UUID
    decision_id: UUID
    machine_id: str
    requested_action: str
    approval_status: ApprovalStatus
    requested_at: datetime
    expires_at: datetime
    reviewed_at: Optional[datetime] = None
    reviewer_id: Optional[str] = None
    reviewer_comment: Optional[str] = None


class ApprovalDecisionRequest(BaseModel):
    """Request body for approving or rejecting an awaiting_approval workflow."""

    reviewer_id: str = Field(
        default="prototype_operator",
        min_length=2,
        max_length=128,
        description="Prototype reviewer identifier (no real auth integration yet).",
    )
    comment: Optional[str] = Field(default=None, max_length=2000)


class ExecutionRecordResponse(BaseModel):
    """Serialized simulated execution record."""

    model_config = ConfigDict(from_attributes=True)

    execution_id: UUID = Field(validation_alias="id")
    workflow_id: UUID
    machine_id: str
    action_name: str
    execution_mode: str
    idempotency_key: str
    input_parameters: Dict[str, Any]
    result: Optional[Dict[str, Any]] = None
    success: bool
    attempt_number: int
    error_details: Optional[str] = None
    executed_at: datetime


class WorkflowHistoryResponse(BaseModel):
    """Serialized state transition entry for a workflow."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workflow_id: UUID
    machine_id: str
    from_state: Optional[str] = None
    to_state: str
    actor: str
    note: str
    recorded_at: datetime


class ExecutionWorkflowResponse(BaseModel):
    """Full orchestration workflow response."""

    model_config = ConfigDict(from_attributes=True)

    workflow_id: UUID = Field(validation_alias="id")
    source_decision_id: UUID
    source_message_id: Optional[UUID] = None
    machine_id: str
    current_state: WorkflowState
    recommended_action: str
    action_plan: List[Dict[str, Any]]
    requires_human_approval: bool
    execution_result: Optional[Dict[str, Any]] = None
    retry_count: int
    max_retries: int
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    approval_request: Optional[WorkflowApprovalRequestResponse] = None
    executions: List[ExecutionRecordResponse] = Field(default_factory=list)
    history_entries: List[WorkflowHistoryResponse] = Field(default_factory=list)


class ApprovalResolutionResponse(BaseModel):
    """Response returned after approving or rejecting an approval request."""

    message: str
    approval: WorkflowApprovalRequestResponse
    workflow: ExecutionWorkflowResponse


class WorkflowCancelRequest(BaseModel):
    """Optional reason when cancelling a workflow."""

    actor: str = Field(default="prototype_operator", min_length=2, max_length=128)
    reason: str = Field(default="Cancelled via API.", max_length=1000)


class OrchestrationAgentStatusResponse(BaseModel):
    """Operational status of the Execution & Orchestration Agent."""

    is_running: bool
    execution_mode: str
    started_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    last_processed_at: Optional[datetime] = None
    messages_consumed: int
    workflows_created: int
    approvals_requested: int
    approvals_granted: int
    approvals_rejected: int
    executions_succeeded: int
    executions_failed: int
    messages_published: int
    awaiting_approval_count: int = 0
    queue_depth: int = 0


class OrchestrationAgentActionResponse(BaseModel):
    """Start/stop response for Execution & Orchestration Agent."""

    message: str
    status: OrchestrationAgentStatusResponse


class OrchestrationStatisticsResponse(BaseModel):
    """Aggregated workflow, approval, and execution statistics."""

    total_workflows: int
    by_state: Dict[str, int]
    pending_approvals: int
    total_executions: int
    successful_executions: int
    failed_executions: int
    by_machine: Dict[str, int]
    execution_mode: str
