"""Create Phase 3 monitoring agent findings, agent messages, and agent state tables.

Revision ID: 0002_phase3_monitoring_agent_tables
Revises: 0001_phase2_simulator_tables
Create Date: 2026-12-18
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_phase3_monitoring_agent"
down_revision: Union[str, None] = "0001_phase2_simulator_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.create_table(
        "monitoring_findings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("machine_name", sa.String(length=128), nullable=False),
        sa.Column("sensor_name", sa.String(length=64), nullable=False),
        sa.Column("observed_value", sa.Float(), nullable=False),
        sa.Column("expected_operating_range", json_type, nullable=False),
        sa.Column("anomaly_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column(
            "confidence_method",
            sa.String(length=32),
            nullable=False,
            server_default="deterministic_rule_based",
        ),
        sa.Column("detection_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("occurrence_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("recommended_next_investigation", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "related_event_id",
            sa.Uuid(),
            sa.ForeignKey("factory_events.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_monitoring_findings_machine_id", "monitoring_findings", ["machine_id"])
    op.create_index("ix_monitoring_findings_sensor_name", "monitoring_findings", ["sensor_name"])
    op.create_index("ix_monitoring_findings_anomaly_type", "monitoring_findings", ["anomaly_type"])
    op.create_index("ix_monitoring_findings_severity", "monitoring_findings", ["severity"])
    op.create_index(
        "ix_monitoring_findings_detection_timestamp",
        "monitoring_findings",
        ["detection_timestamp"],
    )
    op.create_index("ix_monitoring_findings_status", "monitoring_findings", ["status"])
    op.create_index(
        "ix_monitoring_findings_related_event_id", "monitoring_findings", ["related_event_id"]
    )
    op.create_index(
        "ix_monitoring_findings_machine_status",
        "monitoring_findings",
        ["machine_id", "status"],
    )
    op.create_index(
        "ix_monitoring_findings_sev_status",
        "monitoring_findings",
        ["severity", "status"],
    )
    op.create_index(
        "ix_monitoring_findings_dedup_key",
        "monitoring_findings",
        ["machine_id", "sensor_name", "anomaly_type", "status"],
    )

    op.create_table(
        "agent_messages",
        sa.Column("message_id", sa.Uuid(), primary_key=True),
        sa.Column("sender_agent", sa.String(length=64), nullable=False),
        sa.Column("receiver_agent", sa.String(length=64), nullable=False),
        sa.Column("message_type", sa.String(length=64), nullable=False),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "finding_id",
            sa.Uuid(),
            sa.ForeignKey("monitoring_findings.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("payload", json_type, nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="published"),
    )
    op.create_index("ix_agent_messages_sender_agent", "agent_messages", ["sender_agent"])
    op.create_index("ix_agent_messages_receiver_agent", "agent_messages", ["receiver_agent"])
    op.create_index("ix_agent_messages_message_type", "agent_messages", ["message_type"])
    op.create_index("ix_agent_messages_machine_id", "agent_messages", ["machine_id"])
    op.create_index("ix_agent_messages_finding_id", "agent_messages", ["finding_id"])
    op.create_index("ix_agent_messages_timestamp", "agent_messages", ["timestamp"])
    op.create_index("ix_agent_messages_priority", "agent_messages", ["priority"])
    op.create_index("ix_agent_messages_status", "agent_messages", ["status"])
    op.create_index(
        "ix_agent_messages_receiver_status",
        "agent_messages",
        ["receiver_agent", "status"],
    )
    op.create_index(
        "ix_agent_messages_machine_ts",
        "agent_messages",
        ["machine_id", "timestamp"],
    )

    op.create_table(
        "monitoring_agent_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("is_running", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("readings_processed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("anomalies_detected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("messages_published", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("monitoring_agent_state")
    op.drop_index("ix_agent_messages_machine_ts", table_name="agent_messages")
    op.drop_index("ix_agent_messages_receiver_status", table_name="agent_messages")
    op.drop_index("ix_agent_messages_status", table_name="agent_messages")
    op.drop_index("ix_agent_messages_priority", table_name="agent_messages")
    op.drop_index("ix_agent_messages_timestamp", table_name="agent_messages")
    op.drop_index("ix_agent_messages_finding_id", table_name="agent_messages")
    op.drop_index("ix_agent_messages_machine_id", table_name="agent_messages")
    op.drop_index("ix_agent_messages_message_type", table_name="agent_messages")
    op.drop_index("ix_agent_messages_receiver_agent", table_name="agent_messages")
    op.drop_index("ix_agent_messages_sender_agent", table_name="agent_messages")
    op.drop_table("agent_messages")
    op.drop_index("ix_monitoring_findings_dedup_key", table_name="monitoring_findings")
    op.drop_index("ix_monitoring_findings_sev_status", table_name="monitoring_findings")
    op.drop_index("ix_monitoring_findings_machine_status", table_name="monitoring_findings")
    op.drop_index("ix_monitoring_findings_related_event_id", table_name="monitoring_findings")
    op.drop_index("ix_monitoring_findings_status", table_name="monitoring_findings")
    op.drop_index("ix_monitoring_findings_detection_timestamp", table_name="monitoring_findings")
    op.drop_index("ix_monitoring_findings_severity", table_name="monitoring_findings")
    op.drop_index("ix_monitoring_findings_anomaly_type", table_name="monitoring_findings")
    op.drop_index("ix_monitoring_findings_sensor_name", table_name="monitoring_findings")
    op.drop_index("ix_monitoring_findings_machine_id", table_name="monitoring_findings")
    op.drop_table("monitoring_findings")
