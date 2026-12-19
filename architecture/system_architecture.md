# FactoryMind AI — System Architecture

## 1. Executive Summary & Problem Analysis

**FactoryMind AI** is an Agentic AI Smart Factory Orchestration System designed to monitor industrial machinery in real time, detect operational anomalies, forecast component degradation and failure windows, synthesize grounded operational decisions, and execute or stage corrective actions with human-in-the-loop (HIL) governance—while synchronizing live physical/simulated state with an NVIDIA Omniverse 3D digital twin.

### 1.1 Functional & Non-Functional Requirements Analysis

| Requirement Category | Capability | Architectural Mechanism |
|---|---|---|
| **Multi-Agent Intelligence** | 4 independent specialized agents (Monitoring, Predictive Intelligence, Decision-Making, Execution & Orchestration) | Stateful LangGraph workflow nodes with strict I/O contracts, isolated unit testability, and independent execution triggers |
| **Agent Collaboration & Memory** | Agent-to-agent handoffs + shared contextual memory | Typed `FactoryWorkflowState` persisted via PostgreSQL-backed LangGraph checkpointer + domain memory tables |
| **External Knowledge (RAG)** | Grounded reasoning over SOPs, OEM manuals, and failure catalogs | NVIDIA Embedding NIM + PostgreSQL `pgvector` hybrid retrieval invoked by Decision-Making & Predictive agents |
| **Human-in-the-Loop (HIL)** | Mandatory human sign-off for critical / high-impact actions | LangGraph `interrupt()` checkpoints + `approval_requests` state machine + real-time WebSocket approval flow |
| **Action Execution & APIs** | Deterministic, auditable machine/ERP/CMMS actions | Typed Action Adapters (Machine Control Simulator, Maintenance Ticket API, Digital Twin Bridge) with idempotency keys |
| **Observability & Evaluation** | Full workflow trace history, latency/token profiling, trajectory eval | NVIDIA NeMo Agent Toolkit (`nvidia-nat`) wrapping LangGraph + structured `workflow_runs` / `agent_events` DB audit log |
| **Factory Sensor Simulation** | Realistic multi-machine telemetry + fault injection | Deterministic + stochastic `SensorSimulator` service emitting vibration, temperature, current, pressure, RPM, acoustics |
| **3D Digital Twin** | Live spatial & visual reflection of factory state + optional robotics | OpenUSD stage schema synchronized via Python Omniverse Bridge + optional NVIDIA Isaac Sim extension |

---

## 2. High-Level Layered System Architecture

```mermaid
flowchart TB
    subgraph ClientLayer["1. Presentation & Operator Control Layer (React + Vite + TypeScript + Tailwind + Recharts)"]
        UI_Dash["Factory Telemetry Dashboard"]
        UI_Agents["Multi-Agent Trace & Timeline View"]
        UI_HIL["Human Approval Gate Console"]
        UI_Twin["Digital Twin Status & Stream Controls"]
    end

    subgraph APILayer["2. Backend API & Streaming Layer (FastAPI + Pydantic + WebSockets)"]
        REST["REST Endpoints (/api/v1/*)"]
        WS["WebSocket Hub (/ws/telemetry, /ws/workflows, /ws/twin)"]
        Auth["RBAC / Operator Identity & Audit Middleware"]
    end

    subgraph OrchestrationLayer["3. Agentic Orchestration Layer (LangGraph + NVIDIA NeMo Agent Toolkit)"]
        NAT["NVIDIA NeMo Agent Toolkit (nvidia-nat)\nTracing • Profiling • Evaluation"]
        LG["LangGraph StateGraph Runtime & Checkpointer"]
        A1["1. Monitoring Agent"]
        A2["2. Predictive Intelligence Agent"]
        A3["3. Decision-Making Agent"]
        A4["4. Execution & Orchestration Agent"]
        LG --> A1 --> A2 --> A3 --> A4
        NAT -. wraps & instruments .-> LG
    end

    subgraph IntelligenceDataLayer["4. AI Services, Knowledge & Simulation Layer"]
        NIM_LLM["NVIDIA NIM (Nemotron LLM)\nOpenAI-Compatible Endpoint"]
        NIM_EMB["NVIDIA NIM (Embedding Model)\npassage / query embeddings"]
        RAG["RAG Retriever Service"]
        SIM["Factory Sensor Simulator & Fault Injector"]
        ACT["Action Executor Adapters\n(Machine API, Maintenance Work Order)"]
    end

    subgraph PersistenceLayer["5. Persistence & Vector Memory Layer (PostgreSQL + pgvector)"]
        PG_REL["Relational Tables\n(machines, telemetry, anomalies, predictions,\ndecisions, approvals, workflow_runs, audit_logs)"]
        PG_VEC["pgvector Store\n(knowledge_chunks embeddings)"]
        PG_CHK["LangGraph Checkpoints\n(interrupt / resume state)"]
    end

    subgraph DigitalTwinLayer["6. 3D Digital Twin Layer (NVIDIA Omniverse + OpenUSD + Optional Isaac Sim)"]
        BRIDGE["Omniverse State Bridge\n(WebSocket / USD Python API)"]
        USD["OpenUSD Factory Stage\n(/Factory/Lines/*/Machines/*)"]
        ISAAC["Optional: NVIDIA Isaac Sim\n(AMR / Robotic Arm Physics)"]
    end

    ClientLayer <-->|HTTPS / JSON & WSS| APILayer
    APILayer <--> LG
    APILayer <--> PG_REL
    SIM -->|Telemetry Batch & Events| APILayer
    SIM -->|Telemetry Stream| A1
    A2 --> NIM_LLM
    A3 --> RAG --> NIM_EMB
    RAG --> PG_VEC
    A3 --> NIM_LLM
    A4 --> ACT
    ACT --> BRIDGE
    APILayer <-->|Telemetry & Commands| BRIDGE
    BRIDGE <--> USD
    ISAAC -. optional extension .-> USD
    LG <--> PG_CHK
    LG --> PG_REL
```

---

## 3. Core Data & Control Flows

### 3.1 Real-Time Telemetry → Autonomous Diagnosis → Action Loop

1. **Ingestion / Simulation**: The Factory Sensor Simulator (or external telemetry adapter) generates structured `SensorReading` batches at configurable intervals (default 1 Hz per machine) and writes them to PostgreSQL while broadcasting live frames over `/ws/telemetry`.
2. **Monitoring (Agent 1)**: Consumes sliding telemetry windows, computes statistical baselines (z-score, EWMA, rate-of-change, threshold breaches), and emits an `AnomalyReport` only when a material deviation occurs (or runs periodic health sweeps).
3. **Prediction (Agent 2)**: Triggered by an `AnomalyReport` or scheduled health check. Analyzes trend slopes, historical failure signatures, and machine operating hours to compute a `FailurePrediction` (fault class, Remaining Useful Life [RUL], failure probability, confidence interval).
4. **Decision-Making (Agent 3)**: Queries the RAG pipeline (NVIDIA Embedding NIM + `pgvector`) for relevant OEM manuals, SOPs, and safety limits. Uses NVIDIA Nemotron via NIM to synthesize a structured `OperationalDecision` with ranked corrective options, risk tier (`low`, `medium`, `high`, `critical`), and whether human approval is mandatory.
5. **Human Approval Gate (Conditional)**: For `high` or `critical` risk actions (e.g., emergency spindle shutdown, line reroute, safety interlock), the LangGraph workflow enters an `interrupt()` state, persists the checkpoint, creates an `ApprovalRequest`, and pushes a live prompt to the operator dashboard over `/ws/workflows`.
6. **Execution & Orchestration (Agent 4)**: Upon autonomous clearance (`low`/`medium` policy-approved) or human `APPROVED` resolution, executes idempotent API actions (adjusting machine setpoint, creating a maintenance work order, dispatching a material handling task) and publishes visual/state updates to the OpenUSD Digital Twin Bridge.

### 3.2 Separation of Concerns

- **Frontend (`frontend/`)**: Pure presentation, live telemetry charting (Recharts), workflow graph inspection, and operator approval controls. Contains zero business/AI logic.
- **Backend API (`backend/app/api/`)**: Stateless HTTP controllers and WebSocket connection manager. Validates all payloads via Pydantic v2 schemas.
- **Agent Runtime (`backend/app/agents/`)**: Decoupled from FastAPI HTTP transport. Each agent exposes an explicit `run(state)` / typed service interface so it can be unit-tested independently with deterministic fixtures or evaluated via `nvidia-nat eval`.
- **NVIDIA Adapters (`backend/app/services/nvidia/`)**: Isolated client wrappers around OpenAI-compatible NIM endpoints (`Nemotron` chat/reasoning and `Nemotron` embeddings) and NeMo Agent Toolkit configuration—never hardcoded, strictly env-driven, and designed to fail transparently when credentials/endpoints are unavailable.
- **Digital Twin (`digital_twin/`)**: Runs out-of-process or via dedicated bridge client so Omniverse / Isaac Sim heavy GPU workloads never block the FastAPI event loop or PostgreSQL transactions.

---

## 4. Factory Sensor Data Model (Canonical Specification)

All telemetry entering FactoryMind AI—whether from the built-in simulator, physical OPC-UA/MQTT adapters, or Isaac Sim—normalizes to the canonical `SensorReading` contract:

| Field | Type | Unit | Constraints / Description |
|---|---|---|---|
| `reading_id` | `UUID` | — | Globally unique reading identifier |
| `machine_id` | `str` | — | Canonical asset ID (e.g., `CNC-MILL-01`, `PRESS-HYD-02`) |
| `line_id` | `str` | — | Production line identifier (e.g., `LINE-A`) |
| `timestamp` | `datetime` (UTC) | ISO-8601 | Reading capture timestamp |
| `machine_state` | `enum` | — | `IDLE \| RUNNING \| WARNING \| FAULT \| MAINTENANCE \| OFFLINE` |
| `temperature_c` | `float` | °C | Spindle / bearing / hydraulic oil temperature (`-20.0 .. 300.0`) |
| `vibration_mm_s` | `float` | mm/s (RMS) | Tri-axial RMS vibration velocity (`0.0 .. 100.0`) |
| `spindle_rpm` | `float` | RPM | Rotational speed (`0.0 .. 30000.0`) |
| `motor_current_a` | `float` | Amperes | Phase current draw (`0.0 .. 500.0`) |
| `hydraulic_pressure_bar` | `float` | bar | Fluid / actuator pressure (`0.0 .. 400.0`) |
| `acoustic_db` | `float` | dBA | Near-field acoustic emission (`20.0 .. 140.0`) |
| `power_kw` | `float` | kW | Instantaneous active power consumption (`0.0 .. 1000.0`) |
| `cycle_count` | `int` | count | Monotonic production cycle counter |
| `quality_flag` | `enum` | — | `VALID \| SUSPECT \| INTERPOLATED` |
| `metadata` | `dict[str, Any]` | — | Optional sensor-specific attributes (e.g., tool wear index, coolant flow) |

---

## 5. Complete Project Folder Structure

```text
FactoryAI/
├── README.md
├── .env.example
├── .gitignore
├── docker-compose.yml
├── architecture/
│   ├── system_architecture.md
│   ├── agent_architecture.md
│   ├── agent_communication.md
│   ├── database_design.md
│   ├── api_design.md
│   ├── nvidia_integration.md
│   ├── digital_twin_architecture.md
│   └── development_roadmap.md
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini
│   ├── README.md
│   └── app/
│       ├── __init__.py
│       ├── main.py
│       ├── core/                 # Settings, logging, error definitions
│       ├── api/
│       │   ├── routes/           # REST routers (health, machines, telemetry, workflows, approvals, rag, twin)
│       │   └── ws/               # WebSocket channels (telemetry, workflows, digital twin)
│       ├── agents/
│       │   ├── state.py          # Shared LangGraph state & typed communication contracts
│       │   ├── monitoring/       # Agent 1: Monitoring Agent
│       │   ├── predictive/       # Agent 2: Predictive Intelligence Agent
│       │   ├── decision/         # Agent 3: Decision-Making Agent
│       │   └── execution/        # Agent 4: Execution & Orchestration Agent
│       ├── models/               # SQLAlchemy 2.0 ORM models
│       ├── schemas/              # Pydantic v2 request/response/event schemas
│       ├── services/
│       │   ├── nvidia/           # NIM LLM, NIM Embeddings, NeMo Agent Toolkit adapters
│       │   ├── rag/              # Document chunking, indexing, pgvector hybrid retrieval
│       │   └── simulator/        # Sensor telemetry generator & fault injection profiles
│       ├── db/
│       │   └── migrations/       # Alembic migrations
│       └── tests/
│           ├── unit/             # Agent & service unit tests (mocked NIM)
│           └── integration/      # End-to-end DB, API, & live NIM verification tests
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── README.md
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── components/           # Reusable UI & Recharts telemetry components
│       ├── pages/                # Dashboard, Machines, Workflows, Approvals, Knowledge, Twin
│       ├── hooks/                # WebSocket & query hooks
│       ├── services/             # Typed API client
│       └── types/                # TypeScript domain interfaces mirroring Pydantic schemas
├── digital_twin/
│   ├── README.md
│   ├── usd/                      # OpenUSD factory layout & machine asset templates
│   ├── omniverse_bridge/         # Python OpenUSD / Omniverse state synchronization bridge
│   └── isaac_sim/                # Optional NVIDIA Isaac Sim robotic cell extension
├── eval/
│   ├── README.md                 # NeMo Agent Toolkit (nvidia-nat) evaluation configs
│   └── datasets/                 # Curated scenario & trajectory evaluation datasets
└── knowledge_base/
    ├── README.md                 # Corpus guidelines for OEM manuals & SOPs
    └── documents/                # Source markdown/PDF industrial knowledge documents
```

---

## 6. Architectural Decisions & Rationale

1. **LangGraph + `nvidia-nat` over ad-hoc LLM loops**: Industrial orchestration demands deterministic state transitions, explicit pause/resume for human approvals (`interrupt()`), crash recovery via DB checkpointers, and measurable evaluation trajectories (`nat eval`).
2. **PostgreSQL + `pgvector` as unified operational & vector store**: Eliminates multi-database synchronization drift in early phases while supporting ACID transactions for approvals/audit logs alongside vector similarity search for RAG.
3. **Strict Deterministic + LLM Hybrid Reasoning**: Signal processing (z-scores, FFT/RMS thresholds, RUL trend regressions) stays deterministic and fast in Python; NVIDIA Nemotron handles contextual synthesis, SOP/manual grounding, trade-off explanation, and multi-step orchestration planning.
4. **Decoupled Digital Twin Bridge**: OpenUSD/Omniverse updates flow asynchronously through a dedicated WebSocket/state bridge so 3D rendering frame rates never couple to backend API latency.
