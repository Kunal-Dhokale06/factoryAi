"""Pydantic v2 schemas for Phase 5 Decision-Making Agent."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agents.state import AgentMessageContract

DecisionPriority = Literal["low", "medium", "high", "critical"]
DecisionStatus = Literal[
    "pending_approval",
    "approved",
    "rejected",
    "executed",
    "completed",
    "cancelled",
]


class DecisionEvidenceResponse(BaseModel):
    """Supporting evidence attached to an operational decision."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    evidence_type: str
    source_id: str
    summary: str
    details: Dict[str, Any]
    created_at: datetime


class RuleEvaluationResponse(BaseModel):
    """Audit record of a business rule evaluation."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    rule_id: str
    rule_name: str
    matched: bool
    priority_impact: str
    requires_human_approval: bool
    rationale: str
    evaluated_at: datetime


class ApprovalRecordResponse(BaseModel):
    """Human approval workflow record for critical/disruptive decisions."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    decision_id: UUID
    machine_id: str
    status: str
    approval_reason: str
    requested_at: datetime
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    review_comment: Optional[str] = None


class DecisionHistoryResponse(BaseModel):
    """Lifecycle audit entry for a decision."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    decision_id: UUID
    machine_id: str
    previous_status: Optional[str] = None
    new_status: str
    changed_by: str
    note: str
    recorded_at: datetime


class OperationalDecisionResponse(BaseModel):
    """Full operational decision emitted by the Decision-Making Agent."""

    model_config = ConfigDict(from_attributes=True)

    decision_id: UUID = Field(validation_alias="id")
    machine_id: str
    machine_name: str
    decision_category: str
    decision_priority: DecisionPriority
    priority_score: float
    priority_breakdown: Dict[str, float]
    recommended_action: str
    reasoning_explanation: str
    requires_human_approval: bool
    decision_status: DecisionStatus
    has_conflict: bool
    conflict_details: Optional[Dict[str, Any]] = None
    source_agent_messages: List[Dict[str, Any]] = Field(default_factory=list)
    created_at: datetime

    evidence_items: List[DecisionEvidenceResponse] = Field(default_factory=list)
    rule_evaluations: List[RuleEvaluationResponse] = Field(default_factory=list)
    approval_record: Optional[ApprovalRecordResponse] = None
    history_entries: List[DecisionHistoryResponse] = Field(default_factory=list)


class BusinessRuleInfo(BaseModel):
    """Public metadata describing a configurable business rule."""

    rule_id: str
    rule_name: str
    description: str
    enabled: bool
    default_priority_impact: str
    requires_human_approval: bool


class DecisionRulesResponse(BaseModel):
    """Active configurable business rules and priority weights."""

    rules: List[BusinessRuleInfo]
    priority_weights: Dict[str, float]
    thresholds: Dict[str, Any]


class DecisionAgentStatusResponse(BaseModel):
    """Operational status of the Decision-Making Agent."""

    is_running: bool
    started_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    last_processed_at: Optional[datetime] = None
    monitoring_messages_received: int
    predictive_messages_received: int
    decisions_generated: int
    approvals_requested: int
    conflicts_detected: int
    messages_published: int
    pending_approvals_count: int = 0
    queue_depth: int = 0


class DecisionAgentActionResponse(BaseModel):
    """Start/stop response for Decision-Making Agent."""

    message: str
    status: DecisionAgentStatusResponse


class DecisionStatisticsResponse(BaseModel):
    """Aggregated operational decision, approval, and conflict statistics."""

    total_decisions: int
    pending_approval_decisions: int
    approved_decisions: int
    conflicts_detected: int
    by_priority: Dict[str, int]
    by_category: Dict[str, int]
    by_machine: Dict[str, int]
    messages_published: int


class DecisionMessagesResponse(BaseModel):
    """Published AgentMessage records addressed to Execution & Orchestration Agent."""

    count: int
    messages: List[AgentMessageContract]
