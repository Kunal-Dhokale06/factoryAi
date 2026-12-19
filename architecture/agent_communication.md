# FactoryMind AI — Agent Communication Contracts & Shared State

## 1. Communication Model

Agents in FactoryMind AI do **not** pass unstructured free-text chat histories between each other. Instead, all inter-agent communication uses **strongly typed Pydantic v2 contracts** embedded inside a shared LangGraph state object (`FactoryWorkflowState`) and mirrored as immutable audit events (`AgentMessageEnvelope`) in PostgreSQL.

This provides:
- Schema validation at every handoff boundary.
- Deterministic replay and debugging of failed workflows.
- Clean compatibility with `nvidia-nat` tracing and `trajectory` evaluation.

---

## 2. Shared LangGraph Workflow State (`FactoryWorkflowState`)

```python
from typing import Annotated, Literal, Optional
from typing_extensions import TypedDict
from operator import add

class FactoryWorkflowState(TypedDict):
    # Workflow identity & metadata
    workflow_run_id: str
    trigger_source: Literal["telemetry_stream", "manual_inspection", "scheduled_sweep"]
    machine_id: str
    line_id: str
    started_at: str  # ISO-8601 UTC

    # Input telemetry snapshot
    telemetry_window: list[dict]        # Serialized SensorReading[]
    machine_profile: dict               # Serialized MachineAsset + thresholds

    # Agent 1 -> Agent 2
    anomaly_report: Optional[dict]      # Serialized AnomalyReport

    # Agent 2 -> Agent 3
    failure_prediction: Optional[dict]  # Serialized FailurePrediction

    # Agent 3 -> HIL Gate / Agent 4
    operational_decision: Optional[dict]# Serialized OperationalDecision

    # Human-in-the-Loop Governance
    hil_required: bool
    approval_status: Literal["NOT_REQUIRED", "PENDING", "APPROVED", "REJECTED", "EXPIRED"]
    approval_payload: Optional[dict]    # Serialized ApprovalDecision

    # Agent 4 Output
    execution_result: Optional[dict]    # Serialized ExecutionResult

    # Append-only inter-agent message & trace log
    agent_messages: Annotated[list[dict], add]  # AgentMessageEnvelope[]
    errors: Annotated[list[dict], add]          # Structured AgentError[]
    current_stage: Literal[
        "MONITORING",
        "PREDICTIVE",
        "DECISION",
        "AWAITING_APPROVAL",
        "EXECUTION",
        "COMPLETED",
        "REJECTED",
        "FAILED",
    ]
```

---

## 3. Typed Inter-Agent Payload Contracts

### 3.1 `AnomalyReport` (Agent 1 → Agent 2)

```json
{
  "report_id": "uuid",
  "machine_id": "CNC-MILL-01",
  "window_start": "2026-12-18T09:30:00Z",
  "window_end": "2026-12-18T09:31:00Z",
  "anomaly_detected": true,
  "severity": "HIGH",
  "anomalous_metrics": [
    {
      "metric": "vibration_mm_s",
      "observed_value": 11.4,
      "baseline_mean": 2.1,
      "z_score": 5.8,
      "threshold_exceeded": "WARNING_HIGH"
    },
    {
      "metric": "temperature_c",
      "observed_value": 89.2,
      "baseline_mean": 62.0,
      "z_score": 3.4,
      "threshold_exceeded": "WARNING_HIGH"
    }
  ],
  "symptom_summary": "Sustained tri-axial vibration surge accompanied by rising spindle housing temperature.",
  "confidence": 0.93,
  "reasoning_mode": "hybrid_nim"
}
```

### 3.2 `FailurePrediction` (Agent 2 → Agent 3)

```json
{
  "prediction_id": "uuid",
  "report_id": "uuid",
  "machine_id": "CNC-MILL-01",
  "predicted_fault_type": "SPINDLE_BEARING_DEGRADATION",
  "failure_probability": 0.84,
  "estimated_rul_hours": 6.5,
  "urgency_horizon": "IMMEDIATE_SHIFT",
  "contributing_factors": [
    "Vibration RMS slope +0.42 mm/s per 10 min",
    "Thermal correlation (+27.2 C above baseline)",
    "1,420 operating hours since last bearing lubrication"
  ],
  "similar_incident_ids": ["inc-2026-08-14-03"],
  "confidence": 0.87
}
```

### 3.3 `OperationalDecision` (Agent 3 → HIL Gate / Agent 4)

```json
{
  "decision_id": "uuid",
  "prediction_id": "uuid",
  "machine_id": "CNC-MILL-01",
  "risk_tier": "HIGH",
  "requires_human_approval": true,
  "recommended_plan": {
    "plan_id": "plan-spindle-derate-inspect",
    "title": "Controlled Cycle Completion, Feed-Rate Derating (50%), and Priority Bearing Inspection",
    "steps": [
      {
        "step_order": 1,
        "action_type": "MACHINE_SETPOINT_UPDATE",
        "target_id": "CNC-MILL-01",
        "parameters": {"max_rpm_pct": 50, "feed_rate_pct": 50}
      },
      {
        "step_order": 2,
        "action_type": "CREATE_WORK_ORDER",
        "target_id": "CMMS-DEFAULT",
        "parameters": {"priority": "P1", "category": "SPINDLE_BEARING", "due_within_hours": 4}
      },
      {
        "step_order": 3,
        "action_type": "TWIN_VISUAL_ALERT",
        "target_id": "/Factory/Lines/LINE_A/CNC_MILL_01",
        "parameters": {"status_color": "AMBER_PULSE", "highlight_part": "SpindleAssembly"}
      }
    ]
  },
  "alternative_plans": [
    {
      "plan_id": "plan-immediate-estop",
      "title": "Immediate Controlled Spindle Halt",
      "tradeoff_note": "Zero bearing seizure risk, but scraps current workpiece in chuck."
    }
  ],
  "cited_sop_refs": [
    {
      "document_id": "sop-cnc-spindle-04",
      "chunk_id": "chunk-19",
      "title": "CNC Spindle Thermal & Vibration Escalation SOP v2.1",
      "relevance_score": 0.91
    }
  ],
  "rationale": "Per SOP-CNC-04 Section 3.2, vibration > 10 mm/s with temperature > 85 C requires immediate 50% derating and P1 inspection before reaching 95 C hard trip."
}
```

### 3.4 `ApprovalDecision` (Human Operator → Agent 4)

```json
{
  "approval_id": "uuid",
  "decision_id": "uuid",
  "workflow_run_id": "uuid",
  "status": "APPROVED",
  "reviewer_id": "operator.alex",
  "comment": "Approved 50% derating to finish current titanium batch cleanly; technician dispatched.",
  "override_parameters": null,
  "reviewed_at": "2026-12-18T09:32:15Z"
}
```

### 3.5 `ExecutionResult` (Agent 4 → Backend / Digital Twin)

```json
{
  "execution_id": "uuid",
  "decision_id": "uuid",
  "workflow_run_id": "uuid",
  "execution_status": "SUCCEEDED",
  "dispatched_actions": [
    {
      "step_order": 1,
      "action_type": "MACHINE_SETPOINT_UPDATE",
      "idempotency_key": "wf-uuid-step-1",
      "status": "EXECUTED",
      "response_summary": "CNC-MILL-01 capped at 50% feed/RPM"
    },
    {
      "step_order": 2,
      "action_type": "CREATE_WORK_ORDER",
      "idempotency_key": "wf-uuid-step-2",
      "status": "EXECUTED",
      "response_summary": "Created Work Order WO-2026-1042"
    },
    {
      "step_order": 3,
      "action_type": "TWIN_VISUAL_ALERT",
      "idempotency_key": "wf-uuid-step-3",
      "status": "QUEUED_TO_BRIDGE",
      "response_summary": "Published USD state update to Omniverse bridge"
    }
  ],
  "completed_at": "2026-12-18T09:32:18Z"
}
```

---

## 4. Inter-Agent Message Envelope (`AgentMessageEnvelope`)

Every transition appends a structured envelope to `agent_messages` and persists it to `agent_events` for workflow history, UI timelines, and observability:

```json
{
  "message_id": "uuid",
  "workflow_run_id": "uuid",
  "correlation_id": "uuid",
  "from_agent": "predictive_agent",
  "to_agent": "decision_agent",
  "message_type": "FAILURE_PREDICTION_EMITTED",
  "timestamp": "2026-12-18T09:31:04Z",
  "latency_ms": 412,
  "token_usage": {"prompt_tokens": 680, "completion_tokens": 195},
  "payload_ref": "prediction_id:uuid",
  "summary": "Predicted SPINDLE_BEARING_DEGRADATION (p=0.84, RUL=6.5h)"
}
```

---

## 5. Human-in-the-Loop (HIL) Interrupt & Resume Protocol

```mermaid
sequenceDiagram
    participant LG as LangGraph Runtime
    participant DB as PostgreSQL Checkpointer
    participant API as FastAPI / WebSocket Hub
    participant UI as Operator Dashboard
    participant EX as Execution Agent

    LG->>LG: Decision Agent sets requires_human_approval=True
    LG->>DB: Persist checkpoint & ApprovalRequest (PENDING)
    LG->>API: Pause via interrupt() -> emit workflow.approval_required
    API-->>UI: WebSocket push (ApprovalRequest payload)
    UI->>API: POST /api/v1/approvals/{id}/resolve (APPROVED / REJECTED)
    API->>DB: Update ApprovalRequest & audit log
    API->>LG: graph.invoke(Command(resume=approval_payload), thread_id)
    alt APPROVED
        LG->>EX: Execute approved steps (with optional operator overrides)
        EX->>API: Emit workflow.completed & twin.state_updated
    else REJECTED
        LG->>API: Mark workflow REJECTED & log operator rationale
    end
```

### Timeout & Escalation Policy
- Each `ApprovalRequest` has an explicit `expires_at` SLA (configurable by risk tier, e.g., 5 minutes for `CRITICAL`, 15 minutes for `HIGH`).
- If an approval expires without operator input, a background sweep marks the request `EXPIRED` and transitions the workflow to safe notification mode—never silently auto-executing a critical action.
