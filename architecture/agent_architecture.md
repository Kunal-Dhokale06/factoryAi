# FactoryMind AI — Multi-Agent Architecture

## 1. Design Philosophy

FactoryMind AI rejects monolithic "single-chatbot" prompts in favor of **four specialized, independently testable agents** coordinated by a **LangGraph `StateGraph`** and instrumented by **NVIDIA NeMo Agent Toolkit (`nvidia-nat`)**.

Each agent:
- Has a strictly bounded responsibility, input contract, output contract, and allowed toolset.
- Combines **deterministic engineering computation** (signal math, statistical bounds, policy rules) with **NVIDIA Nemotron LLM reasoning** where contextual synthesis or planning is required.
- Can execute **independently** (e.g., via direct API/test invocation on a fixture state) or **collaboratively** inside the full factory orchestration graph.

---

## 2. Agent Topology & Workflow Graph

```mermaid
stateDiagram-v2
    [*] --> MonitoringAgent: Telemetry Window / Trigger

    MonitoringAgent --> [*]: Nominal (No Anomaly)
    MonitoringAgent --> PredictiveAgent: AnomalyDetected (severity >= LOW)

    PredictiveAgent --> DecisionAgent: FailurePrediction Ready

    DecisionAgent --> ExecutionAgent: Low/Medium Risk (Auto-Approved by Policy)
    DecisionAgent --> HumanApprovalGate: High/Critical Risk (HIL Required)

    HumanApprovalGate --> ExecutionAgent: Operator APPROVED
    HumanApprovalGate --> WorkflowClosed: Operator REJECTED / EXPIRED

    ExecutionAgent --> VerificationStep: Actions Dispatched
    VerificationStep --> [*]: Twin & Audit Synced
    WorkflowClosed --> [*]
```

---

## 3. Agent Specifications

### 3.1 Agent 1 — Monitoring Agent

| Dimension | Specification |
|---|---|
| **Primary Mission** | Continuously inspect incoming machine telemetry windows, detect statistical or rule-based anomalies, filter sensor noise, and emit structured `AnomalyReport` payloads. |
| **Inputs** | `machine_id`, sliding window of `SensorReading` records (e.g., last 60 samples), machine baseline profile (`MachineThresholdProfile`), current `machine_state`. |
| **Deterministic Tools** | `compute_window_stats` (mean, std, slope, peak-to-peak), `check_oem_thresholds` (hard warning/fault bounds), `detect_zscore_spikes`, `validate_sensor_quality` (rejects flatline/NaN sensor glitches). |
| **LLM Usage (Nemotron)** | Invoked *only* when an anomaly cluster is detected to produce a concise multi-sensor correlation summary (e.g., simultaneous vibration spike + current draw surge indicating bearing seizure vs. transient load). Does **not** run on healthy steady-state frames to preserve latency and cost. |
| **Outputs** | `AnomalyReport` (`anomaly_detected: bool`, `severity`, `anomalous_metrics`, `z_scores`, `symptom_summary`, `confidence`). |
| **Failure / Fallback Mode** | If NIM LLM is unreachable, deterministic statistical classification still emits the `AnomalyReport` with `reasoning_mode="deterministic_fallback"`. |

### 3.2 Agent 2 — Predictive Intelligence Agent

| Dimension | Specification |
|---|---|
| **Primary Mission** | Estimate failure mode, failure probability, and Remaining Useful Life (RUL) given an `AnomalyReport` and historical machine degradation trends. |
| **Inputs** | `AnomalyReport`, extended telemetry history (e.g., 24h aggregated metrics), `MachineAsset` metadata (age, hours since last maintenance, past fault history). |
| **Deterministic Tools** | `estimate_rul_trend` (linear/exponential drift projection to fault ceiling), `query_historical_incidents` (PostgreSQL lookup of prior similar anomalies on the same machine class), `retrieve_failure_signatures` (RAG lookup over fault-mode handbooks). |
| **LLM Usage (Nemotron)** | Synthesizes multi-signal degradation evidence + historical incidents + retrieved failure mode docs into a structured `FailurePrediction` with root-cause hypotheses and uncertainty explanation. |
| **Outputs** | `FailurePrediction` (`predicted_fault_type`, `failure_probability` [0..1], `estimated_rul_hours`, `urgency_horizon`, `contributing_factors`, `recommended_inspection_focus`). |
| **Independent Testability** | Testable offline by feeding synthetic `AnomalyReport` + degradation series fixtures without requiring live sensors. |

### 3.3 Agent 3 — Decision-Making Agent

| Dimension | Specification |
|---|---|
| **Primary Mission** | Formulate safe, cost-aware, SOP-compliant operational action plans and classify governance risk to determine whether execution can proceed autonomously or requires human approval. |
| **Inputs** | `AnomalyReport`, `FailurePrediction`, live production schedule context (line criticality, active batch), safety policy matrix. |
| **RAG & Tools** | `search_factory_knowledge` (NVIDIA Embedding NIM `query` + `pgvector` top-k retrieval over OEM manuals & SOPs), `evaluate_operational_impact` (downtime cost vs. failure damage risk), `check_safety_policy` (deterministic risk-tier gatekeeper). |
| **LLM Usage (Nemotron)** | Generates ranked candidate interventions (`ActionPlanOption[]`), selects the primary recommended plan grounded in cited SOP chunk IDs, and documents expected risk mitigation and side effects. |
| **Governance Policy (Deterministic Guardrail)** | The LLM **cannot** self-approve `high` or `critical` actions. A deterministic policy node inspects `action_type` and `risk_tier` (e.g., `EMERGENCY_STOP`, `LINE_REROUTE`, `THERMAL_OVERRIDE` -> mandatory `requires_human_approval = True`). |
| **Outputs** | `OperationalDecision` (`selected_plan`, `alternatives`, `cited_sop_refs`, `risk_tier`, `requires_human_approval`, `approval_rationale`). |

### 3.4 Agent 4 — Execution & Orchestration Agent

| Dimension | Specification |
|---|---|
| **Primary Mission** | Translate approved `OperationalDecision` plans into idempotent, ordered API calls across factory subsystems, CMMS/maintenance ticketing, operator alerts, and the Omniverse Digital Twin. |
| **Inputs** | `OperationalDecision`, `ApprovalDecision` (if HIL was triggered), `workflow_run_id`. |
| **Deterministic Tools** | `dispatch_machine_command` (e.g., `REDUCE_FEED_RATE`, `SCHEDULE_CONTROLLED_STOP`, `ENTER_SAFE_IDLE`), `create_maintenance_work_order`, `notify_operators` (WebSocket broadcast), `publish_twin_state_update` (Omniverse bridge event), `verify_post_action_telemetry`. |
| **LLM Usage (Nemotron)** | Used only for generating structured multi-step execution sequences or adaptive rollback messages if an execution step partially fails; actual API payloads are strictly Pydantic-validated and idempotency-keyed. |
| **Outputs** | `ExecutionResult` (`execution_status`, `dispatched_actions[]`, `work_order_id`, `twin_sync_status`, `rollback_triggered`, `audit_summary`). |

---

## 4. Shared Memory & External Knowledge (RAG) Integration

FactoryMind AI separates memory into three distinct tiers:

1. **Short-Term Workflow Memory (LangGraph State + Checkpointer)**: Scoped to a single `workflow_run_id`. Preserved across `interrupt()` / `resume()` boundaries in PostgreSQL.
2. **Episodic Operational Memory (PostgreSQL Domain Tables)**: Past `AnomalyReport`, `FailurePrediction`, `OperationalDecision`, and `ExecutionResult` records queryable by `machine_id` and `fault_type` so agents learn from factory history.
3. **Semantic Knowledge Memory (`pgvector` + NVIDIA Embedding NIM)**: Chunked OEM machine manuals, maintenance SOPs, and safety checklists embedded with `input_type="passage"` at ingestion and queried with `input_type="query"` at decision time.

---

## 5. Independent Execution & Testing Strategy

Every agent package (`monitoring/`, `predictive/`, `decision/`, `execution/`) implements a standard Python interface:

- `run(input_contract, context) -> OutputContract` (pure agent logic, usable standalone in unit tests and `nvidia-nat` functions)
- `as_langgraph_node(state: FactoryWorkflowState) -> dict` (thin adapter mapping LangGraph shared state into the agent's typed contract and returning state diffs)

This guarantees:
1. Each agent can be tested in isolation using `pytest` with mocked NIM responses and deterministic sensor fixtures.
2. Each agent or the full 4-agent graph can be wrapped by `nvidia-nat` (`langgraph_wrapper`) for automated trajectory and RAGAS evaluation.
