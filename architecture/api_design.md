# FactoryMind AI — Backend API & WebSocket Design

## 1. API Architectural Principles

- **Framework**: FastAPI (async) + Pydantic v2 for strict request/response validation and OpenAPI schema generation.
- **Versioning**: All REST routes live under `/api/v1`.
- **Uniform Error Contract**: Every error returns a typed `ErrorResponse` envelope (`code`, `message`, `details`, `trace_id`, `timestamp`) with standard HTTP status codes (`400`, `404`, `409`, `422`, `502`, `503`).
- **Real-Time Streaming**: Dedicated WebSocket channels push telemetry, workflow transitions, human approval prompts, and digital twin synchronization events without polling.

---

## 2. REST API Endpoints (`/api/v1`)

### 2.1 System & Integration Health

| Method | Path | Purpose | Notes |
|---|---|---|---|
| `GET` | `/api/v1/health` | Liveness + dependency status (DB, NIM, Twin Bridge) | Reports honest connection state (`connected \| unconfigured \| unreachable`), never faked |
| `GET` | `/api/v1/metrics/overview` | Factory KPI summary (OEE proxy, active alerts, pending approvals) | Aggregates live DB state |

### 2.2 Factory Assets & Telemetry

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/lines` | List production lines and attached machines |
| `GET` | `/api/v1/machines` | List all machines with current state and threshold profiles |
| `GET` | `/api/v1/machines/{machine_id}` | Detailed machine view + latest sensor snapshot |
| `POST` | `/api/v1/telemetry/ingest` | Ingest a `SensorReading` or batch (used by simulator or external adapters) |
| `GET` | `/api/v1/machines/{machine_id}/telemetry` | Query historical telemetry window (`from`, `to`, `limit`, `downsample`) |

### 2.3 Sensor Simulator & Fault Injection (Control API)

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/simulator/status` | Current simulation running state, tick rate, active fault scenarios |
| `POST` | `/api/v1/simulator/start` | Start telemetry simulation loop (`tick_hz`, `machine_ids`) |
| `POST` | `/api/v1/simulator/stop` | Pause simulation loop |
| `POST` | `/api/v1/simulator/faults/inject` | Inject deterministic degradation/fault scenario (e.g., `bearing_wear`, `hydraulic_leak`, `thermal_runaway`) |
| `POST` | `/api/v1/simulator/faults/clear` | Clear injected fault on a target machine |

### 2.4 Agentic Workflows & Independent Agent Execution

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/workflows/trigger` | Trigger full 4-agent LangGraph orchestration for a `machine_id` |
| `GET` | `/api/v1/workflows` | List workflow runs with filters (`status`, `machine_id`, `limit`, `offset`) |
| `GET` | `/api/v1/workflows/{workflow_run_id}` | Full workflow state, anomaly, prediction, decision, approval, actions, and `agent_events` trace |
| `POST` | `/api/v1/agents/monitoring/evaluate` | Independently invoke Monitoring Agent on a telemetry payload |
| `POST` | `/api/v1/agents/predictive/evaluate` | Independently invoke Predictive Agent on an `AnomalyReport` |
| `POST` | `/api/v1/agents/decision/evaluate` | Independently invoke Decision Agent on a `FailurePrediction` |

### 2.5 Human-in-the-Loop (HIL) Approvals & Maintenance

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/approvals` | List approval requests (`status=PENDING` default) |
| `POST` | `/api/v1/approvals/{approval_id}/resolve` | Submit `APPROVED` or `REJECTED` decision with reviewer comment & optional parameter overrides; resumes LangGraph `interrupt()` |
| `GET` | `/api/v1/work-orders` | List generated maintenance work orders |
| `PATCH` | `/api/v1/work-orders/{work_order_id}` | Update work order lifecycle (`IN_PROGRESS`, `COMPLETED`) |

### 2.6 RAG Knowledge Base

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/knowledge/documents` | List indexed OEM manuals and SOP documents |
| `POST` | `/api/v1/knowledge/documents/ingest` | Ingest/re-index documents from `knowledge_base/documents` or upload payload using NVIDIA Embedding NIM |
| `POST` | `/api/v1/knowledge/search` | Semantic vector search diagnostic endpoint returning top-k chunks and similarity scores |

### 2.7 Digital Twin Bridge Control

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/twin/status` | Omniverse / OpenUSD bridge connection status and stage sync timestamp |
| `GET` | `/api/v1/twin/snapshot` | Current serialized scene state mapped to `usd_prim_path` entries |
| `POST` | `/api/v1/twin/sync` | Force-push current machine states to connected Omniverse bridge clients |

---

## 3. Typed Schema Examples (Pydantic v2)

```python
class ErrorResponse(BaseModel):
    code: str               # e.g. "NIM_ENDPOINT_UNREACHABLE", "APPROVAL_EXPIRED"
    message: str
    details: dict[str, Any] = {}
    trace_id: str
    timestamp: datetime

class TriggerWorkflowRequest(BaseModel):
    machine_id: str
    trigger_source: Literal["telemetry_stream", "manual_inspection", "scheduled_sweep"] = "manual_inspection"
    window_size: int = Field(default=60, ge=5, le=1000)

class ResolveApprovalRequest(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    reviewer_id: str = Field(min_length=2, max_length=128)
    comment: str = Field(min_length=1, max_length=2000)
    override_parameters: Optional[dict[str, Any]] = None
```

---

## 4. WebSocket Protocol

All WebSocket endpoints emit JSON envelopes using a consistent structure:

```json
{
  "channel": "workflows",
  "event_type": "workflow.approval_required",
  "timestamp": "2026-12-18T09:31:08Z",
  "correlation_id": "uuid",
  "data": {}
}
```

### Channels

1. **`/ws/telemetry`** (Optional query param `?machine_id=CNC-MILL-01`)
   - `telemetry.reading`: Live `SensorReading` frames (1 Hz per machine).
   - `machine.state_changed`: State transition events (`RUNNING` → `WARNING` / `FAULT`).
2. **`/ws/workflows`**
   - `workflow.started`
   - `agent.step_completed` (live agent progress updates for UI timeline)
   - `workflow.approval_required` (triggers HIL alert banner/modal in UI)
   - `workflow.approval_resolved`
   - `workflow.completed` / `workflow.failed`
3. **`/ws/twin`** (Consumed by Frontend Twin Monitor + `digital_twin/omniverse_bridge`)
   - `twin.state_delta` (machine status color, RPM, thermal heatmap value, fault marker at `usd_prim_path`)
   - `twin.command_ack` (acknowledgment from Omniverse Kit bridge when USD stage attributes update)

---

## 5. Error Handling & Resilience Rules

- **External NIM Failures**: Typed `NimServiceError` distinguishes `UNCONFIGURED` (missing `NVIDIA_API_KEY`), `AUTH_FAILED` (`401/403`), `RATE_LIMITED` (`429`), and `UNREACHABLE` (timeout/DNS). Monitoring Agent falls back to deterministic mode; Decision/Predictive Agents surface explicit degraded errors rather than fabricating LLM output.
- **Idempotency**: Action execution endpoints and `ActionExecutor` require unique `idempotency_key` values per step so retries never double-trigger machine commands or duplicate work orders.
- **Concurrency Safety**: Resolving an `ApprovalRequest` uses an optimistic/transactional `WHERE status = 'PENDING'` update so two operators cannot resolve the same gate concurrently.
