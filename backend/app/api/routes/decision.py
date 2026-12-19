"""FastAPI routes for the Phase 5 Decision-Making Agent."""

from __future__ import annotations

from dataclasses import asdict
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.decision_agent import DecisionMakingAgent
from app.agents.state import AgentMessageContract, MessagePriority
from app.api.dependencies import get_decision_agent
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models.decision import DecisionHistory, OperationalDecision
from app.models.factory import FactoryMachine
from app.models.monitoring import AgentMessage
from app.schemas.decision import (
    BusinessRuleInfo,
    DecisionAgentActionResponse,
    DecisionAgentStatusResponse,
    DecisionHistoryResponse,
    DecisionMessagesResponse,
    DecisionPriority,
    DecisionRulesResponse,
    DecisionStatisticsResponse,
    DecisionStatus,
    OperationalDecisionResponse,
)

router = APIRouter(prefix="/agents/decision", tags=["decision-agent"])


def _decision_query():
    return select(OperationalDecision).options(
        selectinload(OperationalDecision.evidence_items),
        selectinload(OperationalDecision.rule_evaluations),
        selectinload(OperationalDecision.approval_record),
        selectinload(OperationalDecision.history_entries),
    )


@router.get("/status", response_model=DecisionAgentStatusResponse)
async def get_decision_status(
    agent: DecisionMakingAgent = Depends(get_decision_agent),
) -> DecisionAgentStatusResponse:
    """Return operational status and counters for the Decision-Making Agent."""
    status_data = await agent.get_status()
    return DecisionAgentStatusResponse(**status_data)


@router.post("/start", response_model=DecisionAgentActionResponse)
async def start_decision_agent(
    agent: DecisionMakingAgent = Depends(get_decision_agent),
) -> DecisionAgentActionResponse:
    """Start event-driven correlation and decision evaluation."""
    status_data = await agent.start()
    return DecisionAgentActionResponse(
        message="Decision-Making Agent started.",
        status=DecisionAgentStatusResponse(**status_data),
    )


@router.post("/stop", response_model=DecisionAgentActionResponse)
async def stop_decision_agent(
    agent: DecisionMakingAgent = Depends(get_decision_agent),
) -> DecisionAgentActionResponse:
    """Stop the Decision-Making Agent cleanly."""
    status_data = await agent.stop()
    return DecisionAgentActionResponse(
        message="Decision-Making Agent stopped.",
        status=DecisionAgentStatusResponse(**status_data),
    )


@router.get("/decisions", response_model=List[OperationalDecisionResponse])
async def list_decisions(
    machine_id: Optional[str] = Query(default=None),
    priority: Optional[DecisionPriority] = Query(default=None),
    status: Optional[DecisionStatus] = Query(default=None),
    requires_human_approval: Optional[bool] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[OperationalDecisionResponse]:
    """List persisted operational decisions with optional filtering."""
    stmt = _decision_query()
    if machine_id is not None:
        stmt = stmt.where(OperationalDecision.machine_id == machine_id)
    if priority is not None:
        stmt = stmt.where(OperationalDecision.decision_priority == priority)
    if status is not None:
        stmt = stmt.where(OperationalDecision.decision_status == status)
    if requires_human_approval is not None:
        stmt = stmt.where(OperationalDecision.requires_human_approval.is_(requires_human_approval))

    stmt = stmt.order_by(desc(OperationalDecision.created_at)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [OperationalDecisionResponse.model_validate(row) for row in rows]


@router.get("/decisions/pending-approval", response_model=List[OperationalDecisionResponse])
async def list_pending_approval_decisions(
    machine_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[OperationalDecisionResponse]:
    """List all decisions awaiting human operator approval."""
    stmt = _decision_query().where(OperationalDecision.decision_status == "pending_approval")
    if machine_id is not None:
        stmt = stmt.where(OperationalDecision.machine_id == machine_id)
    stmt = stmt.order_by(desc(OperationalDecision.created_at)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [OperationalDecisionResponse.model_validate(row) for row in rows]


@router.get("/decisions/{decision_id}", response_model=OperationalDecisionResponse)
async def get_decision(
    decision_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> OperationalDecisionResponse:
    """Retrieve a single OperationalDecision with evidence, rules, approval, and history."""
    row = (
        await db.execute(_decision_query().where(OperationalDecision.id == decision_id))
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(
            "DECISION_NOT_FOUND",
            f"Operational decision '{decision_id}' not found.",
            {"decision_id": str(decision_id)},
        )
    return OperationalDecisionResponse.model_validate(row)


@router.get("/decisions/{decision_id}/history", response_model=List[DecisionHistoryResponse])
async def get_decision_history(
    decision_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> List[DecisionHistoryResponse]:
    """Return lifecycle audit history entries for a decision."""
    decision = await db.get(OperationalDecision, decision_id)
    if decision is None:
        raise NotFoundError(
            "DECISION_NOT_FOUND",
            f"Operational decision '{decision_id}' not found.",
            {"decision_id": str(decision_id)},
        )
    rows = (
        await db.execute(
            select(DecisionHistory)
            .where(DecisionHistory.decision_id == decision_id)
            .order_by(DecisionHistory.recorded_at)
        )
    ).scalars().all()
    return [DecisionHistoryResponse.model_validate(row) for row in rows]


@router.get("/machines/{machine_id}/decisions", response_model=List[OperationalDecisionResponse])
async def list_machine_decisions(
    machine_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[OperationalDecisionResponse]:
    """Return operational decision history for a specific machine."""
    machine = await db.get(FactoryMachine, machine_id)
    if machine is None:
        raise NotFoundError(
            "MACHINE_NOT_FOUND",
            f"Machine '{machine_id}' not found.",
            {"machine_id": machine_id},
        )
    stmt = (
        _decision_query()
        .where(OperationalDecision.machine_id == machine_id)
        .order_by(desc(OperationalDecision.created_at))
        .offset(offset)
        .limit(limit)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [OperationalDecisionResponse.model_validate(row) for row in rows]


@router.get("/rules", response_model=DecisionRulesResponse)
async def get_decision_rules(
    agent: DecisionMakingAgent = Depends(get_decision_agent),
) -> DecisionRulesResponse:
    """Return configured business rules, priority scoring weights, and rule thresholds."""
    cfg = agent.config
    return DecisionRulesResponse(
        rules=[BusinessRuleInfo(**asdict(rule)) for rule in cfg.rules],
        priority_weights=asdict(cfg.weights),
        thresholds=asdict(cfg.thresholds),
    )


@router.get("/statistics", response_model=DecisionStatisticsResponse)
async def get_decision_statistics(
    agent: DecisionMakingAgent = Depends(get_decision_agent),
) -> DecisionStatisticsResponse:
    """Return aggregated decision, approval, and conflict statistics."""
    stats = await agent.get_statistics()
    return DecisionStatisticsResponse(**stats)


@router.get("/messages", response_model=DecisionMessagesResponse)
async def list_decision_messages(
    machine_id: Optional[str] = Query(default=None),
    receiver_agent: Optional[str] = Query(default=None),
    priority: Optional[MessagePriority] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> DecisionMessagesResponse:
    """Retrieve structured messages published by the Decision-Making Agent."""
    stmt = select(AgentMessage).where(AgentMessage.sender_agent == "decision_making_agent")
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
    return DecisionMessagesResponse(count=len(serialized), messages=serialized)
