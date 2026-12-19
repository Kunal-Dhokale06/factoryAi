"""SQLAlchemy ORM models for Phase 4 Predictive Intelligence Agent."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    Float,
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


class PredictiveAssessment(Base):
    """Persisted predictive risk assessment for a manufacturing machine."""

    __tablename__ = "predictive_assessments"
    __table_args__ = (
        Index("ix_predictive_assessments_machine_ts", "machine_id", "prediction_timestamp"),
        Index("ix_predictive_assessments_risk_level", "risk_level"),
        Index("ix_predictive_assessments_fingerprint", "machine_id", "input_fingerprint"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    machine_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("factory_machines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    machine_name: Mapped[str] = mapped_column(String(128), nullable=False)
    failure_risk_score: Mapped[float] = mapped_column(Float, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)  # low | medium | high | critical
    potential_failure_category: Mapped[str] = mapped_column(String(128), nullable=False)
    scoring_methodology: Mapped[str] = mapped_column(
        String(64), nullable=False, default="deterministic_weighted_risk_model"
    )
    data_sufficiency: Mapped[str] = mapped_column(String(32), nullable=False, default="sufficient")
    analysis_window_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)

    supporting_sensor_evidence: Mapped[Dict[str, Any]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    contributing_anomalies: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONVariant, nullable=False, default=list
    )
    score_breakdown: Mapped[Dict[str, float]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    source_finding_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("monitoring_findings.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    source_message_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("agent_messages.message_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    prediction_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )

    patterns: Mapped[List["FailurePattern"]] = relationship(
        back_populates="assessment",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    recommendations: Mapped[List["MaintenanceRecommendation"]] = relationship(
        back_populates="assessment",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class FailurePattern(Base):
    """Detected temporal or multi-sensor failure pattern supporting an assessment."""

    __tablename__ = "failure_patterns"
    __table_args__ = (
        Index("ix_failure_patterns_machine_ts", "machine_id", "detected_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    assessment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("predictive_assessments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    machine_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("factory_machines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pattern_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity_signal: Mapped[str] = mapped_column(String(16), nullable=False)
    affected_sensors: Mapped[List[str]] = mapped_column(JSONVariant, nullable=False, default=list)
    evidence: Mapped[Dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )

    assessment: Mapped["PredictiveAssessment"] = relationship(back_populates="patterns")


class MaintenanceRecommendation(Base):
    """Predictive maintenance recommendation queued for Phase 5 Decision-Making Agent."""

    __tablename__ = "maintenance_recommendations"
    __table_args__ = (
        Index("ix_maint_recs_machine_ts", "machine_id", "created_at"),
        Index("ix_maint_recs_priority_status", "priority", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    assessment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("predictive_assessments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    machine_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("factory_machines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    potential_failure: Mapped[str] = mapped_column(String(128), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    evidence: Mapped[Dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    recommended_maintenance_action: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    suggested_inspection_urgency: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending_decision", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )

    assessment: Mapped["PredictiveAssessment"] = relationship(back_populates="recommendations")


class PredictiveAgentState(Base):
    """Persistent singleton operational state for the Predictive Intelligence Agent."""

    __tablename__ = "predictive_agent_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    is_running: Mapped[bool] = mapped_column(nullable=False, default=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_processed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    messages_consumed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    assessments_generated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    recommendations_generated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    messages_published: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
