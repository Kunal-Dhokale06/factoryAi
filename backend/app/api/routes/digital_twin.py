"""FastAPI routes for Phase 9 Hybrid OpenUSD + Browser 3D Digital Twin."""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends

from app.api.dependencies import get_digital_twin_service
from app.digital_twin.schemas import (
    DigitalTwinMachineState,
    DigitalTwinSceneResponse,
    DigitalTwinStatusResponse,
    DigitalTwinSyncResponse,
)
from app.digital_twin.twin_service import DigitalTwinService

router = APIRouter(prefix="/digital-twin", tags=["digital-twin"])


@router.get("/status", response_model=DigitalTwinStatusResponse)
async def get_digital_twin_status(
    twin: DigitalTwinService = Depends(get_digital_twin_service),
) -> DigitalTwinStatusResponse:
    """Return honest OpenUSD, Omniverse SDK, and WebGL digital twin readiness status."""
    return await twin.get_status()


@router.get("/scene", response_model=DigitalTwinSceneResponse)
async def get_digital_twin_scene(
    twin: DigitalTwinService = Depends(get_digital_twin_service),
) -> DigitalTwinSceneResponse:
    """Return hierarchical OpenUSD factory structure and current machine telemetry."""
    return await twin.get_scene()


@router.get("/machines", response_model=List[DigitalTwinMachineState])
async def list_digital_twin_machines(
    twin: DigitalTwinService = Depends(get_digital_twin_service),
) -> List[DigitalTwinMachineState]:
    """List synchronized 3D machine states enriched with alerts, risk, and workflow context."""
    return await twin.get_machines()


@router.get("/machines/{machine_id}", response_model=DigitalTwinMachineState)
async def get_digital_twin_machine(
    machine_id: str,
    twin: DigitalTwinService = Depends(get_digital_twin_service),
) -> DigitalTwinMachineState:
    """Return synchronized 3D digital twin state for a single factory machine."""
    return await twin.get_machine(machine_id)


@router.post("/sync", response_model=DigitalTwinSyncResponse)
async def sync_digital_twin_stage(
    twin: DigitalTwinService = Depends(get_digital_twin_service),
) -> DigitalTwinSyncResponse:
    """Synchronize PostgreSQL machine/agent states to OpenUSD .usda and broadcast via WebSocket."""
    return await twin.sync_to_usd(broadcast=True)
