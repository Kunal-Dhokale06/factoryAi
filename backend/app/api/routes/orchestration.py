"""FastAPI routes for Phase 6 Execution & Orchestration Agent."""

from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.orchestration_agent import ExecutionOrchestrationAgent
from app.api.dependencies import get_orchestration_agent
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models.orchestration import ExecutionRecord, ExecutionWorkflow
from app.schemas.orchestration import (
    ExecutionRecordResponse,
    ExecutionWorkflowResponse,
    OrchestrationAgentActionResponse,
    OrchestrationAgentStatusResponse,
    OrchestrationStatisticsResponse,
    WorkflowCancelRequest,
    WorkflowState,
)

router = APIRouter(prefix="/agents/orchestration", tags=["orchestration-agent"])


def _workflow_query():
    return select(ExecutionWorkflow).options(
        selectinload(ExecutionWorkflow.approval_request),
        selectinload(ExecutionWorkflow.executions),
        selectinload(ExecutionWorkflow.history_entries),
    )


@router.get("/status", response_model=OrchestrationAgentStatusResponse)
async def get_orchestration_status(
    agent: ExecutionOrchestrationAgent = Depends(get_orchestration_agent),
) -> OrchestrationAgentStatusResponse:
    """Return operational status and counters for the Execution & Orchestration Agent."""
    status_data = await agent.get_status()
    return OrchestrationAgentStatusResponse(**status_data)


@router.post("/start", response_model=OrchestrationAgentActionResponse)
async def start_orchestration_agent(
    agent: ExecutionOrchestrationAgent = Depends(get_orchestration_agent),
) -> OrchestrationAgentActionResponse:
    """Start event-driven orchestration of Decision-Making Agent outputs."""
    status_data = await agent.start()
    return OrchestrationAgentActionResponse(
        message="Execution & Orchestration Agent started.",
        status=OrchestrationAgentStatusResponse(**status_data),
    )


@router.post("/stop", response_model=OrchestrationAgentActionResponse)
async def stop_orchestration_agent(
    agent: ExecutionOrchestrationAgent = Depends(get_orchestration_agent),
) -> OrchestrationAgentActionResponse:
    """Stop Execution & Orchestration Agent cleanly."""
    status_data = await agent.stop()
    return OrchestrationAgentActionResponse(
        message="Execution & Orchestration Agent stopped.",
        status=OrchestrationAgentStatusResponse(**status_data),
    )


@router.get("/workflows", response_model=List[ExecutionWorkflowResponse])
async def list_workflows(
    machine_id: Optional[str] = Query(default=None),
    state: Optional[WorkflowState] = Query(default=None),
    requires_human_approval: Optional[bool] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[ExecutionWorkflowResponse]:
    """List execution workflows with optional filtering."""
    stmt = _workflow_query()
    if machine_id is not None:
        stmt = stmt.where(ExecutionWorkflow.machine_id == machine_id)
    if state is not None:
        stmt = stmt.where(ExecutionWorkflow.current_state == state)
    if requires_human_approval is not None:
        stmt = stmt.where(ExecutionWorkflow.requires_human_approval.is_(requires_human_approval))

    stmt = stmt.order_by(desc(ExecutionWorkflow.created_at)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [ExecutionWorkflowResponse.model_validate(row) for row in rows]


@router.get("/workflows/{workflow_id}", response_model=ExecutionWorkflowResponse)
async def get_workflow(
    workflow_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ExecutionWorkflowResponse:
    """Retrieve a single ExecutionWorkflow including approval, executions, and history."""
    row = (
        await db.execute(_workflow_query().where(ExecutionWorkflow.id == workflow_id))
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError(
            "WORKFLOW_NOT_FOUND",
            f"Execution workflow '{workflow_id}' not found.",
            {"workflow_id": str(workflow_id)},
        )
    return ExecutionWorkflowResponse.model_validate(row)


@router.post("/workflows/{workflow_id}/cancel", response_model=ExecutionWorkflowResponse)
async def cancel_workflow(
    workflow_id: UUID,
    payload: Optional[WorkflowCancelRequest] = Body(default=None),
    agent: ExecutionOrchestrationAgent = Depends(get_orchestration_agent),
) -> ExecutionWorkflowResponse:
    """Cancel a non-terminal workflow safely."""
    req = payload or WorkflowCancelRequest()
    workflow = await agent.cancel_workflow(
        workflow_id=workflow_id,
        actor=req.actor,
        reason=req.reason,
    )
    return ExecutionWorkflowResponse.model_validate(workflow)


@router.post("/workflows/{workflow_id}/retry", response_model=ExecutionWorkflowResponse)
async def retry_workflow(
    workflow_id: UUID,
    agent: ExecutionOrchestrationAgent = Depends(get_orchestration_agent),
) -> ExecutionWorkflowResponse:
    """Recover and retry a failed workflow safely (never retries rejected/expired approvals)."""
    workflow = await agent.retry_failed_workflow(workflow_id=workflow_id)
    return ExecutionWorkflowResponse.model_validate(workflow)


@router.get("/executions", response_model=List[ExecutionRecordResponse])
async def list_executions(
    workflow_id: Optional[UUID] = Query(default=None),
    machine_id: Optional[str] = Query(default=None),
    action_name: Optional[str] = Query(default=None),
    success: Optional[bool] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[ExecutionRecordResponse]:
    """List simulated action execution records."""
    stmt = select(ExecutionRecord)
    if workflow_id is not None:
        stmt = stmt.where(ExecutionRecord.workflow_id == workflow_id)
    if machine_id is not None:
        stmt = stmt.where(ExecutionRecord.machine_id == machine_id)
    if action_name is not None:
        stmt = stmt.where(ExecutionRecord.action_name == action_name)
    if success is not None:
        stmt = stmt.where(ExecutionRecord.success.is_(success))

    stmt = stmt.order_by(desc(ExecutionRecord.executed_at)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [ExecutionRecordResponse.model_validate(row) for row in rows]


@router.get("/statistics", response_model=OrchestrationStatisticsResponse)
async def get_orchestration_statistics(
    agent: ExecutionOrchestrationAgent = Depends(get_orchestration_agent),
) -> OrchestrationStatisticsResponse:
    """Return aggregated workflow, approval, and execution statistics."""
    stats = await agent.get_statistics()
    return OrchestrationStatisticsResponse(**stats)
