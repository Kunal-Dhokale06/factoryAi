"""SQLAlchemy ORM models for the Phase 3 Monitoring Agent and inter-agent messages."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional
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


class MonitoringFinding(Base):
    """Persisted anomaly finding detected by the Monitoring Agent."""

    __tablename__ = "monitoring_findings"
    __table_args__ = (
        Index("ix_monitoring_findings_machine_status", "machine_id", "status"),
        Index("ix_monitoring_findings_sev_status", "severity", "status"),
        Index("ix_monitoring_findings_dedup_key", "machine_id", "sensor_name", "anomaly_type", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    machine_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("factory_machines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    machine_name: Mapped[str] = mapped_column(String(128), nullable=False)
    sensor_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    observed_value: Mapped[float] = mapped_column(Float, nullable=False)
    expected_operating_range: Mapped[Dict[str, Any]] = mapped_column(
        JSONVariant, nullable=False, default=dict
    )
    anomaly_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_method: Mapped[str] = mapped_column(
        String(32), nullable=False, default="deterministic_rule_based"
    )
    detection_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )
    last_observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_next_investigation: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active", index=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    related_event_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("factory_events.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )


class AgentMessage(Base):
    """Standardized inter-agent communication message persisted for audit & handoff."""

    __tablename__ = "agent_messages"
    __table_args__ = (
        Index("ix_agent_messages_receiver_status", "receiver_agent", "status"),
        Index("ix_agent_messages_machine_ts", "machine_id", "timestamp"),
    )

    message_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    sender_agent: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    receiver_agent: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    message_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    machine_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("factory_machines.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    finding_id: Mapped[Optional[UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("monitoring_findings.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )
    priority: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSONVariant, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="published", index=True)

    finding: Mapped[Optional["MonitoringFinding"]] = relationship()


class MonitoringAgentState(Base):
    """Persistent singleton operational state for the Monitoring Agent."""

    __tablename__ = "monitoring_agent_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    is_running: Mapped[bool] = mapped_column(nullable=False, default=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    readings_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    anomalies_detected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    messages_published: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
