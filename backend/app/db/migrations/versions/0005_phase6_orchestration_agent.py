"""Create Phase 6 execution workflows, approval requests, execution records, history, and state.

Revision ID: 0005_phase6_orchestration_agent
Revises: 0004_phase5_decision_agent
Create Date: 2026-12-18
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005_phase6_orchestration_agent"
down_revision: Union[str, None] = "0004_phase5_decision_agent"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.create_table(
        "execution_workflows",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "source_decision_id",
            sa.Uuid(),
            sa.ForeignKey("operational_decisions.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "source_message_id",
            sa.Uuid(),
            sa.ForeignKey("agent_messages.message_id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("current_state", sa.String(length=32), nullable=False, server_default="received"),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("action_plan", json_type, nullable=False),
        sa.Column("requires_human_approval", sa.Boolean(), nullable=False),
        sa.Column("execution_result", json_type, nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_retries", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_execution_workflows_machine_id", "execution_workflows", ["machine_id"])
    op.create_index(
        "ix_execution_workflows_current_state", "execution_workflows", ["current_state"]
    )
    op.create_index(
        "ix_execution_workflows_requires_human_approval",
        "execution_workflows",
        ["requires_human_approval"],
    )
    op.create_index(
        "ix_exec_workflows_machine_state",
        "execution_workflows",
        ["machine_id", "current_state"],
    )
    op.create_index("ix_exec_workflows_created_at", "execution_workflows", ["created_at"])

    op.create_table(
        "workflow_approval_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.Uuid(),
            sa.ForeignKey("execution_workflows.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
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
        sa.Column("requested_action", sa.Text(), nullable=False),
        sa.Column("approval_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewer_id", sa.String(length=128), nullable=True),
        sa.Column("reviewer_comment", sa.Text(), nullable=True),
    )
    op.create_index(
        "ix_workflow_approval_requests_machine_id", "workflow_approval_requests", ["machine_id"]
    )
    op.create_index(
        "ix_workflow_approval_requests_approval_status",
        "workflow_approval_requests",
        ["approval_status"],
    )
    op.create_index(
        "ix_wf_approvals_status_exp",
        "workflow_approval_requests",
        ["approval_status", "expires_at"],
    )

    op.create_table(
        "execution_records",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.Uuid(),
            sa.ForeignKey("execution_workflows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action_name", sa.String(length=64), nullable=False),
        sa.Column("execution_mode", sa.String(length=32), nullable=False, server_default="simulation"),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False, unique=True),
        sa.Column("input_parameters", json_type, nullable=False),
        sa.Column("result", json_type, nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_execution_records_action_name", "execution_records", ["action_name"])
    op.create_index("ix_exec_records_wf_ts", "execution_records", ["workflow_id", "executed_at"])
    op.create_index("ix_exec_records_machine_ts", "execution_records", ["machine_id", "executed_at"])

    op.create_table(
        "workflow_history",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.Uuid(),
            sa.ForeignKey("execution_workflows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("from_state", sa.String(length=32), nullable=True),
        sa.Column("to_state", sa.String(length=32), nullable=False),
        sa.Column("actor", sa.String(length=128), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_wf_history_wf_ts", "workflow_history", ["workflow_id", "recorded_at"])

    op.create_table(
        "orchestration_agent_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("is_running", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("execution_mode", sa.String(length=32), nullable=False, server_default="simulation"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("messages_consumed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("workflows_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("approvals_requested", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("approvals_granted", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("approvals_rejected", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("executions_succeeded", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("executions_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("messages_published", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("orchestration_agent_state")
    op.drop_index("ix_wf_history_wf_ts", table_name="workflow_history")
    op.drop_table("workflow_history")
    op.drop_index("ix_exec_records_machine_ts", table_name="execution_records")
    op.drop_index("ix_exec_records_wf_ts", table_name="execution_records")
    op.drop_index("ix_execution_records_action_name", table_name="execution_records")
    op.drop_table("execution_records")
    op.drop_index("ix_wf_approvals_status_exp", table_name="workflow_approval_requests")
    op.drop_index(
        "ix_workflow_approval_requests_approval_status",
        table_name="workflow_approval_requests",
    )
    op.drop_index(
        "ix_workflow_approval_requests_machine_id", table_name="workflow_approval_requests"
    )
    op.drop_table("workflow_approval_requests")
    op.drop_index("ix_exec_workflows_created_at", table_name="execution_workflows")
    op.drop_index("ix_exec_workflows_machine_state", table_name="execution_workflows")
    op.drop_index(
        "ix_execution_workflows_requires_human_approval", table_name="execution_workflows"
    )
    op.drop_index("ix_execution_workflows_current_state", table_name="execution_workflows")
    op.drop_index("ix_execution_workflows_machine_id", table_name="execution_workflows")
    op.drop_table("execution_workflows")
