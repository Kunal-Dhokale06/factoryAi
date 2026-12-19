"""FastAPI routes for the Phase 4 Predictive Intelligence Agent."""

from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.predictive_agent import PredictiveIntelligenceAgent
from app.agents.state import AgentMessageContract, MessagePriority
from app.api.dependencies import get_predictive_agent
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models.factory import FactoryMachine
from app.models.monitoring import AgentMessage
from app.models.predictive import MaintenanceRecommendation, PredictiveAssessment
from app.schemas.predictive import (
    MaintenanceRecommendationResponse,
    PredictiveAgentActionResponse,
    PredictiveAgentStatusResponse,
    PredictiveAssessmentResponse,
    PredictiveMessagesResponse,
    PredictiveStatisticsResponse,
    RecommendationPriority,
    RiskLevel,
)

router = APIRouter(prefix="/agents/predictive", tags=["predictive-agent"])


@router.get("/status", response_model=PredictiveAgentStatusResponse)
async def get_predictive_status(
    agent: PredictiveIntelligenceAgent = Depends(get_predictive_agent),
) -> PredictiveAgentStatusResponse:
    """Return operational status and counters for the Predictive Intelligence Agent."""
    status_data = await agent.get_status()
    return PredictiveAgentStatusResponse(**status_data)


@router.post("/start", response_model=PredictiveAgentActionResponse)
async def start_predictive_agent(
    agent: PredictiveIntelligenceAgent = Depends(get_predictive_agent),
) -> PredictiveAgentActionResponse:
    """Start event-driven consumption of Monitoring Agent anomaly messages."""
    status_data = await agent.start()
    return PredictiveAgentActionResponse(
        message="Predictive Intelligence Agent started.",
        status=PredictiveAgentStatusResponse(**status_data),
    )


@router.post("/stop", response_model=PredictiveAgentActionResponse)
async def stop_predictive_agent(
    agent: PredictiveIntelligenceAgent = Depends(get_predictive_agent),
) -> PredictiveAgentActionResponse:
    """Stop the Predictive Intelligence Agent cleanly."""
    status_data = await agent.stop()
    return PredictiveAgentActionResponse(
        message="Predictive Intelligence Agent stopped.",
        status=PredictiveAgentStatusResponse(**status_data),
    )


@router.get("/assessments", response_model=List[PredictiveAssessmentResponse])
async def list_predictive_assessments(
    machine_id: Optional[str] = Query(default=None),
    risk_level: Optional[RiskLevel] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[PredictiveAssessmentResponse]:
    """List persisted predictive risk assessments with optional filters."""
    stmt = select(PredictiveAssessment).options(
        selectinload(PredictiveAssessment.patterns),
        selectinload(PredictiveAssessment.recommendations),
    )
    if machine_id is not None:
        stmt = stmt.where(PredictiveAssessment.machine_id == machine_id)
    if risk_level is not None:
        stmt = stmt.where(PredictiveAssessment.risk_level == risk_level)

    stmt = stmt.order_by(desc(PredictiveAssessment.prediction_timestamp)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [PredictiveAssessmentResponse.model_validate(row) for row in rows]


@router.get("/assessments/{assessment_id}", response_model=PredictiveAssessmentResponse)
async def get_predictive_assessment(
    assessment_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> PredictiveAssessmentResponse:
    """Retrieve a single PredictiveAssessment with its patterns and recommendations."""
    row = (
        await db.execute(
            select(PredictiveAssessment)
            .options(
                selectinload(PredictiveAssessment.patterns),
                selectinload(PredictiveAssessment.recommendations),
            )
            .where(PredictiveAssessment.id == assessment_id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(
            "ASSESSMENT_NOT_FOUND",
            f"Predictive assessment '{assessment_id}' not found.",
            {"assessment_id": str(assessment_id)},
        )
    return PredictiveAssessmentResponse.model_validate(row)


@router.get("/machines/{machine_id}/risk", response_model=PredictiveAssessmentResponse)
async def get_machine_predictive_risk(
    machine_id: str,
    refresh: bool = Query(default=True, description="Re-evaluate latest history if material changes exist"),
    window_minutes: int = Query(default=60, ge=5, le=1440),
    agent: PredictiveIntelligenceAgent = Depends(get_predictive_agent),
    db: AsyncSession = Depends(get_db),
) -> PredictiveAssessmentResponse:
    """Return current predictive risk assessment for a machine (evaluating if requested/missing)."""
    machine = await db.get(FactoryMachine, machine_id)
    if machine is None:
        raise NotFoundError(
            "MACHINE_NOT_FOUND",
            f"Machine '{machine_id}' not found.",
            {"machine_id": machine_id},
        )

    if not refresh:
        existing = (
            await db.execute(
                select(PredictiveAssessment)
                .options(
                    selectinload(PredictiveAssessment.patterns),
                    selectinload(PredictiveAssessment.recommendations),
                )
                .where(PredictiveAssessment.machine_id == machine_id)
                .order_by(desc(PredictiveAssessment.prediction_timestamp))
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return PredictiveAssessmentResponse.model_validate(existing)

    assessment, _ = await agent.analyze_machine(machine_id=machine_id, window_minutes=window_minutes)
    return PredictiveAssessmentResponse.model_validate(assessment)


@router.get("/recommendations", response_model=List[MaintenanceRecommendationResponse])
async def list_predictive_recommendations(
    machine_id: Optional[str] = Query(default=None),
    priority: Optional[RecommendationPriority] = Query(default=None),
    risk_level: Optional[RiskLevel] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[MaintenanceRecommendationResponse]:
    """List generated predictive maintenance recommendations."""
    stmt = select(MaintenanceRecommendation)
    if machine_id is not None:
        stmt = stmt.where(MaintenanceRecommendation.machine_id == machine_id)
    if priority is not None:
        stmt = stmt.where(MaintenanceRecommendation.priority == priority)
    if risk_level is not None:
        stmt = stmt.where(MaintenanceRecommendation.risk_level == risk_level)

    stmt = stmt.order_by(desc(MaintenanceRecommendation.created_at)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [MaintenanceRecommendationResponse.model_validate(row) for row in rows]


@router.get("/statistics", response_model=PredictiveStatisticsResponse)
async def get_predictive_statistics(
    agent: PredictiveIntelligenceAgent = Depends(get_predictive_agent),
) -> PredictiveStatisticsResponse:
    """Return aggregated predictive risk, pattern, and recommendation statistics."""
    stats = await agent.get_statistics()
    return PredictiveStatisticsResponse(**stats)


@router.get("/messages", response_model=PredictiveMessagesResponse)
async def list_predictive_messages(
    machine_id: Optional[str] = Query(default=None),
    receiver_agent: Optional[str] = Query(default=None),
    priority: Optional[MessagePriority] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> PredictiveMessagesResponse:
    """Retrieve structured messages published by the Predictive Intelligence Agent."""
    stmt = select(AgentMessage).where(
        AgentMessage.sender_agent == "predictive_intelligence_agent"
    )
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
    return PredictiveMessagesResponse(count=len(serialized), messages=serialized)
