"""NVIDIA NeMo Agent Toolkit (nvidia-nat) evaluation readiness & workflow trace analyzer."""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.decision import OperationalDecision
from app.models.monitoring import AgentMessage, MonitoringFinding
from app.models.orchestration import ExecutionRecord, ExecutionWorkflow
from app.models.predictive import PredictiveAssessment
from app.nvidia.config import NvidiaSettings, get_nvidia_settings

_NAT_CONFIG_PATH = Path(__file__).resolve().parents[3] / "eval" / "nat_config.yml"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class NemoEvaluationService:
    """Bridges FactoryMind agent traces with NVIDIA NeMo Agent Toolkit (nvidia-nat).

    Note: NeMo Agent Toolkit (`nvidia-nat`) handles offline/CI trajectory & RAGAS
    evaluations and OTLP observability—distinct from the live execution workflow
    engine in ExecutionOrchestrationAgent.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: NvidiaSettings | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings or get_nvidia_settings()

    def get_nat_readiness(self) -> Dict[str, Any]:
        """Report honest installation and configuration status for nvidia-nat."""
        nat_installed = importlib.util.find_spec("nat") is not None
        nat_langchain_installed = (
            importlib.util.find_spec("nat.plugins.langchain") is not None if nat_installed else False
        )
        config_exists = _NAT_CONFIG_PATH.exists()

        missing_requirements: List[str] = []
        if not nat_installed:
            missing_requirements.append("Install nvidia-nat and nvidia-nat[eval] (not installed).")
        if not self._settings.has_api_key:
            missing_requirements.append("Configure NVIDIA_API_KEY in .env for LLM-as-judge evaluators.")

        return {
            "nvidia_nat_installed": nat_installed,
            "nvidia_nat_langchain_installed": nat_langchain_installed,
            "nat_config_path": str(_NAT_CONFIG_PATH),
            "nat_config_present": config_exists,
            "tracing_enabled": self._settings.nat_tracing_enabled,
            "otlp_endpoint": self._settings.nat_otlp_endpoint,
            "status": "ready" if (nat_installed and self._settings.has_api_key) else "pending_setup",
            "missing_requirements": missing_requirements,
        }

    async def compute_trace_evaluation(self) -> Dict[str, Any]:
        """Evaluate persisted multi-agent collaboration, correctness, and latency from DB traces."""
        async with self._session_factory() as session:
            findings_count = (
                await session.execute(select(func.count(MonitoringFinding.id)))
            ).scalar_one()
            assessments_count = (
                await session.execute(select(func.count(PredictiveAssessment.id)))
            ).scalar_one()
            decisions_count = (
                await session.execute(select(func.count(OperationalDecision.id)))
            ).scalar_one()
            workflows = (await session.execute(select(ExecutionWorkflow))).scalars().all()
            exec_records = (await session.execute(select(ExecutionRecord))).scalars().all()
            messages = (await session.execute(select(AgentMessage))).scalars().all()

        # Workflow correctness & HIL preservation checks
        total_wf = len(workflows)
        completed_wf = sum(1 for w in workflows if w.current_state == "completed")
        rejected_wf = sum(1 for w in workflows if w.current_state == "rejected")
        failed_wf = sum(1 for w in workflows if w.current_state == "failed")
        awaiting_wf = sum(1 for w in workflows if w.current_state == "awaiting_approval")

        latencies_sec = [
            (_ensure_utc(w.updated_at) - _ensure_utc(w.created_at)).total_seconds()
            for w in workflows
            if w.current_state in ("completed", "rejected", "failed")
        ]
        avg_wf_latency_ms = (
            round((sum(latencies_sec) / len(latencies_sec)) * 1000.0, 2)
            if latencies_sec
            else None
        )

        # Agent collaboration metrics across message handoffs
        acknowledged_msgs = sum(1 for m in messages if m.status == "acknowledged")
        published_msgs = sum(1 for m in messages if m.status == "published")
        failed_msgs = sum(1 for m in messages if m.status == "failed")
        unique_pairs = sorted({f"{m.sender_agent}->{m.receiver_agent}" for m in messages})

        # Tool usage metrics (ExecutionRecord actions)
        tool_usage_counts: Dict[str, int] = {}
        for rec in exec_records:
            tool_usage_counts[rec.action_name] = tool_usage_counts.get(rec.action_name, 0) + 1

        return {
            "nat_readiness": self.get_nat_readiness(),
            "observed_metrics": {
                "agent_response_quality": {
                    "monitoring_findings_recorded": findings_count,
                    "predictive_assessments_recorded": assessments_count,
                    "operational_decisions_recorded": decisions_count,
                },
                "tool_usage": {
                    "total_simulated_actions": len(exec_records),
                    "actions_by_name": tool_usage_counts,
                },
                "workflow_correctness": {
                    "total_workflows": total_wf,
                    "completed": completed_wf,
                    "rejected": rejected_wf,
                    "awaiting_approval": awaiting_wf,
                    "failed": failed_wf,
                },
                "agent_collaboration": {
                    "total_agent_messages": len(messages),
                    "acknowledged_messages": acknowledged_msgs,
                    "pending_published_messages": published_msgs,
                    "failed_messages": failed_msgs,
                    "observed_handoff_channels": unique_pairs,
                },
                "response_latency": {
                    "evaluated_workflows": len(latencies_sec),
                    "avg_workflow_turnaround_ms": avg_wf_latency_ms,
                },
            },
        }
