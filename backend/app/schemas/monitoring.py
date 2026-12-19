"""Pydantic v2 schemas for Monitoring Agent status, findings, statistics, and messages."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agents.state import AgentMessageContract

FindingStatus = Literal["active", "resolved"]
FindingSeverity = Literal["warning", "high", "critical"]


class MonitoringFindingResponse(BaseModel):
    """Structured anomaly finding emitted by the Monitoring Agent."""

    model_config = ConfigDict(from_attributes=True)

    anomaly_id: UUID = Field(validation_alias="id")
    machine_id: str
    machine_name: str
    sensor_name: str
    observed_value: float
    expected_operating_range: Dict[str, Any]
    anomaly_type: str
    severity: FindingSeverity
    confidence_score: float
    confidence_method: str
    detection_timestamp: datetime
    last_observed_at: datetime
    occurrence_count: int
    explanation: str
    recommended_next_investigation: str
    status: FindingStatus
    resolved_at: Optional[datetime] = None
    related_event_id: Optional[UUID] = None


class MonitoringAgentStatusResponse(BaseModel):
    """Operational status of the Monitoring Agent."""

    is_running: bool
    started_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    last_processed_at: Optional[datetime] = None
    readings_processed: int
    anomalies_detected: int
    messages_published: int
    active_findings_count: int = 0
    queue_depth: int = 0


class MonitoringAgentActionResponse(BaseModel):
    """Response for start/stop Monitoring Agent lifecycle actions."""

    message: str
    status: MonitoringAgentStatusResponse


class MonitoringStatisticsResponse(BaseModel):
    """Aggregated monitoring findings and communication statistics."""

    total_findings: int
    active_findings: int
    resolved_findings: int
    by_severity: Dict[str, int]
    by_machine: Dict[str, int]
    by_anomaly_type: Dict[str, int]
    total_messages_published: int
    readings_processed: int


class MonitoringMessagesResponse(BaseModel):
    """Paginated list of published inter-agent messages."""

    count: int
    messages: List[AgentMessageContract]
