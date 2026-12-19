# FactoryMind AI — Backend

> **Status**: Phase 1 Scaffolding Only. Core API, DB models, simulator, and agent implementations begin in Phase 2 & Phase 3.

## Planned Architecture Mapping
- `app/core/`: Environment settings (`pydantic-settings`), structured logging, error definitions.
- `app/api/routes/`: Versioned FastAPI REST routers (`/api/v1/*`).
- `app/api/ws/`: WebSocket channels (`/ws/telemetry`, `/ws/workflows`, `/ws/twin`).
- `app/agents/`: Four independent agents (`monitoring`, `predictive`, `decision`, `execution`) + shared LangGraph state (`state.py`).
- `app/models/`: SQLAlchemy 2.0 ORM models matching `architecture/database_design.md`.
- `app/schemas/`: Pydantic v2 request/response/event contracts.
- `app/services/nvidia/`: OpenAI-compatible NVIDIA NIM adapters (Nemotron LLM & Embeddings) + NeMo Agent Toolkit bridge.
- `app/services/rag/`: Document chunking and `pgvector` hybrid retrieval.
- `app/services/simulator/`: Factory sensor telemetry simulator and fault injection engine.
- `app/tests/`: Independent unit tests (`unit/`) and live integration tests (`integration/`).
