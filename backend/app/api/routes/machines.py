"""Machine configuration, live sensor, and telemetry history endpoints."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.db.session import get_db
from app.models.factory import FactoryEvent, FactoryMachine, SensorReading
from app.schemas.factory import (
    MachineDetailResponse,
    MachineHistoryResponse,
    MachineSensorsResponse,
    MachineSummaryResponse,
    SensorRangeSchema,
    SensorReadingResponse,
)

router = APIRouter(prefix="/machines", tags=["machines"])


async def _get_machine_or_404(db: AsyncSession, machine_id: str) -> FactoryMachine:
    machine = await db.get(FactoryMachine, machine_id)
    if machine is None:
        raise NotFoundError(
            "MACHINE_NOT_FOUND",
            f"Machine '{machine_id}' not found.",
            {"machine_id": machine_id},
        )
    return machine


@router.get("", response_model=List[MachineSummaryResponse])
async def list_machines(
    db: AsyncSession = Depends(get_db),
) -> List[MachineSummaryResponse]:
    """List all configured factory machines and their latest telemetry state."""
    rows = (await db.execute(select(FactoryMachine).order_by(FactoryMachine.id))).scalars().all()
    return [MachineSummaryResponse.model_validate(m) for m in rows]


@router.get("/{machine_id}", response_model=MachineDetailResponse)
async def get_machine(
    machine_id: str,
    db: AsyncSession = Depends(get_db),
) -> MachineDetailResponse:
    """Return full machine profile, sensor limits, and active event count."""
    machine = await _get_machine_or_404(db, machine_id)
    active_count = (
        await db.execute(
            select(func.count(FactoryEvent.id)).where(
                FactoryEvent.machine_id == machine_id,
                FactoryEvent.is_active.is_(True),
            )
        )
    ).scalar_one()

    parsed_config = {
        name: SensorRangeSchema(**cfg) for name, cfg in (machine.sensor_config or {}).items()
    }
    return MachineDetailResponse(
        id=machine.id,
        name=machine.name,
        machine_type=machine.machine_type,
        line_id=machine.line_id,
        usd_prim_path=machine.usd_prim_path,
        operating_status=machine.operating_status,
        health_status=machine.health_status,
        health_score=machine.health_score,
        production_count=machine.production_count,
        latest_readings=machine.latest_readings or {},
        updated_at=machine.updated_at,
        sensor_config=parsed_config,
        created_at=machine.created_at,
        active_event_count=active_count,
    )


@router.get("/{machine_id}/sensors", response_model=MachineSensorsResponse)
async def get_machine_sensors(
    machine_id: str,
    db: AsyncSession = Depends(get_db),
) -> MachineSensorsResponse:
    """Return current live sensor readings and operating ranges for a machine."""
    machine = await _get_machine_or_404(db, machine_id)
    parsed_config = {
        name: SensorRangeSchema(**cfg) for name, cfg in (machine.sensor_config or {}).items()
    }
    return MachineSensorsResponse(
        machine_id=machine.id,
        name=machine.name,
        operating_status=machine.operating_status,
        health_status=machine.health_status,
        health_score=machine.health_score,
        production_count=machine.production_count,
        timestamp=machine.updated_at,
        readings=machine.latest_readings or {},
        sensor_config=parsed_config,
    )


@router.get("/{machine_id}/history", response_model=MachineHistoryResponse)
async def get_machine_history(
    machine_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> MachineHistoryResponse:
    """Return time-ordered historical sensor readings for a machine."""
    await _get_machine_or_404(db, machine_id)
    rows = (
        await db.execute(
            select(SensorReading)
            .where(SensorReading.machine_id == machine_id)
            .order_by(desc(SensorReading.timestamp))
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()

    serialized = [SensorReadingResponse.model_validate(r) for r in rows]
    return MachineHistoryResponse(
        machine_id=machine_id,
        count=len(serialized),
        readings=serialized,
    )
