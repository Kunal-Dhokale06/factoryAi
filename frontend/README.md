# FactoryMind AI — Frontend Console

> **Status**: Phase 1 Scaffolding Only. UI components, Recharts telemetry panels, and WebSocket hooks will be implemented starting in Phase 2 & Phase 4.

## Planned Modules
- `src/components/`: Reusable cards, KPI tiles, Recharts telemetry graphs, HIL approval modal.
- `src/pages/`: Factory Overview, Machine Detail, Multi-Agent Workflows, Approvals Queue, Knowledge Base, Digital Twin Monitor.
- `src/hooks/`: Typed WebSocket (`telemetry`, `workflows`, `twin`) and API hooks.
- `src/services/`: Typed REST client communicating with `/api/v1/*`.
- `src/types/`: TypeScript interfaces matching backend Pydantic schemas.
