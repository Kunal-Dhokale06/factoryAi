# FactoryMind AI — Development Roadmap

## Phase Overview

| Phase | Name | Primary Deliverable | Exit Criteria |
|---|---|---|---|
| **Phase 1** *(Current)* | Project Foundation & System Architecture | Architecture docs, canonical contracts, project folder scaffolding | All 8 architecture docs complete; clean repo scaffold verified |
| **Phase 2** | Core Backend, Database, Simulator & Live Telemetry | PostgreSQL + pgvector schema, FastAPI REST/WS core, Sensor Simulator, basic React live telemetry shell | Telemetry streams 1 Hz from simulator -> DB -> WebSocket -> Recharts UI; unit tests pass |
| **Phase 3** | Multi-Agent LangGraph Runtime & NVIDIA NIM Integration | All 4 independent agents, shared `FactoryWorkflowState`, real NVIDIA NIM LLM calls, HIL `interrupt()`/`resume()`, initial `nvidia-nat` config | End-to-end anomaly -> prediction -> decision -> human approval -> execution verified with real NIM & unit tests |
| **Phase 4** | RAG Knowledge Base & Frontend Operational Console | NVIDIA Embedding NIM ingestion, `pgvector` hybrid retrieval, full React UI (Workflows, Approvals, Knowledge, Machine Detail) | Decisions cite real SOP chunks from `knowledge_base/`; full operator approval flow works in UI |
| **Phase 5** | NVIDIA Omniverse & OpenUSD Digital Twin Integration | OpenUSD factory stage (`.usda`), Python Omniverse Bridge consuming `/ws/twin`, visual machine health & execution sync, optional Isaac Sim hook | Live machine faults and Agent 4 actions reflect on OpenUSD prim attributes in real time |
| **Phase 6** | NeMo Agent Toolkit Evaluation, Hardening & Demo | `nat eval` trajectory & RAGAS benchmark suite, load/resilience testing, observability trace export, internship demo scenarios | Reproducible fault-to-resolution demo + `nat eval` scorecard & CI test suite green |

---

## Detailed Phase Breakdown

### Phase 1 — Project Foundation & System Architecture *(Completed in this milestone)*
- Requirements analysis and layered system design.
- 4-agent definitions, communication contracts, and HIL governance model.
- Canonical `SensorReading` data model and PostgreSQL + `pgvector` ERD.
- REST + WebSocket API contracts and NVIDIA / Omniverse integration plans.
- Complete directory scaffolding across `backend/`, `frontend/`, `digital_twin/`, `eval/`, and `knowledge_base/`.

### Phase 2 — Core Backend, Persistence & Factory Telemetry Simulator
1. **Database & Migrations**: Implement SQLAlchemy 2.0 ORM models (`machines`, `production_lines`, `sensor_readings`, `workflow_runs`, `approval_requests`, etc.), configure Alembic, seed initial factory line (`LINE-A` with 4 machines).
2. **Typed Settings & Error Handling**: Implement `pydantic-settings` configuration loader, structured JSON logging, and uniform `ErrorResponse` middleware.
3. **Factory Sensor Simulator**: Build physics-inspired telemetry generator with realistic baselines plus deterministic fault injection profiles (`bearing_wear`, `thermal_runaway`, `hydraulic_pressure_drop`, `motor_overcurrent`).
4. **FastAPI REST & WebSocket Hub**: Implement `/api/v1/health`, `/machines`, `/telemetry`, `/simulator/*`, and `/ws/telemetry`.
5. **Frontend Skeleton & Live Charts**: Bootstrap React + Vite + TypeScript + Tailwind + Recharts telemetry dashboard showing live machine cards and time-series charts.

### Phase 3 — Four Independent Agents, LangGraph & NVIDIA NIM
1. **NVIDIA NIM Client**: Implement async OpenAI-compatible Nemotron wrapper with real connectivity probing and zero-fake-success guarantees.
2. **Four Independent Agents**:
   - Monitoring Agent (deterministic stats + Nemotron correlation).
   - Predictive Intelligence Agent (RUL trend regression + incident lookup + Nemotron synthesis).
   - Decision-Making Agent (risk-tier policy guardrail + Nemotron plan generation).
   - Execution & Orchestration Agent (idempotent machine/CMMS/twin action dispatch).
3. **LangGraph StateGraph & PostgreSQL Checkpointer**: Wire agents together with `interrupt()` / `Command(resume=...)` for HIL approval gates.
4. **NeMo Agent Toolkit Integration**: Wrap the compiled graph with `nvidia-nat` (`langgraph_wrapper`) for trace capture.

### Phase 4 — RAG Knowledge Base & Full Operator UI
1. **Industrial Knowledge Corpus**: Populate `knowledge_base/documents/` with realistic CNC, hydraulic press, and conveyor SOPs & OEM maintenance specs.
2. **NVIDIA Embedding NIM + `pgvector` Pipeline**: Chunk documents (`input_type="passage"`), store HNSW-indexed vectors, and implement hybrid query retrieval (`input_type="query"`).
3. **Complete Frontend Operator Views**:
   - Multi-Agent Workflow Timeline & Trace Inspector.
   - Human-in-the-Loop Approval Queue with risk badge, SOP citations, and override inputs.
   - Fault Injection Simulator Control Panel.
   - Knowledge Base Search & Ingestion UI.

### Phase 5 — 3D Digital Twin (OpenUSD + Omniverse + Optional Isaac Sim)
1. **OpenUSD Factory Stage**: Author `/Factory/Lines/LINE_A/*` `.usda` assets with `factorymind:*` custom attributes and status beacons.
2. **Omniverse Bridge**: Implement `digital_twin/omniverse_bridge` consuming `/ws/twin` and updating USD stage attributes in real time.
3. **Optional Isaac Sim Cell**: Add standalone `SimulationApp` robotics extension publishing `ROBOT-ARM-01` joint telemetry and reacting to `HALT_CELL_FEED` / `REROUTE_WIP` commands.

### Phase 6 — Evaluation, Observability & Final Polish
1. **Automated Evaluation (`nat eval`)**: Build trajectory and RAGAS evaluation datasets in `eval/datasets/` and generate quantitative accuracy/latency reports.
2. **Resilience & Integration Testing**: Test NIM outage fallbacks, concurrent HIL approval locking, and WebSocket reconnect behavior.
3. **Demo Playbook**: Document repeatable end-to-end fault injection → prediction → SOP-grounded decision → operator approval → digital twin update walkthrough.
