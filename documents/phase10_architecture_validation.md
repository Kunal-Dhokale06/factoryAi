# FactoryMind AI — Phase 10 Architecture Validation

## 1. End-to-End Architecture Verification

The implemented FactoryMind AI platform matches the phased multi-agent, database, API, NVIDIA NIM, and hybrid OpenUSD + React Three Fiber design:

```text
Smart Factory Simulator (5 machines: M-101..M-105)
   │  (async reading stream + REST /api/simulation/* + WS /ws/factory)
   ▼
1. Monitoring Agent (backend/app/agents/monitoring_agent.py)
   │  Deterministic threshold detection, deduplication, resolution -> PostgreSQL + WS
   ▼  AgentMessage (monitoring_agent -> predictive_intelligence_agent)
2. Predictive Intelligence Agent (backend/app/agents/predictive_agent.py)
   │  Windowed sensor trend analysis, heuristic risk scoring (0-100), failure patterns -> PostgreSQL + WS
   ▼  AgentMessage (predictive_intelligence_agent -> decision_making_agent)
3. Decision-Making Agent (backend/app/agents/decision_agent.py)
   │  Configurable Business Rules A-F, conflict detection, HIL flagging -> PostgreSQL + WS
   ▼  AgentMessage (decision_making_agent -> execution_orchestration_agent)
4. Execution & Orchestration Agent (backend/app/agents/orchestration_agent.py)
   │  Stateful workflow machine, idempotent execution, retry policy, HIL gate -> PostgreSQL + WS
   ├──[requires_human_approval = true]──▶ Human Approval Center (/api/approvals/{id}/approve|reject)
   └──[approved or auto-eligible]───────▶ SimulatedExecutionAdapter (simulation mode only)
   │
   ▼
Digital Twin Layer (backend/app/digital_twin/ + omniverse/ + React Three Fiber 3D Viewer)
   └─ Synchronized via /api/digital-twin/* and WS /ws/factory (read-only visualization)
```

---

## 2. Database & Migration Validation (Supabase PostgreSQL)

Verified directly against live Supabase PostgreSQL (`verify_phase10_supabase.py`):
- **Alembic revision head**: `0006_phase7_rag_pgvector` (single linear chain `0001` through `0006`).
- **Tables present (`25` total in `public` schema)**:
  - Simulator: `factory_machines` (`5` seeded rows `M-101`..`M-105`), `sensor_readings`, `factory_events`, `simulation_state`
  - Monitoring: `monitoring_findings`, `agent_messages`, `monitoring_agent_state`
  - Predictive: `predictive_assessments`, `failure_patterns`, `maintenance_recommendations`, `predictive_agent_state`
  - Decision: `operational_decisions`, `decision_evidence`, `rule_evaluation_results`, `approval_records`, `decision_history`, `decision_agent_state`
  - Orchestration: `execution_workflows`, `workflow_approval_requests`, `execution_records`, `workflow_history`, `orchestration_agent_state`
  - Phase 7 RAG schema (deferred from Phase 8–10 UI): `knowledge_documents`, `knowledge_chunks`, plus `alembic_version`
- **Referential Integrity**: `32` foreign key constraints and `117` indexes verified.
- **SQL Safety**: Zero interpolated SQL strings in backend code (`select(...)` ORM queries throughout; only `SELECT 1` health probe uses `sqlalchemy.text`).

---

## 3. Agent Responsibility & Independence Boundaries

- **Monitoring Agent**: Deterministic threshold checks (`MonitoringConfig`) with active-incident deduplication and automatic resolution on normalized readings.
- **Predictive Intelligence Agent**: Transparent rule-based heuristic risk scores (`0–100`) and trend rates (`rate_of_change_per_min`), explicitly distinguished from ML probabilities.
- **Decision-Making Agent**: Deterministic rules (`Rules A–F`), priority scoring (`priority_score`), and conflict recording; enforces `requires_human_approval=True` for critical temperature, breakdown/isolation, and shutdown recommendations.
- **Execution & Orchestration Agent**: Enforces state transition guards (`received -> validating -> awaiting_approval -> approved -> executing -> completed`, or `rejected`/`failed`/`cancelled`), idempotency keys, retry limits, and `SimulatedExecutionAdapter` (`execution_mode="simulation"` enforced by `DomainValidationError`).

---

## 4. NVIDIA & Digital Twin Boundary Validation

- **NVIDIA NIM & Nemotron**: Configured via `backend/.env` (`NVIDIA_AI_ENABLED=true`, `NVIDIA_NIM_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b`, `NVIDIA_EMBEDDING_MODEL=nvidia/nemotron-3.5-embed-1b`, `NVIDIA_EMBEDDING_DIM=2048`). Live inference and embeddings are verified (`HTTP 200`), advisory-only, and never bypass deterministic safety rules or human approvals.
- **Hybrid Digital Twin**: Uses `usd-core 0.26.8` (`pxr.Usd`) to generate and validate `omniverse/assets/machine_assemblies.usda` and `omniverse/scenes/factory_main.usda` (`42` prims, `5` machines), paired with React Three Fiber + Three.js (`0.169.0`) + `@react-three/drei` in the browser for Intel integrated graphics compatibility.
