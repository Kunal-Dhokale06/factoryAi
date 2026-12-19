"""Maps PostgreSQL factory machines, events, and agent outputs to Digital Twin state."""

from __future__ import annotations

from typing import Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.digital_twin.schemas import (
    DigitalTwinMachineState,
    MachineSpatialPose,
    TwinAnomalySummary,
    TwinDecisionSummary,
    TwinEventSummary,
    TwinPredictiveSummary,
    TwinWorkflowSummary,
)
from app.digital_twin.usd_scene import (
    MACHINE_LAYOUTS,
    STATUS_BEACON_COLORS,
    resolve_visual_state,
)
from app.models.decision import OperationalDecision
from app.models.factory import FactoryEvent, FactoryMachine
from app.models.monitoring import MonitoringFinding
from app.models.orchestration import ExecutionWorkflow, WorkflowApprovalRequest
from app.models.predictive import PredictiveAssessment


async def build_twin_machines_state(
    session: AsyncSession,
    machine_id: Optional[str] = None,
) -> List[DigitalTwinMachineState]:
    """Load real backend telemetry and latest multi-agent outputs for digital twin machines."""
    stmt = select(FactoryMachine).order_by(FactoryMachine.id)
    if machine_id is not None:
        stmt = stmt.where(FactoryMachine.id == machine_id)
    machines = (await session.execute(stmt)).scalars().all()
    if not machines:
        return []

    target_ids = [m.id for m in machines]

    # Active Monitoring findings
    finding_rows = (
        await session.execute(
            select(MonitoringFinding)
            .where(
                MonitoringFinding.machine_id.in_(target_ids),
                MonitoringFinding.status == "active",
            )
            .order_by(desc(MonitoringFinding.detection_timestamp))
        )
    ).scalars().all()
    anomalies_by_machine: Dict[str, List[TwinAnomalySummary]] = {mid: [] for mid in target_ids}
    for f in finding_rows:
        anomalies_by_machine.setdefault(f.machine_id, []).append(
            TwinAnomalySummary(
                anomaly_id=f.id,
                sensor_name=f.sensor_name,
                observed_value=f.observed_value,
                anomaly_type=f.anomaly_type,
                severity=f.severity,
                explanation=f.explanation,
                status=f.status,
                detection_timestamp=f.detection_timestamp,
            )
        )

    # Latest Predictive assessment per machine
    pred_rows = (
        await session.execute(
            select(PredictiveAssessment)
            .where(PredictiveAssessment.machine_id.in_(target_ids))
            .order_by(desc(PredictiveAssessment.prediction_timestamp))
        )
    ).scalars().all()
    pred_by_machine: Dict[str, TwinPredictiveSummary] = {}
    for p in pred_rows:
        if p.machine_id not in pred_by_machine:
            pred_by_machine[p.machine_id] = TwinPredictiveSummary(
                assessment_id=p.id,
                failure_risk_score=p.failure_risk_score,
                risk_level=p.risk_level,
                potential_failure_category=p.potential_failure_category,
                recommended_action=p.recommended_action,
                explanation=p.explanation,
                prediction_timestamp=p.prediction_timestamp,
            )

    # Latest Decision per machine
    dec_rows = (
        await session.execute(
            select(OperationalDecision)
            .where(OperationalDecision.machine_id.in_(target_ids))
            .order_by(desc(OperationalDecision.created_at))
        )
    ).scalars().all()
    dec_by_machine: Dict[str, TwinDecisionSummary] = {}
    for d in dec_rows:
        if d.machine_id not in dec_by_machine:
            dec_by_machine[d.machine_id] = TwinDecisionSummary(
                decision_id=d.id,
                decision_priority=d.decision_priority,
                priority_score=d.priority_score,
                recommended_action=d.recommended_action,
                decision_status=d.decision_status,
                requires_human_approval=d.requires_human_approval,
                created_at=d.created_at,
            )

    # Latest Workflow + Approval per machine
    wf_rows = (
        await session.execute(
            select(ExecutionWorkflow)
            .where(ExecutionWorkflow.machine_id.in_(target_ids))
            .order_by(desc(ExecutionWorkflow.updated_at))
        )
    ).scalars().all()
    wf_by_machine: Dict[str, TwinWorkflowSummary] = {}
    wf_ids = []
    for wf in wf_rows:
        if wf.machine_id not in wf_by_machine:
            wf_ids.append(wf.id)
            wf_by_machine[wf.machine_id] = TwinWorkflowSummary(
                workflow_id=wf.id,
                current_state=wf.current_state,
                recommended_action=wf.recommended_action,
                requires_human_approval=wf.requires_human_approval,
                approval_status=None,
                updated_at=wf.updated_at,
            )
    if wf_ids:
        app_rows = (
            await session.execute(
                select(WorkflowApprovalRequest).where(
                    WorkflowApprovalRequest.workflow_id.in_(wf_ids)
                )
            )
        ).scalars().all()
        app_by_wf = {ap.workflow_id: ap.approval_status for ap in app_rows}
        for summary in wf_by_machine.values():
            summary.approval_status = app_by_wf.get(summary.workflow_id)

    # Recent Factory events (up to 5 per machine)
    ev_rows = (
        await session.execute(
            select(FactoryEvent)
            .where(FactoryEvent.machine_id.in_(target_ids))
            .order_by(desc(FactoryEvent.timestamp))
            .limit(40)
        )
    ).scalars().all()
    events_by_machine: Dict[str, List[TwinEventSummary]] = {mid: [] for mid in target_ids}
    for ev in ev_rows:
        bucket = events_by_machine.setdefault(ev.machine_id, [])
        if len(bucket) < 5:
            bucket.append(
                TwinEventSummary(
                    event_id=ev.id,
                    event_type=ev.event_type,
                    sensor_name=ev.sensor_name,
                    observed_value=ev.observed_value,
                    severity=ev.severity,
                    event_description=ev.event_description,
                    is_active=ev.is_active,
                    timestamp=ev.timestamp,
                )
            )

    results: List[DigitalTwinMachineState] = []
    for index, m in enumerate(machines):
        layout = MACHINE_LAYOUTS.get(m.id)
        pos = list(layout.position) if layout else [(-8.0 + index * 4.0), 0.0, 0.0]
        dims = list(layout.dimensions) if layout else [2.0, 2.0, 2.0]
        zone_r = layout.safety_zone_radius if layout else 2.0
        twin_prim_path = layout.twin_prim_path if layout else f"/Factory/ProductionLine/{m.id}"

        visual_state = resolve_visual_state(m.health_status, m.operating_status)
        beacon_rgb = list(STATUS_BEACON_COLORS[visual_state])

        results.append(
            DigitalTwinMachineState(
                machine_id=m.id,
                name=m.name,
                machine_type=m.machine_type,
                line_id=m.line_id,
                usd_prim_path=m.usd_prim_path,
                twin_prim_path=twin_prim_path,
                operating_status=m.operating_status,
                health_status=m.health_status,
                health_score=m.health_score,
                production_count=m.production_count,
                latest_readings=m.latest_readings or {},
                sensor_config=m.sensor_config or {},
                updated_at=m.updated_at,
                pose=MachineSpatialPose(
                    position=pos,
                    rotation_deg=[0.0, 0.0, 0.0],
                    dimensions=dims,
                    safety_zone_radius=zone_r,
                    beacon_color_rgb=beacon_rgb,
                    visual_state=visual_state,
                ),
                active_anomalies=anomalies_by_machine.get(m.id, []),
                latest_predictive=pred_by_machine.get(m.id),
                latest_decision=dec_by_machine.get(m.id),
                latest_workflow=wf_by_machine.get(m.id),
                recent_events=events_by_machine.get(m.id, []),
            )
        )

    return results
