"""Create Phase 2 smart factory simulator tables.

Revision ID: 0001_phase2_simulator_tables
Revises:
Create Date: 2026-12-18
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_phase2_simulator_tables"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

    op.create_table(
        "factory_machines",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("machine_type", sa.String(length=64), nullable=False),
        sa.Column("line_id", sa.String(length=64), nullable=False, server_default="LINE-A"),
        sa.Column("usd_prim_path", sa.String(length=255), nullable=False, unique=True),
        sa.Column("operating_status", sa.String(length=32), nullable=False, server_default="running"),
        sa.Column("health_status", sa.String(length=32), nullable=False, server_default="healthy"),
        sa.Column("health_score", sa.Float(), nullable=False, server_default="100.0"),
        sa.Column("production_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sensor_config", json_type, nullable=False),
        sa.Column("latest_readings", json_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "sensor_readings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("operating_status", sa.String(length=32), nullable=False),
        sa.Column("production_count", sa.Integer(), nullable=False),
        sa.Column("health_score", sa.Float(), nullable=False),
        sa.Column("readings", json_type, nullable=False),
        sa.Column("quality_flag", sa.String(length=16), nullable=False, server_default="VALID"),
    )
    op.create_index("ix_sensor_readings_machine_id", "sensor_readings", ["machine_id"])
    op.create_index("ix_sensor_readings_timestamp", "sensor_readings", ["timestamp"])
    op.create_index(
        "ix_sensor_readings_machine_ts", "sensor_readings", ["machine_id", "timestamp"]
    )

    op.create_table(
        "factory_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "machine_id",
            sa.String(length=64),
            sa.ForeignKey("factory_machines.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("sensor_name", sa.String(length=64), nullable=False),
        sa.Column("observed_value", sa.Float(), nullable=False),
        sa.Column("normal_operating_range", json_type, nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("event_description", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_factory_events_machine_id", "factory_events", ["machine_id"])
    op.create_index("ix_factory_events_event_type", "factory_events", ["event_type"])
    op.create_index("ix_factory_events_severity", "factory_events", ["severity"])
    op.create_index("ix_factory_events_timestamp", "factory_events", ["timestamp"])
    op.create_index("ix_factory_events_is_active", "factory_events", ["is_active"])
    op.create_index("ix_factory_events_machine_ts", "factory_events", ["machine_id", "timestamp"])
    op.create_index("ix_factory_events_active_sev", "factory_events", ["is_active", "severity"])

    op.create_table(
        "simulation_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("is_running", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("tick_interval_seconds", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("tick_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_tick_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("active_faults", json_type, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("simulation_state")
    op.drop_index("ix_factory_events_active_sev", table_name="factory_events")
    op.drop_index("ix_factory_events_machine_ts", table_name="factory_events")
    op.drop_index("ix_factory_events_is_active", table_name="factory_events")
    op.drop_index("ix_factory_events_timestamp", table_name="factory_events")
    op.drop_index("ix_factory_events_severity", table_name="factory_events")
    op.drop_index("ix_factory_events_event_type", table_name="factory_events")
    op.drop_index("ix_factory_events_machine_id", table_name="factory_events")
    op.drop_table("factory_events")
    op.drop_index("ix_sensor_readings_machine_ts", table_name="sensor_readings")
    op.drop_index("ix_sensor_readings_timestamp", table_name="sensor_readings")
    op.drop_index("ix_sensor_readings_machine_id", table_name="sensor_readings")
    op.drop_table("sensor_readings")
    op.drop_table("factory_machines")
