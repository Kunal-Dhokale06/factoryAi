"""FastAPI routes for the Phase 3 Monitoring Agent."""

from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.monitoring_agent import MonitoringAgent
from app.agents.state import AgentMessageContract, MessagePriority
from app.api.dependencies import get_monitoring_agent
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models.monitoring import AgentMessage, MonitoringFinding
from app.schemas.monitoring import (
    FindingSeverity,
    FindingStatus,
    MonitoringAgentActionResponse,
    MonitoringAgentStatusResponse,
    MonitoringFindingResponse,
    MonitoringMessagesResponse,
    MonitoringStatisticsResponse,
)

router = APIRouter(prefix="/agents/monitoring", tags=["monitoring-agent"])


@router.get("/status", response_model=MonitoringAgentStatusResponse)
async def get_monitoring_status(
    agent: MonitoringAgent = Depends(get_monitoring_agent),
) -> MonitoringAgentStatusResponse:
    """Return operational status, counters, and active findings count for the Monitoring Agent."""
    status_data = await agent.get_status()
    return MonitoringAgentStatusResponse(**status_data)


@router.post("/start", response_model=MonitoringAgentActionResponse)
async def start_monitoring_agent(
    agent: MonitoringAgent = Depends(get_monitoring_agent),
) -> MonitoringAgentActionResponse:
    """Start event-driven real-time monitoring of factory simulator readings."""
    status_data = await agent.start()
    return MonitoringAgentActionResponse(
        message="Monitoring Agent started.",
        status=MonitoringAgentStatusResponse(**status_data),
    )


@router.post("/stop", response_model=MonitoringAgentActionResponse)
async def stop_monitoring_agent(
    agent: MonitoringAgent = Depends(get_monitoring_agent),
) -> MonitoringAgentActionResponse:
    """Stop the Monitoring Agent cleanly."""
    status_data = await agent.stop()
    return MonitoringAgentActionResponse(
        message="Monitoring Agent stopped.",
        status=MonitoringAgentStatusResponse(**status_data),
    )


@router.get("/findings", response_model=List[MonitoringFindingResponse])
async def list_monitoring_findings(
    machine_id: Optional[str] = Query(default=None),
    severity: Optional[FindingSeverity] = Query(default=None),
    status: Optional[FindingStatus] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[MonitoringFindingResponse]:
    """List detected monitoring anomaly findings with optional filtering."""
    stmt = select(MonitoringFinding)
    if machine_id is not None:
        stmt = stmt.where(MonitoringFinding.machine_id == machine_id)
    if severity is not None:
        stmt = stmt.where(MonitoringFinding.severity == severity)
    if status is not None:
        stmt = stmt.where(MonitoringFinding.status == status)

    stmt = stmt.order_by(desc(MonitoringFinding.detection_timestamp)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [MonitoringFindingResponse.model_validate(row) for row in rows]


@router.get("/findings/{finding_id}", response_model=MonitoringFindingResponse)
async def get_monitoring_finding(
    finding_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> MonitoringFindingResponse:
    """Retrieve a single MonitoringFinding by its anomaly_id."""
    finding = await db.get(MonitoringFinding, finding_id)
    if finding is None:
        raise NotFoundError(
            "FINDING_NOT_FOUND",
            f"Monitoring finding '{finding_id}' not found.",
            {"finding_id": str(finding_id)},
        )
    return MonitoringFindingResponse.model_validate(finding)


@router.get("/statistics", response_model=MonitoringStatisticsResponse)
async def get_monitoring_statistics(
    agent: MonitoringAgent = Depends(get_monitoring_agent),
) -> MonitoringStatisticsResponse:
    """Return aggregated anomaly statistics and published agent message counts."""
    stats = await agent.get_statistics()
    return MonitoringStatisticsResponse(**stats)


@router.get("/messages", response_model=MonitoringMessagesResponse)
async def list_monitoring_messages(
    machine_id: Optional[str] = Query(default=None),
    receiver_agent: Optional[str] = Query(default=None),
    priority: Optional[MessagePriority] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> MonitoringMessagesResponse:
    """Retrieve structured inter-agent messages published by the Monitoring Agent."""
    stmt = select(AgentMessage).where(AgentMessage.sender_agent == "monitoring_agent")
    if machine_id is not None:
        stmt = stmt.where(AgentMessage.machine_id == machine_id)
    if receiver_agent is not None:
        stmt = stmt.where(AgentMessage.receiver_agent == receiver_agent)
    if priority is not None:
        stmt = stmt.where(AgentMessage.priority == priority)
    if status is not None:
        stmt = stmt.where(AgentMessage.status == status)

    stmt = stmt.order_by(desc(AgentMessage.timestamp)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    serialized = [AgentMessageContract.model_validate(row) for row in rows]
    return MonitoringMessagesResponse(count=len(serialized), messages=serialized)
