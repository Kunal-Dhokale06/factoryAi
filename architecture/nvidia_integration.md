# FactoryMind AI — NVIDIA Technology Integration Plan

## 1. Honest Integration & Verification Policy

FactoryMind AI integrates four core NVIDIA AI technologies. In accordance with strict engineering integrity:
- **Zero hardcoded keys**: All endpoints and keys are loaded from environment variables (`NVIDIA_API_KEY`, `NVIDIA_NIM_BASE_URL`, `NVIDIA_EMBED_BASE_URL`, etc.).
- **Zero fake integrations**: No mock endpoint may masquerade as a live NVIDIA connection. Health checks and diagnostics must report actual connectivity (`unconfigured`, `reachable`, or `error`), and unit tests must explicitly label mocked NIM fixtures as `unit/mocked`.
- **Live verification gates**: Real connectivity to NVIDIA NIM and `nvidia-nat` evaluation runs are executed and verified in their respective implementation phases only when valid credentials/runtimes are present.

---

## 2. NVIDIA NIM — Nemotron Reasoning LLM

### 2.1 Deployment Modes
FactoryMind AI interacts with NVIDIA Nemotron through the **OpenAI-compatible NVIDIA NIM API**, supporting two interchangeable deployment targets via `NVIDIA_NIM_BASE_URL`:
1. **NVIDIA Hosted API Catalog**: `https://integrate.api.nvidia.com/v1` (authenticated with `Authorization: Bearer $NVIDIA_API_KEY`).
2. **Self-Hosted NIM Microservice (Docker / Kubernetes GPU)**: `http://<nim-host>:8000/v1`.

### 2.2 Planned Model Selection & Usage Matrix

| Agent | Model Env Var | Example Target Model | Usage Pattern |
|---|---|---|---|
| Monitoring Agent | `NVIDIA_NEMOTRON_FAST_MODEL` | Nemotron Nano / Instruct variant | Structured multi-sensor anomaly correlation summary (invoked only on anomalies) |
| Predictive Agent | `NVIDIA_NEMOTRON_REASONING_MODEL` | Nemotron Super / Ultra reasoning variant | Failure mode synthesis, RUL confidence commentary, structured JSON output |
| Decision Agent | `NVIDIA_NEMOTRON_REASONING_MODEL` | Nemotron Super / Ultra reasoning variant | RAG-grounded corrective plan selection, trade-off analysis, SOP citation |
| Execution Agent | `NVIDIA_NEMOTRON_FAST_MODEL` | Nemotron Nano / Instruct variant | Step verification & partial-failure recovery planning |

### 2.3 Adapter Design (`backend/app/services/nvidia/nim_client.py`)
- Uses the standard `openai.AsyncOpenAI` client configured with `base_url=settings.NVIDIA_NIM_BASE_URL` and `api_key=settings.NVIDIA_API_KEY`.
- Enforces **structured JSON / Pydantic output parsing**, deterministic timeouts (`timeout=30s`), bounded retries on transient `429/5xx`, and token usage extraction into `AgentMessageEnvelope`.
- Provides a `verify_connectivity()` probe that issues a minimal read/completion check only when explicitly requested by health diagnostics or integration tests.

---

## 3. NVIDIA NIM — Embedding Models for RAG

### 3.1 Retrieval Embedding Specification
- **Endpoint**: `${NVIDIA_EMBED_BASE_URL}/embeddings` (defaulting to `https://integrate.api.nvidia.com/v1` or self-hosted embedding NIM).
- **Target Model**: Configured via `NVIDIA_EMBEDDING_MODEL` (e.g., `nvidia/nemotron-3-embed-1b` or `nvidia/llama-3.2-nv-embedqa-1b-v2`, with vector dimension matched in `NVIDIA_EMBEDDING_DIM`).
- **NIM Asymmetric Retrieval Parameter (`input_type`)**:
  - Ingestion pipeline sends `extra_body={"input_type": "passage"}` when indexing chunks from `knowledge_base/documents/`.
  - Query pipeline sends `extra_body={"input_type": "query"}` when the Decision or Predictive Agent searches for SOPs/manuals.

### 3.2 RAG Pipeline Architecture (`backend/app/services/rag/`)
1. **Document Loader & Chunker**: Parses Markdown/PDF/TXT industrial manuals into overlapping semantic chunks (e.g., 512 tokens, 64-token overlap) preserving section headings and `doc_code`.
2. **Batch Embedder**: Calls NVIDIA Embedding NIM with `input_type="passage"`, storing vectors in `knowledge_chunks.embedding` alongside `embedding_model` metadata.
3. **Hybrid Retriever**: Combines PostgreSQL `pgvector` cosine similarity search (`<=>`) with optional metadata filters (`machine_type`, `category`) and keyword boost, returning cited `SOPReference` objects to Agent 3.

---

## 4. NVIDIA NeMo Agent Toolkit (`nvidia-nat`)

### 4.1 Role in FactoryMind AI
The **NVIDIA NeMo Agent Toolkit** (`nvidia-nat`, `nvidia-nat-langchain`) wraps the FactoryMind LangGraph workflow without rewriting LangGraph node logic, providing Day-2 observability, profiling, and automated evaluation.

### 4.2 Integration Architecture (`eval/nat_config.yml`)
- **LangGraph Wrapper (`_type: langgraph_wrapper`)**: Points directly to FactoryMind's compiled LangGraph factory workflow (`backend/app/agents/graph.py:build_factory_graph`).
- **Observability & Tracing**: Instruments every LangGraph node transition, Nemotron NIM call, RAG retrieval latency, and token count, exporting OpenTelemetry/Phoenix/Weave-compatible traces alongside `nat_trace_id` stored in PostgreSQL `workflow_runs`.
- **Automated Agent Evaluation (`nat eval`)**:
  - **Trajectory Evaluator (`trajectory`)**: Validates that each scenario triggers the expected agent sequence (e.g., nominal telemetry stops at `MonitoringAgent`; critical bearing anomaly routes `Monitoring -> Predictive -> Decision -> HumanApprovalGate`).
  - **RAG Grounding Evaluator (`ragas`)**: Measures faithfulness and context relevance of Decision-Making Agent plans against `knowledge_base/documents/` SOPs.
  - **Benchmark Dataset (`eval/datasets/`)**: Curated JSON/CSV test cases covering normal operations, incipient bearing wear, sudden hydraulic pressure drop, and sensor dropout edge cases.

---

## 5. Dependency Summary (To Be Installed in Phase 2/3)

- `openai>=1.50.0` (OpenAI-compatible async client for NVIDIA NIM LLM & Embeddings)
- `langgraph>=0.2.0` & `langgraph-checkpoint-postgres`
- `langchain-core` / `langchain-openai` (optional helper bindings if needed by `nvidia-nat-langchain`)
- `nvidia-nat` / `nvidia-nat-langchain` / `nvidia-nat[eval]` (NeMo Agent Toolkit runtime & evaluation suite)
- `pgvector` + `psycopg[binary]` / `asyncpg`
