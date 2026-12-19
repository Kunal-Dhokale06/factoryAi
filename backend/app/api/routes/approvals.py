"""FastAPI routes for Phase 6 Human-in-the-Loop Workflow Approvals."""

from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.orchestration_agent import ExecutionOrchestrationAgent
from app.api.dependencies import get_orchestration_agent
from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models.orchestration import WorkflowApprovalRequest
from app.schemas.orchestration import (
    ApprovalDecisionRequest,
    ApprovalResolutionResponse,
    ExecutionWorkflowResponse,
    WorkflowApprovalRequestResponse,
)

router = APIRouter(prefix="/approvals", tags=["approvals"])


@router.get("/pending", response_model=List[WorkflowApprovalRequestResponse])
async def list_pending_approvals(
    machine_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[WorkflowApprovalRequestResponse]:
    """List pending human approval requests awaiting operator decision."""
    stmt = select(WorkflowApprovalRequest).where(
        WorkflowApprovalRequest.approval_status == "pending"
    )
    if machine_id is not None:
        stmt = stmt.where(WorkflowApprovalRequest.machine_id == machine_id)
    stmt = stmt.order_by(desc(WorkflowApprovalRequest.requested_at)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [WorkflowApprovalRequestResponse.model_validate(row) for row in rows]


@router.get("/{approval_id}", response_model=WorkflowApprovalRequestResponse)
async def get_approval_request(
    approval_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> WorkflowApprovalRequestResponse:
    """Retrieve a single WorkflowApprovalRequest by approval_id."""
    row = await db.get(WorkflowApprovalRequest, approval_id)
    if row is None:
        raise NotFoundError(
            "APPROVAL_NOT_FOUND",
            f"Approval request '{approval_id}' not found.",
            {"approval_id": str(approval_id)},
        )
    return WorkflowApprovalRequestResponse.model_validate(row)


@router.post("/{approval_id}/approve", response_model=ApprovalResolutionResponse)
async def approve_workflow_request(
    approval_id: UUID,
    payload: Optional[ApprovalDecisionRequest] = Body(default=None),
    agent: ExecutionOrchestrationAgent = Depends(get_orchestration_agent),
) -> ApprovalResolutionResponse:
    """Approve a pending workflow and trigger safe simulated execution."""
    req = payload or ApprovalDecisionRequest()
    approval, workflow = await agent.approve_request(
        approval_id=approval_id,
        reviewer_id=req.reviewer_id,
        comment=req.comment,
    )
    return ApprovalResolutionResponse(
        message="Approval granted and simulated execution completed."
        if workflow.current_state == "completed"
        else f"Approval granted; workflow state is '{workflow.current_state}'.",
        approval=WorkflowApprovalRequestResponse.model_validate(approval),
        workflow=ExecutionWorkflowResponse.model_validate(workflow),
    )


@router.post("/{approval_id}/reject", response_model=ApprovalResolutionResponse)
async def reject_workflow_request(
    approval_id: UUID,
    payload: Optional[ApprovalDecisionRequest] = Body(default=None),
    agent: ExecutionOrchestrationAgent = Depends(get_orchestration_agent),
) -> ApprovalResolutionResponse:
    """Reject a pending workflow; rejected workflows never execute."""
    req = payload or ApprovalDecisionRequest()
    approval, workflow = await agent.reject_request(
        approval_id=approval_id,
        reviewer_id=req.reviewer_id,
        comment=req.comment,
    )
    return ApprovalResolutionResponse(
        message="Approval rejected; workflow terminated without execution.",
        approval=WorkflowApprovalRequestResponse.model_validate(approval),
        workflow=ExecutionWorkflowResponse.model_validate(workflow),
    )
