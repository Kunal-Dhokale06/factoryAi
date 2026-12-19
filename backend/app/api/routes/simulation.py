"""Simulation control and manual abnormal event triggering endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Body, Depends

from app.api.dependencies import get_simulator
from app.schemas.factory import (
    FactoryEventResponse,
    MachineSummaryResponse,
    SimulationActionResponse,
    SimulationStartRequest,
    SimulationStatusResponse,
    TriggerEventRequest,
    TriggerEventResponse,
)
from app.services.simulator.engine import FactorySimulatorEngine

router = APIRouter(prefix="/simulation", tags=["simulation"])


@router.get("/status", response_model=SimulationStatusResponse)
async def get_simulation_status(
    simulator: FactorySimulatorEngine = Depends(get_simulator),
) -> SimulationStatusResponse:
    """Return current simulation loop state, tick count, and active faults."""
    status_data = await simulator.get_status()
    return SimulationStatusResponse(**status_data)


@router.post("/start", response_model=SimulationActionResponse)
async def start_simulation(
    payload: Optional[SimulationStartRequest] = Body(default=None),
    simulator: FactorySimulatorEngine = Depends(get_simulator),
) -> SimulationActionResponse:
    """Start the continuous factory sensor simulation loop."""
    interval = payload.tick_interval_seconds if payload is not None else None
    status_data = await simulator.start(tick_interval_seconds=interval)
    return SimulationActionResponse(
        message="Factory simulation started.",
        status=SimulationStatusResponse(**status_data),
    )


@router.post("/stop", response_model=SimulationActionResponse)
async def stop_simulation(
    simulator: FactorySimulatorEngine = Depends(get_simulator),
) -> SimulationActionResponse:
    """Stop the continuous factory sensor simulation loop."""
    status_data = await simulator.stop()
    return SimulationActionResponse(
        message="Factory simulation stopped.",
        status=SimulationStatusResponse(**status_data),
    )


@router.post("/reset", response_model=SimulationActionResponse)
async def reset_simulation(
    simulator: FactorySimulatorEngine = Depends(get_simulator),
) -> SimulationActionResponse:
    """Stop simulation, resolve active abnormalities, and restore nominal machine baselines."""
    status_data = await simulator.reset()
    return SimulationActionResponse(
        message="Factory simulation reset to healthy baseline.",
        status=SimulationStatusResponse(**status_data),
    )


@router.post("/trigger-event", response_model=TriggerEventResponse)
async def trigger_event(
    payload: TriggerEventRequest,
    simulator: FactorySimulatorEngine = Depends(get_simulator),
) -> TriggerEventResponse:
    """Manually inject an abnormal machine event and update sensor/health state."""
    event, machine = await simulator.trigger_event(
        machine_id=payload.machine_id,
        event_type=payload.event_type,
        severity=payload.severity,
    )
    return TriggerEventResponse(
        event=FactoryEventResponse.model_validate(event),
        machine=MachineSummaryResponse.model_validate(machine),
    )
