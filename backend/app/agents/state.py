"""Shared agent state and standardized inter-agent communication contracts."""

from __future__ import annotations

from datetime import datetime
from operator import add
from typing import Annotated, Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import TypedDict

AgentName = Literal[
    "monitoring_agent",
    "predictive_intelligence_agent",
    "decision_making_agent",
    "execution_orchestration_agent",
]
MessagePriority = Literal["low", "medium", "high", "critical"]
MessageStatus = Literal["published", "delivered", "acknowledged", "failed"]


class AgentMessageContract(BaseModel):
    """Standardized inter-agent message schema per Phase 1 & Phase 3 architecture."""

    model_config = ConfigDict(from_attributes=True)

    message_id: UUID
    sender_agent: str
    receiver_agent: str
    message_type: str
    machine_id: str
    timestamp: datetime
    priority: MessagePriority
    payload: Dict[str, Any] = Field(default_factory=dict)
    status: str = "published"


class FactoryWorkflowState(TypedDict, total=False):
    """Shared LangGraph workflow state contract aligned with agent_communication.md."""

    workflow_run_id: str
    trigger_source: Literal["telemetry_stream", "manual_inspection", "scheduled_sweep"]
    machine_id: str
    line_id: str
    started_at: str
    telemetry_window: List[Dict[str, Any]]
    machine_profile: Dict[str, Any]
    anomaly_report: Optional[Dict[str, Any]]
    failure_prediction: Optional[Dict[str, Any]]
    operational_decision: Optional[Dict[str, Any]]
    hil_required: bool
    approval_status: Literal["NOT_REQUIRED", "PENDING", "APPROVED", "REJECTED", "EXPIRED"]
    approval_payload: Optional[Dict[str, Any]]
    execution_result: Optional[Dict[str, Any]]
    agent_messages: Annotated[List[Dict[str, Any]], add]
    errors: Annotated[List[Dict[str, Any]], add]
    current_stage: str
