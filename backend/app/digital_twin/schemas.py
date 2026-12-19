"""Pydantic v2 schemas for Phase 9 Digital Twin synchronization and OpenUSD inspection."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field

TwinVisualState = Literal["healthy", "warning", "critical", "offline"]


class MachineSpatialPose(BaseModel):
    """Spatial transform, dimensions, and visual status metadata for 3D scene rendering."""

    position: List[float] = Field(min_length=3, max_length=3)
    rotation_deg: List[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=3, max_length=3)
    dimensions: List[float] = Field(min_length=3, max_length=3)
    safety_zone_radius: float = Field(gt=0.0)
    beacon_color_rgb: List[float] = Field(min_length=3, max_length=3)
    visual_state: TwinVisualState


class TwinAnomalySummary(BaseModel):
    """Active Monitoring Agent anomaly linked to a machine in the digital twin."""

    anomaly_id: UUID
    sensor_name: str
    observed_value: float
    anomaly_type: str
    severity: str
    explanation: str
    status: str
    detection_timestamp: datetime


class TwinPredictiveSummary(BaseModel):
    """Latest Predictive Intelligence Agent assessment for a machine."""

    assessment_id: UUID
    failure_risk_score: float
    risk_level: str
    potential_failure_category: str
    recommended_action: str
    explanation: str
    prediction_timestamp: datetime


class TwinDecisionSummary(BaseModel):
    """Latest Decision-Making Agent operational decision for a machine."""

    decision_id: UUID
    decision_priority: str
    priority_score: float
    recommended_action: str
    decision_status: str
    requires_human_approval: bool
    created_at: datetime


class TwinWorkflowSummary(BaseModel):
    """Latest Execution & Orchestration Agent workflow summary for a machine."""

    workflow_id: UUID
    current_state: str
    recommended_action: str
    requires_human_approval: bool
    approval_status: Optional[str] = None
    updated_at: datetime


class TwinEventSummary(BaseModel):
    """Recent factory simulator event associated with a machine."""

    event_id: UUID
    event_type: str
    sensor_name: str
    observed_value: float
    severity: str
    event_description: str
    is_active: bool
    timestamp: datetime


class DigitalTwinMachineState(BaseModel):
    """Synchronized digital twin state combining DB telemetry and multi-agent context."""

    machine_id: str
    name: str
    machine_type: str
    line_id: str
    usd_prim_path: str
    twin_prim_path: str
    operating_status: str
    health_status: str
    health_score: float
    production_count: int
    latest_readings: Dict[str, float]
    sensor_config: Dict[str, Any] = Field(default_factory=dict)
    updated_at: datetime
    pose: MachineSpatialPose
    active_anomalies: List[TwinAnomalySummary] = Field(default_factory=list)
    latest_predictive: Optional[TwinPredictiveSummary] = None
    latest_decision: Optional[TwinDecisionSummary] = None
    latest_workflow: Optional[TwinWorkflowSummary] = None
    recent_events: List[TwinEventSummary] = Field(default_factory=list)


class DigitalTwinSceneNode(BaseModel):
    """Hierarchical node representing an OpenUSD prim inside the factory stage."""

    path: str
    name: str
    prim_type: str
    attributes: Dict[str, Any] = Field(default_factory=dict)
    children: List["DigitalTwinSceneNode"] = Field(default_factory=list)


class DigitalTwinSceneResponse(BaseModel):
    """Serialized OpenUSD factory hierarchy and live machine bindings."""

    stage_path: str
    assets_path: str
    openusd_available: bool
    openusd_version: Optional[str] = None
    up_axis: str = "Y"
    meters_per_unit: float = 1.0
    root_node: DigitalTwinSceneNode
    machines: List[DigitalTwinMachineState]
    generated_at: datetime


class DigitalTwinStatusResponse(BaseModel):
    """Honest runtime and OpenUSD/Omniverse readiness report."""

    status: str
    hardware_profile: str
    rendering_mode: str
    openusd_pxr_available: bool
    openusd_version: Optional[str] = None
    omniverse_kit_installed: bool
    isaac_sim_installed: bool
    scene_file_exists: bool
    assets_file_exists: bool
    scene_valid: bool
    scene_path: str
    assets_path: str
    synced_machine_count: int
    last_sync_at: Optional[datetime] = None
    active_ws_clients: int = 0
    capabilities: Dict[str, bool] = Field(default_factory=dict)


class DigitalTwinSyncResponse(BaseModel):
    """Result of synchronizing PostgreSQL telemetry & agent context to OpenUSD."""

    synced_count: int
    usd_stage_updated: bool
    openusd_pxr_used: bool
    stage_path: str
    synced_at: datetime
    machines: List[DigitalTwinMachineState]
