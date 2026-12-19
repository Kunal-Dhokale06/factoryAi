"""Pydantic v2 schemas for Phase 4 Predictive Intelligence Agent."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.agents.state import AgentMessageContract

RiskLevel = Literal["low", "medium", "high", "critical"]
RecommendationPriority = Literal["low", "medium", "high", "urgent"]


class SensorTrendIndicator(BaseModel):
    """Historical and trend statistics calculated for one machine sensor."""

    sensor_name: str
    unit: str = ""
    current_value: float
    historical_avg: float
    min_value: float
    max_value: float
    std_dev: float
    rate_of_change_per_min: float
    recent_trend: Literal["increasing", "decreasing", "stable", "volatile", "insufficient_data"]
    sample_count: int


class FailurePatternResponse(BaseModel):
    """Detected historical/temporal failure pattern."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    pattern_type: str
    severity_signal: str
    affected_sensors: List[str]
    evidence: Dict[str, Any]
    explanation: str
    detected_at: datetime


class MaintenanceRecommendationResponse(BaseModel):
    """Predictive maintenance recommendation (pending Decision-Making Agent evaluation)."""

    model_config = ConfigDict(from_attributes=True)

    recommendation_id: UUID = Field(validation_alias="id")
    assessment_id: UUID
    machine_id: str
    potential_failure: str
    risk_level: RiskLevel
    evidence: Dict[str, Any]
    recommended_maintenance_action: str
    priority: RecommendationPriority
    suggested_inspection_urgency: str
    reason: str
    status: str
    created_at: datetime


class PredictiveAssessmentResponse(BaseModel):
    """Full predictive risk assessment including patterns and recommendations."""

    model_config = ConfigDict(from_attributes=True)

    assessment_id: UUID = Field(validation_alias="id")
    machine_id: str
    machine_name: str
    failure_risk_score: float
    risk_level: RiskLevel
    potential_failure_category: str
    scoring_methodology: str
    data_sufficiency: str
    analysis_window_minutes: int
    supporting_sensor_evidence: Dict[str, Any]
    contributing_anomalies: List[Dict[str, Any]]
    score_breakdown: Dict[str, float]
    explanation: str
    recommended_action: str
    source_finding_id: Optional[UUID] = None
    source_message_id: Optional[UUID] = None
    prediction_timestamp: datetime
    patterns: List[FailurePatternResponse] = Field(default_factory=list)
    recommendations: List[MaintenanceRecommendationResponse] = Field(default_factory=list)


class PredictiveAgentStatusResponse(BaseModel):
    """Operational status of the Predictive Intelligence Agent."""

    is_running: bool
    started_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    last_processed_at: Optional[datetime] = None
    messages_consumed: int
    assessments_generated: int
    recommendations_generated: int
    messages_published: int
    queue_depth: int = 0


class PredictiveAgentActionResponse(BaseModel):
    """Start/stop action response for Predictive Intelligence Agent."""

    message: str
    status: PredictiveAgentStatusResponse


class PredictiveStatisticsResponse(BaseModel):
    """Aggregated predictive assessment and recommendation statistics."""

    total_assessments: int
    total_patterns_detected: int
    total_recommendations: int
    by_risk_level: Dict[str, int]
    by_failure_category: Dict[str, int]
    by_machine: Dict[str, int]
    messages_consumed: int
    messages_published: int


class PredictiveMessagesResponse(BaseModel):
    """List of AgentMessage records published by Predictive Intelligence Agent."""

    count: int
    messages: List[AgentMessageContract]
