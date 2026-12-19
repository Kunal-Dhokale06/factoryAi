"""Configurable workflow states, retry/timeout policies, and safety boundaries."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Set


VALID_WORKFLOW_STATES: Tuple[str, ...] if False else tuple = (
    "received",
    "validating",
    "awaiting_approval",
    "approved",
    "rejected",
    "executing",
    "completed",
    "failed",
    "cancelled",
)

VALID_WORKFLOW_TRANSITIONS: Dict[str, Set[str]] = {
    "received": {"validating", "failed", "cancelled"},
    "validating": {"awaiting_approval", "approved", "failed", "cancelled"},
    "awaiting_approval": {"approved", "rejected", "failed", "cancelled"},
    "approved": {"executing", "failed", "cancelled"},
    "rejected": set(),  # Terminal: rejected actions must never execute
    "executing": {"completed", "failed"},
    "completed": set(),  # Terminal
    "failed": {"executing", "cancelled"},  # Explicit recovery retry or cancel
    "cancelled": set(),  # Terminal
}

DISRUPTIVE_ACTIONS: FrozenSet[str] = frozenset(
    {
        "simulate_machine_shutdown",
        "simulate_machine_isolation",
    }
)

SAFE_RETRYABLE_ACTIONS: FrozenSet[str] = frozenset(
    {
        "create_maintenance_ticket",
        "notify_maintenance_team",
        "request_machine_inspection",
        "schedule_preventive_maintenance",
    }
)


@dataclass(frozen=True)
class OrchestrationConfig:
    """Top-level configuration for Execution & Orchestration Agent."""

    execution_mode: str = "simulation"
    execution_timeout_seconds: float = 10.0
    max_retries: int = 2
    retry_backoff_seconds: float = 0.05
    approval_ttl_minutes: int = 30

    agent_name: str = "execution_orchestration_agent"
    upstream_agent: str = "decision_making_agent"
    feedback_receiver_agent: str = "decision_making_agent"
