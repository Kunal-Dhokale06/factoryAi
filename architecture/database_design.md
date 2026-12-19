# FactoryMind AI — Database Design (PostgreSQL + pgvector)

## 1. Storage Strategy

FactoryMind AI uses **PostgreSQL 16+** with the **`pgvector`** extension as the primary persistence backbone, managed via **SQLAlchemy 2.0 (async)** and **Alembic** migrations.

Key responsibilities:
1. **Asset & Configuration Registry**: Factory lines, machines, OpenUSD prim mappings, and sensor threshold profiles.
2. **Time-Series Telemetry Storage**: High-frequency sensor readings (partitionable by day/month or TimescaleDB-compatible).
3. **Agentic Workflow & Audit Ledger**: Full trace of `workflow_runs`, `anomaly_reports`, `failure_predictions`, `operational_decisions`, `approval_requests`, `action_executions`, and `agent_events`.
4. **RAG Vector Knowledge Base**: Chunked technical documents with `vector(1024)` / `vector(2048)` embeddings (dimension matched dynamically to configured NVIDIA Embedding NIM model).
5. **LangGraph Checkpoint Persistence**: Stateful workflow suspension/resumption (`langgraph-checkpoint-postgres`).

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    PRODUCTION_LINES ||--o{ MACHINES : contains
    MACHINES ||--o{ SENSOR_READINGS : emits
    MACHINES ||--o{ WORKFLOW_RUNS : triggers
    WORKFLOW_RUNS ||--o| ANOMALY_REPORTS : produces
    WORKFLOW_RUNS ||--o| FAILURE_PREDICTIONS : produces
    WORKFLOW_RUNS ||--o| OPERATIONAL_DECISIONS : produces
    OPERATIONAL_DECISIONS ||--o| APPROVAL_REQUESTS : requires
    OPERATIONAL_DECISIONS ||--o{ ACTION_EXECUTIONS : dispatches
    WORKFLOW_RUNS ||--o{ AGENT_EVENTS : logs
    WORKFLOW_RUNS ||--o{ MAINTENANCE_WORK_ORDERS : creates
    MACHINES ||--o{ MAINTENANCE_WORK_ORDERS : targets
    KNOWLEDGE_DOCUMENTS ||--o{ KNOWLEDGE_CHUNKS : splits_into
```

---

## 3. Relational Schema Specifications

### 3.1 Factory Assets & Telemetry

#### `production_lines`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `VARCHAR(64)` | PK | e.g., `LINE-A` |
| `name` | `VARCHAR(128)` | NOT NULL | Human-readable line name |
| `facility_zone` | `VARCHAR(64)` | NOT NULL | e.g., `Machining Bay 1` |
| `status` | `VARCHAR(32)` | NOT NULL | `ACTIVE \| PAUSED \| MAINTENANCE` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT NOW() | |

#### `machines`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `VARCHAR(64)` | PK | e.g., `CNC-MILL-01` |
| `line_id` | `VARCHAR(64)` | FK → `production_lines.id` | |
| `name` | `VARCHAR(128)` | NOT NULL | Display name |
| `machine_type` | `VARCHAR(64)` | NOT NULL | `CNC_MILL \| HYDRAULIC_PRESS \| ROBOT_ARM \| CONVEYOR` |
| `manufacturer` | `VARCHAR(128)` | NULL | OEM reference for RAG filtering |
| `model_number` | `VARCHAR(128)` | NULL | |
| `usd_prim_path` | `VARCHAR(255)` | NOT NULL, UNIQUE | e.g., `/Factory/Lines/LINE_A/CNC_MILL_01` |
| `current_state` | `VARCHAR(32)` | NOT NULL | `IDLE \| RUNNING \| WARNING \| FAULT \| MAINTENANCE \| OFFLINE` |
| `threshold_profile` | `JSONB` | NOT NULL | Nominal baselines, warning/critical bounds |
| `operating_hours` | `DOUBLE PRECISION` | NOT NULL, DEFAULT 0 | Cumulative runtime hours |
| `last_maintenance_at` | `TIMESTAMPTZ` | NULL | |
| `updated_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT NOW() | |

#### `sensor_readings`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `reading_id` | `UUID` | PK | |
| `machine_id` | `VARCHAR(64)` | FK → `machines.id`, NOT NULL | Indexed `(machine_id, timestamp DESC)` |
| `timestamp` | `TIMESTAMPTZ` | NOT NULL | Capture timestamp |
| `machine_state` | `VARCHAR(32)` | NOT NULL | Snapshot state |
| `temperature_c` | `DOUBLE PRECISION` | NOT NULL | °C |
| `vibration_mm_s` | `DOUBLE PRECISION` | NOT NULL | mm/s RMS |
| `spindle_rpm` | `DOUBLE PRECISION` | NOT NULL | RPM |
| `motor_current_a` | `DOUBLE PRECISION` | NOT NULL | Amperes |
| `hydraulic_pressure_bar` | `DOUBLE PRECISION` | NOT NULL | bar |
| `acoustic_db` | `DOUBLE PRECISION` | NOT NULL | dBA |
| `power_kw` | `DOUBLE PRECISION` | NOT NULL | kW |
| `cycle_count` | `BIGINT` | NOT NULL | Monotonic cycle counter |
| `quality_flag` | `VARCHAR(16)` | NOT NULL, DEFAULT `'VALID'` | `VALID \| SUSPECT \| INTERPOLATED` |
| `metadata` | `JSONB` | NOT NULL, DEFAULT `'{}'` | Extensible sensor tags |

---

### 3.2 Agentic Workflow, Reasoning & Governance Tables

#### `workflow_runs`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | Also used as LangGraph `thread_id` |
| `machine_id` | `VARCHAR(64)` | FK → `machines.id`, NOT NULL | |
| `trigger_source` | `VARCHAR(32)` | NOT NULL | `telemetry_stream \| manual_inspection \| scheduled_sweep` |
| `status` | `VARCHAR(32)` | NOT NULL | `RUNNING \| AWAITING_APPROVAL \| COMPLETED \| REJECTED \| FAILED` |
| `current_stage` | `VARCHAR(32)` | NOT NULL | Mirrors `FactoryWorkflowState.current_stage` |
| `started_at` | `TIMESTAMPTZ` | NOT NULL | |
| `completed_at` | `TIMESTAMPTZ` | NULL | |
| `nat_trace_id` | `VARCHAR(128)` | NULL | Correlation ID for NeMo Agent Toolkit traces |
| `error_detail` | `JSONB` | NULL | Populated on `FAILED` |

#### `anomaly_reports`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `workflow_run_id` | `UUID` | FK → `workflow_runs.id`, UNIQUE | |
| `machine_id` | `VARCHAR(64)` | FK → `machines.id` | |
| `window_start` | `TIMESTAMPTZ` | NOT NULL | |
| `window_end` | `TIMESTAMPTZ` | NOT NULL | |
| `severity` | `VARCHAR(16)` | NOT NULL | `LOW \| MEDIUM \| HIGH \| CRITICAL` |
| `anomalous_metrics` | `JSONB` | NOT NULL | Array of metric deviations & z-scores |
| `symptom_summary` | `TEXT` | NOT NULL | |
| `confidence` | `DOUBLE PRECISION` | NOT NULL | `0.0 .. 1.0` |
| `reasoning_mode` | `VARCHAR(32)` | NOT NULL | `hybrid_nim \| deterministic_fallback` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT NOW() | |

#### `failure_predictions`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `workflow_run_id` | `UUID` | FK → `workflow_runs.id`, UNIQUE | |
| `anomaly_report_id` | `UUID` | FK → `anomaly_reports.id` | |
| `machine_id` | `VARCHAR(64)` | FK → `machines.id` | |
| `predicted_fault_type` | `VARCHAR(128)` | NOT NULL | |
| `failure_probability` | `DOUBLE PRECISION` | NOT NULL | `0.0 .. 1.0` |
| `estimated_rul_hours` | `DOUBLE PRECISION` | NOT NULL | Remaining Useful Life |
| `urgency_horizon` | `VARCHAR(32)` | NOT NULL | `MONITOR \| NEXT_MAINTENANCE \| IMMEDIATE_SHIFT \| EMERGENCY` |
| `contributing_factors` | `JSONB` | NOT NULL | String list / evidence weights |
| `confidence` | `DOUBLE PRECISION` | NOT NULL | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT NOW() | |

#### `operational_decisions`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `workflow_run_id` | `UUID` | FK → `workflow_runs.id`, UNIQUE | |
| `prediction_id` | `UUID` | FK → `failure_predictions.id` | |
| `risk_tier` | `VARCHAR(16)` | NOT NULL | `LOW \| MEDIUM \| HIGH \| CRITICAL` |
| `requires_human_approval` | `BOOLEAN` | NOT NULL | |
| `recommended_plan` | `JSONB` | NOT NULL | Structured plan + action steps |
| `alternative_plans` | `JSONB` | NOT NULL | |
| `cited_sop_refs` | `JSONB` | NOT NULL | RAG chunk citations |
| `rationale` | `TEXT` | NOT NULL | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT NOW() | |

#### `approval_requests`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `workflow_run_id` | `UUID` | FK → `workflow_runs.id`, NOT NULL | |
| `decision_id` | `UUID` | FK → `operational_decisions.id`, UNIQUE | |
| `status` | `VARCHAR(16)` | NOT NULL | `PENDING \| APPROVED \| REJECTED \| EXPIRED` |
| `requested_at` | `TIMESTAMPTZ` | NOT NULL | |
| `expires_at` | `TIMESTAMPTZ` | NOT NULL | SLA deadline |
| `reviewed_by` | `VARCHAR(128)` | NULL | Operator identifier |
| `reviewed_at` | `TIMESTAMPTZ` | NULL | |
| `comment` | `TEXT` | NULL | |
| `override_parameters` | `JSONB` | NULL | Optional operator adjustments |

#### `action_executions`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `workflow_run_id` | `UUID` | FK → `workflow_runs.id` | |
| `decision_id` | `UUID` | FK → `operational_decisions.id` | |
| `step_order` | `INTEGER` | NOT NULL | |
| `action_type` | `VARCHAR(64)` | NOT NULL | |
| `target_id` | `VARCHAR(255)` | NOT NULL | |
| `idempotency_key` | `VARCHAR(128)` | NOT NULL, UNIQUE | Prevents duplicate execution on retry |
| `parameters` | `JSONB` | NOT NULL | |
| `status` | `VARCHAR(32)` | NOT NULL | `PENDING \| EXECUTED \| FAILED \| ROLLED_BACK` |
| `response_payload` | `JSONB` | NULL | |
| `executed_at` | `TIMESTAMPTZ` | NULL | |

#### `maintenance_work_orders`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `work_order_code` | `VARCHAR(32)` | NOT NULL, UNIQUE | e.g., `WO-2026-1042` |
| `machine_id` | `VARCHAR(64)` | FK → `machines.id` | |
| `workflow_run_id` | `UUID` | FK → `workflow_runs.id`, NULL | |
| `priority` | `VARCHAR(8)` | NOT NULL | `P1 \| P2 \| P3 \| P4` |
| `title` | `VARCHAR(255)` | NOT NULL | |
| `description` | `TEXT` | NOT NULL | |
| `status` | `VARCHAR(32)` | NOT NULL | `OPEN \| IN_PROGRESS \| COMPLETED \| CANCELLED` |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT NOW() | |

#### `agent_events`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `workflow_run_id` | `UUID` | FK → `workflow_runs.id`, NOT NULL | Indexed `(workflow_run_id, created_at)` |
| `from_agent` | `VARCHAR(64)` | NOT NULL | |
| `to_agent` | `VARCHAR(64)` | NULL | |
| `event_type` | `VARCHAR(64)` | NOT NULL | |
| `latency_ms` | `INTEGER` | NULL | |
| `token_usage` | `JSONB` | NULL | |
| `payload` | `JSONB` | NOT NULL | |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT NOW() | |

---

### 3.3 RAG Knowledge Base Tables (`pgvector`)

#### `knowledge_documents`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `doc_code` | `VARCHAR(64)` | NOT NULL, UNIQUE | e.g., `sop-cnc-spindle-04` |
| `title` | `VARCHAR(255)` | NOT NULL | |
| `category` | `VARCHAR(64)` | NOT NULL | `SOP \| OEM_MANUAL \| SAFETY_POLICY \| FAILURE_CATALOG` |
| `machine_type` | `VARCHAR(64)` | NULL | Optional filter tag |
| `source_uri` | `VARCHAR(512)` | NOT NULL | Local path or URI |
| `content_hash` | `VARCHAR(64)` | NOT NULL | SHA-256 for idempotent re-indexing |
| `embedding_model` | `VARCHAR(128)` | NOT NULL | Tracks which NVIDIA NIM model generated vectors |
| `created_at` | `TIMESTAMPTZ` | NOT NULL, DEFAULT NOW() | |

#### `knowledge_chunks`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| `id` | `UUID` | PK | |
| `document_id` | `UUID` | FK → `knowledge_documents.id` ON DELETE CASCADE | |
| `chunk_index` | `INTEGER` | NOT NULL | |
| `content` | `TEXT` | NOT NULL | |
| `metadata` | `JSONB` | NOT NULL, DEFAULT `'{}'` | Section heading, page number |
| `embedding` | `VECTOR(1024)` | NOT NULL | HNSW cosine index (`vector_cosine_ops`); dimension aligned to chosen NIM embedding model |

---

## 4. Indexing & Retention Plan

- **Time-series lookups**: Composite B-tree index `idx_sensor_readings_machine_ts` on `sensor_readings(machine_id, timestamp DESC)`.
- **Workflow dashboard queries**: Index on `workflow_runs(status, started_at DESC)` and `approval_requests(status, expires_at)`.
- **Vector retrieval**: HNSW index `idx_knowledge_chunks_embedding_hnsw` using `vector_cosine_ops` with metadata pre-filtering on `category` / `machine_type`.
- **Retention**: Raw `sensor_readings` older than 30 days can be rolled up into hourly aggregates in later phases while `workflow_runs`, `approval_requests`, and `action_executions` remain retained for full auditability.
