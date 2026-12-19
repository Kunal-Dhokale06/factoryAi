"""Create Phase 5 operational decisions, evidence, rules, approvals, history, and agent state.

Revision ID: 0004_phase5_decision_agent
Revises: 0003_phase4_predictive_agent
Create Date: 2026-12-18
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0004_phase5_decision_agent"
down_revision: Union[str, None] = "0003_phase4_predictive_agent"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.create_table(
        "operational_decisions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("machine_name", sa.String(length=128), nullable=False),
        sa.Column("decision_category", sa.String(length=64), nullable=False),
        sa.Column("decision_priority", sa.String(length=16), nullable=False),
        sa.Column("priority_score", sa.Float(), nullable=False),
        sa.Column("priority_breakdown", json_type, nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("reasoning_explanation", sa.Text(), nullable=False),
        sa.Column("requires_human_approval", sa.Boolean(), nullable=False),
        sa.Column(
            "decision_status",
            sa.String(length=32),
            nullable=False,
            server_default="pending_approval",
        ),
        sa.Column("has_conflict", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("conflict_details", json_type, nullable=True),
        sa.Column("source_agent_messages", json_type, nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_operational_decisions_machine_id", "operational_decisions", ["machine_id"])
    op.create_index(
        "ix_operational_decisions_decision_category", "operational_decisions", ["decision_category"]
    )
    op.create_index(
        "ix_operational_decisions_decision_priority", "operational_decisions", ["decision_priority"]
    )
    op.create_index(
        "ix_operational_decisions_requires_human_approval",
        "operational_decisions",
        ["requires_human_approval"],
    )
    op.create_index(
        "ix_operational_decisions_decision_status", "operational_decisions", ["decision_status"]
    )
    op.create_index("ix_operational_decisions_created_at", "operational_decisions", ["created_at"])
    op.create_index(
        "ix_op_decisions_machine_ts", "operational_decisions", ["machine_id", "created_at"]
    )
    op.create_index(
        "ix_op_decisions_priority_status",
        "operational_decisions",
        ["decision_priority", "decision_status"],
    )
    op.create_index(
        "ix_op_decisions_fingerprint", "operational_decisions", ["machine_id", "input_fingerprint"]
    )

    op.create_table(
        "decision_evidence",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "decision_id",
            sa.Uuid(),
            sa.ForeignKey("operational_decisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("evidence_type", sa.String(length=64), nullable=False),
        sa.Column("source_id", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("details", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_decision_evidence_decision_id", "decision_evidence", ["decision_id"])
    op.create_index("ix_decision_evidence_machine_id", "decision_evidence", ["machine_id"])

    op.create_table(
        "rule_evaluation_results",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "decision_id",
            sa.Uuid(),
            sa.ForeignKey("operational_decisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rule_id", sa.String(length=64), nullable=False),
        sa.Column("rule_name", sa.String(length=128), nullable=False),
        sa.Column("matched", sa.Boolean(), nullable=False),
        sa.Column("priority_impact", sa.String(length=32), nullable=False),
        sa.Column("requires_human_approval", sa.Boolean(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_rule_eval_decision_id", "rule_evaluation_results", ["decision_id"])
    op.create_index("ix_rule_eval_rule_matched", "rule_evaluation_results", ["rule_id", "matched"])

    op.create_table(
        "approval_records",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "decision_id",
            sa.Uuid(),
            sa.ForeignKey("operational_decisions.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("approval_reason", sa.Text(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by", sa.String(length=128), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_comment", sa.Text(), nullable=True),
    )
    op.create_index("ix_approval_records_machine_id", "approval_records", ["machine_id"])
    op.create_index("ix_approval_records_status", "approval_records", ["status"])
    op.create_index(
        "ix_approval_records_status_req", "approval_records", ["status", "requested_at"]
    )

    op.create_table(
        "decision_history",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "decision_id",
            sa.Uuid(),
            sa.ForeignKey("operational_decisions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("changed_by", sa.String(length=128), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_decision_history_decision_ts", "decision_history", ["decision_id", "recorded_at"])
    op.create_index("ix_decision_history_machine_ts", "decision_history", ["machine_id", "recorded_at"])

    op.create_table(
        "decision_agent_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("is_running", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("monitoring_messages_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("predictive_messages_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("decisions_generated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("approvals_requested", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("conflicts_detected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("messages_published", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("decision_agent_state")
    op.drop_index("ix_decision_history_machine_ts", table_name="decision_history")
    op.drop_index("ix_decision_history_decision_ts", table_name="decision_history")
    op.drop_table("decision_history")
    op.drop_index("ix_approval_records_status_req", table_name="approval_records")
    op.drop_index("ix_approval_records_status", table_name="approval_records")
    op.drop_index("ix_approval_records_machine_id", table_name="approval_records")
    op.drop_table("approval_records")
    op.drop_index("ix_rule_eval_rule_matched", table_name="rule_evaluation_results")
    op.drop_index("ix_rule_eval_decision_id", table_name="rule_evaluation_results")
    op.drop_table("rule_evaluation_results")
    op.drop_index("ix_decision_evidence_machine_id", table_name="decision_evidence")
    op.drop_index("ix_decision_evidence_decision_id", table_name="decision_evidence")
    op.drop_table("decision_evidence")
    op.drop_index("ix_op_decisions_fingerprint", table_name="operational_decisions")
    op.drop_index("ix_op_decisions_priority_status", table_name="operational_decisions")
    op.drop_index("ix_op_decisions_machine_ts", table_name="operational_decisions")
    op.drop_index("ix_operational_decisions_created_at", table_name="operational_decisions")
    op.drop_index("ix_operational_decisions_decision_status", table_name="operational_decisions")
    op.drop_index(
        "ix_operational_decisions_requires_human_approval", table_name="operational_decisions"
    )
    op.drop_index("ix_operational_decisions_decision_priority", table_name="operational_decisions")
    op.drop_index("ix_operational_decisions_decision_category", table_name="operational_decisions")
    op.drop_index("ix_operational_decisions_machine_id", table_name="operational_decisions")
    op.drop_table("operational_decisions")
