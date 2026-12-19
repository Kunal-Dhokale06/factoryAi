"""Typed Pydantic v2 schemas for the Phase 2 Smart Factory Simulator API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

OperatingStatus = Literal["running", "idle", "warning", "critical", "offline", "breakdown"]
HealthStatus = Literal["healthy", "warning", "critical", "offline"]
SeverityLevel = Literal["warning", "high", "critical"]
EventType = Literal[
    "temperature_anomaly",
    "excessive_vibration",
    "low_hydraulic_pressure",
    "excessive_motor_load",
    "abnormal_conveyor_speed",
    "machine_breakdown",
]


class SensorRangeSchema(BaseModel):
    """Configurable operating and threshold bounds for a machine sensor."""

    unit: str
    normal_min: float
    normal_max: float
    warning_low: Optional[float] = None
    critical_low: Optional[float] = None
    warning_high: Optional[float] = None
    critical_high: Optional[float] = None
    hard_min: float = 0.0
    hard_max: float = 10000.0


class MachineSummaryResponse(BaseModel):
    """Summary representation of a factory machine."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    machine_type: str
    line_id: str
    usd_prim_path: str
    operating_status: str
    health_status: str
    health_score: float
    production_count: int
    latest_readings: Dict[str, float]
    updated_at: datetime


class MachineDetailResponse(MachineSummaryResponse):
    """Full machine representation including sensor range configurations."""

    sensor_config: Dict[str, SensorRangeSchema]
    created_at: datetime
    active_event_count: int = 0


class MachineSensorsResponse(BaseModel):
    """Current live sensor snapshot and configured bounds for a machine."""

    machine_id: str
    name: str
    operating_status: str
    health_status: str
    health_score: float
    production_count: int
    timestamp: datetime
    readings: Dict[str, float]
    sensor_config: Dict[str, SensorRangeSchema]


class SensorReadingResponse(BaseModel):
    """Historical sensor reading record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    machine_id: str
    timestamp: datetime
    operating_status: str
    production_count: int
    health_score: float
    readings: Dict[str, float]
    quality_flag: str


class MachineHistoryResponse(BaseModel):
    """Paginated historical sensor readings for a machine."""

    machine_id: str
    count: int
    readings: List[SensorReadingResponse]


class FactoryEventResponse(BaseModel):
    """Serialized abnormal factory event."""

    model_config = ConfigDict(from_attributes=True)

    event_id: UUID = Field(validation_alias="id")
    machine_id: str
    event_type: str
    sensor_name: str
    observed_value: float
    normal_operating_range: Dict[str, Any]
    severity: str
    timestamp: datetime
    event_description: str
    is_active: bool
    resolved_at: Optional[datetime] = None


class TriggerEventRequest(BaseModel):
    """Manual abnormal event trigger request payload."""

    machine_id: str = Field(min_length=2, max_length=64)
    event_type: EventType
    severity: SeverityLevel = "critical"


class TriggerEventResponse(BaseModel):
    """Response returned after manually injecting an abnormal machine event."""

    event: FactoryEventResponse
    machine: MachineSummaryResponse


class SimulationStartRequest(BaseModel):
    """Optional configuration when starting the simulation loop."""

    tick_interval_seconds: Optional[float] = Field(default=None, gt=0.1, le=60.0)


class SimulationStatusResponse(BaseModel):
    """Current status of the factory simulation engine."""

    is_running: bool
    tick_interval_seconds: float
    tick_count: int
    started_at: Optional[datetime] = None
    stopped_at: Optional[datetime] = None
    last_tick_at: Optional[datetime] = None
    active_faults: Dict[str, Any] = Field(default_factory=dict)
    machine_count: int = 0
    active_event_count: int = 0


class SimulationActionResponse(BaseModel):
    """Action acknowledgement wrapping updated simulation status."""

    message: str
    status: SimulationStatusResponse


class HealthCheckResponse(BaseModel):
    """Honest system & database connectivity health check."""

    status: str
    app_env: str
    database_connected: bool
    database_detail: str
    simulation_running: bool
    timestamp: datetime
