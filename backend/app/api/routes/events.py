"""Abnormal factory events query endpoint."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.factory import FactoryEvent
from app.schemas.factory import FactoryEventResponse, SeverityLevel

router = APIRouter(prefix="/events", tags=["events"])


@router.get("", response_model=List[FactoryEventResponse])
async def list_events(
    machine_id: Optional[str] = Query(default=None),
    severity: Optional[SeverityLevel] = Query(default=None),
    active_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> List[FactoryEventResponse]:
    """List recorded abnormal factory events with optional filters."""
    stmt = select(FactoryEvent)
    if machine_id is not None:
        stmt = stmt.where(FactoryEvent.machine_id == machine_id)
    if severity is not None:
        stmt = stmt.where(FactoryEvent.severity == severity)
    if active_only:
        stmt = stmt.where(FactoryEvent.is_active.is_(True))

    stmt = stmt.order_by(desc(FactoryEvent.timestamp)).offset(offset).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return [FactoryEventResponse.model_validate(ev) for ev in rows]
