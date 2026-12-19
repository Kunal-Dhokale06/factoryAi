"""Create Phase 4 predictive assessments, failure patterns, recommendations, and agent state.

Revision ID: 0003_phase4_predictive_agent
Revises: 0002_phase3_monitoring_agent
Create Date: 2026-12-18
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_phase4_predictive_agent"
down_revision: Union[str, None] = "0002_phase3_monitoring_agent"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.create_table(
        "predictive_assessments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("machine_name", sa.String(length=128), nullable=False),
        sa.Column("failure_risk_score", sa.Float(), nullable=False),
        sa.Column("risk_level", sa.String(length=16), nullable=False),
        sa.Column("potential_failure_category", sa.String(length=128), nullable=False),
        sa.Column(
            "scoring_methodology",
            sa.String(length=64),
            nullable=False,
            server_default="deterministic_weighted_risk_model",
        ),
        sa.Column(
            "data_sufficiency",
            sa.String(length=32),
            nullable=False,
            server_default="sufficient",
        ),
        sa.Column("analysis_window_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("supporting_sensor_evidence", json_type, nullable=False),
        sa.Column("contributing_anomalies", json_type, nullable=False),
        sa.Column("score_breakdown", json_type, nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "source_finding_id",
            sa.Uuid(),
            sa.ForeignKey("monitoring_findings.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "source_message_id",
            sa.Uuid(),
            sa.ForeignKey("agent_messages.message_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("prediction_timestamp", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_predictive_assessments_machine_id", "predictive_assessments", ["machine_id"])
    op.create_index(
        "ix_predictive_assessments_prediction_timestamp",
        "predictive_assessments",
        ["prediction_timestamp"],
    )
    op.create_index(
        "ix_predictive_assessments_machine_ts",
        "predictive_assessments",
        ["machine_id", "prediction_timestamp"],
    )
    op.create_index("ix_predictive_assessments_risk_level", "predictive_assessments", ["risk_level"])
    op.create_index(
        "ix_predictive_assessments_fingerprint",
        "predictive_assessments",
        ["machine_id", "input_fingerprint"],
    )
    op.create_index(
        "ix_predictive_assessments_source_finding_id",
        "predictive_assessments",
        ["source_finding_id"],
    )
    op.create_index(
        "ix_predictive_assessments_source_message_id",
        "predictive_assessments",
        ["source_message_id"],
    )

    op.create_table(
        "failure_patterns",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "assessment_id",
            sa.Uuid(),
            sa.ForeignKey("predictive_assessments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("pattern_type", sa.String(length=64), nullable=False),
        sa.Column("severity_signal", sa.String(length=16), nullable=False),
        sa.Column("affected_sensors", json_type, nullable=False),
        sa.Column("evidence", json_type, nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_failure_patterns_assessment_id", "failure_patterns", ["assessment_id"])
    op.create_index("ix_failure_patterns_machine_id", "failure_patterns", ["machine_id"])
    op.create_index("ix_failure_patterns_pattern_type", "failure_patterns", ["pattern_type"])
    op.create_index("ix_failure_patterns_detected_at", "failure_patterns", ["detected_at"])
    op.create_index(
        "ix_failure_patterns_machine_ts", "failure_patterns", ["machine_id", "detected_at"]
    )

    op.create_table(
        "maintenance_recommendations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "assessment_id",
            sa.Uuid(),
            sa.ForeignKey("predictive_assessments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("potential_failure", sa.String(length=128), nullable=False),
        sa.Column("risk_level", sa.String(length=16), nullable=False),
        sa.Column("evidence", json_type, nullable=False),
        sa.Column("recommended_maintenance_action", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("suggested_inspection_urgency", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending_decision"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_maintenance_recommendations_assessment_id",
        "maintenance_recommendations",
        ["assessment_id"],
    )
    op.create_index(
        "ix_maintenance_recommendations_machine_id", "maintenance_recommendations", ["machine_id"]
    )
    op.create_index(
        "ix_maintenance_recommendations_risk_level", "maintenance_recommendations", ["risk_level"]
    )
    op.create_index(
        "ix_maintenance_recommendations_priority", "maintenance_recommendations", ["priority"]
    )
    op.create_index(
        "ix_maintenance_recommendations_status", "maintenance_recommendations", ["status"]
    )
    op.create_index(
        "ix_maintenance_recommendations_created_at", "maintenance_recommendations", ["created_at"]
    )
    op.create_index("ix_maint_recs_machine_ts", "maintenance_recommendations", ["machine_id", "created_at"])
    op.create_index("ix_maint_recs_priority_status", "maintenance_recommendations", ["priority", "status"])

    op.create_table(
        "predictive_agent_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("is_running", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("messages_consumed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("assessments_generated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("recommendations_generated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("messages_published", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("predictive_agent_state")
    op.drop_index("ix_maint_recs_priority_status", table_name="maintenance_recommendations")
    op.drop_index("ix_maint_recs_machine_ts", table_name="maintenance_recommendations")
    op.drop_index("ix_maintenance_recommendations_created_at", table_name="maintenance_recommendations")
    op.drop_index("ix_maintenance_recommendations_status", table_name="maintenance_recommendations")
    op.drop_index("ix_maintenance_recommendations_priority", table_name="maintenance_recommendations")
    op.drop_index("ix_maintenance_recommendations_risk_level", table_name="maintenance_recommendations")
    op.drop_index("ix_maintenance_recommendations_machine_id", table_name="maintenance_recommendations")
    op.drop_index(
        "ix_maintenance_recommendations_assessment_id", table_name="maintenance_recommendations"
    )
    op.drop_table("maintenance_recommendations")
    op.drop_index("ix_failure_patterns_machine_ts", table_name="failure_patterns")
    op.drop_index("ix_failure_patterns_detected_at", table_name="failure_patterns")
    op.drop_index("ix_failure_patterns_pattern_type", table_name="failure_patterns")
    op.drop_index("ix_failure_patterns_machine_id", table_name="failure_patterns")
    op.drop_index("ix_failure_patterns_assessment_id", table_name="failure_patterns")
    op.drop_table("failure_patterns")
    op.drop_index("ix_predictive_assessments_source_message_id", table_name="predictive_assessments")
    op.drop_index("ix_predictive_assessments_source_finding_id", table_name="predictive_assessments")
    op.drop_index("ix_predictive_assessments_fingerprint", table_name="predictive_assessments")
    op.drop_index("ix_predictive_assessments_risk_level", table_name="predictive_assessments")
    op.drop_index("ix_predictive_assessments_machine_ts", table_name="predictive_assessments")
    op.drop_index(
        "ix_predictive_assessments_prediction_timestamp", table_name="predictive_assessments"
    )
    op.drop_index("ix_predictive_assessments_machine_id", table_name="predictive_assessments")
    op.drop_table("predictive_assessments")
