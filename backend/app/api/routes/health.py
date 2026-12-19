"""Health check endpoint."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.api.dependencies import get_simulator
from app.core.config import get_settings
from app.db.session import db_manager
from app.schemas.factory import HealthCheckResponse
from app.services.simulator.engine import FactorySimulatorEngine

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthCheckResponse)
async def health_check(
    simulator: FactorySimulatorEngine = Depends(get_simulator),
) -> HealthCheckResponse:
    """Report application liveness, DB connectivity, and simulation state."""
    settings = get_settings()
    db_ok, db_detail = await db_manager.check_connectivity()
    return HealthCheckResponse(
        status="ok" if db_ok else "degraded",
        app_env=settings.app_env,
        database_connected=db_ok,
        database_detail=db_detail,
        simulation_running=simulator.is_loop_active,
        timestamp=datetime.now(timezone.utc),
    )
