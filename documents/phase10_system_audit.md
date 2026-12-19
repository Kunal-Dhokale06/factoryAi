# FactoryMind AI — Phase 10 System Audit Report

## 1. Scope & Inspection Summary

A complete full-stack audit was executed across:
- **Backend (`backend/app/`)**: FastAPI entrypoints, API routes (`11` route modules), Pydantic v2 schemas, SQLAlchemy 2.0 ORM models, Alembic migrations (`0001`–`0006`), Simulator engine, 4 specialized agents, NVIDIA NIM integration, and OpenUSD Digital Twin service.
- **Database (Supabase PostgreSQL)**: Live schema inspection via `verify_phase10_supabase.py` (`25` tables, `32` foreign keys, `117` indexes, `alembic_version = 0006_phase7_rag_pgvector`).
- **Frontend (`frontend/src/`)**: `9` dashboard pages, centralized REST API client (`api.ts`), WebSocket manager (`useFactoryWebSocket.ts`), centralized state hook (`useFactoryData.ts`), and React Three Fiber 3D Digital Twin viewer (`DigitalTwin3DScene.tsx`).
- **OpenUSD Assets (`omniverse/`)**: Asset library (`machine_assemblies.usda`), factory stage (`factory_main.usda`), creation/sync scripts, and documentation.
- **Security & Configuration**: `.gitignore`, `.env.example`, `backend/.env.example`, CORS configuration, SQL parameterization, error formatting, and execution safety controls.

---

## 2. Findings Breakdown

### Working Features Verified
- **5-Machine Smart Factory Simulator**: `M-101`..`M-105` telemetry, health score calculation, manual fault injection, reset baseline, and `WS /ws/factory` streaming.
- **4-Agent Collaborative Pipeline**: Event-driven Monitoring → Predictive → Decision → Orchestration flow with PostgreSQL persistence, message tracking, and duplicate prevention.
- **Human Approval Gate & Safe Execution**: Critical operations enter `awaiting_approval`; rejected/expired workflows never execute; approved workflows run `SimulatedExecutionAdapter` in `simulation` mode with idempotency keys and retry recovery.
- **NVIDIA NIM Integration**: Live `/models`, structured Nemotron inference (`nvidia/nemotron-3.5-lightning-30b-a3b`), and embeddings (`nvidia/nemotron-3.5-embed-1b`, dim `2048`) verified with real credentials from `backend/.env`.
- **Hybrid OpenUSD + Browser 3D Twin**: Valid `factory_main.usda` (`42` prims, `5` machines) verified via `pxr.Usd.Stage.Open`, synchronized with WebGL viewer.

### Issues Discovered & Fixed During Phases 9–10
1. **Stale Vite cache + Three.js version incompatibility (Digital Twin blank screen)**:
   - *Cause*: Vite ran before `three`/`@react-three/fiber`/`@react-three/drei` were installed, and `three@0.187.0` had breaking incompatibilities with `@react-three/drei@9.122.0` (`three-mesh-bvh@0.7.8`).
   - *Fix*: Pinned `three@0.169.0` & `@types/three@0.169.0`, added `CanvasErrorBoundary` + `hasWebGLSupport()` + `Fallback2DFloor` + native `<gridHelper>` in [DigitalTwin3DScene.tsx](file:///C:/Users/kunal/Desktop/FactoryAI/frontend/src/components/DigitalTwin3DScene.tsx), configured `optimizeDeps.include` in [vite.config.ts](file:///C:/Users/kunal/Desktop/FactoryAI/frontend/vite.config.ts), and restarted Vite with `--force`.
2. **Frontend API Error Parsing Mismatch ([api.ts](file:///C:/Users/kunal/Desktop/FactoryAI/frontend/src/services/api.ts#L86-L100))**:
   - *Cause*: FastAPI [exceptions.py](file:///C:/Users/kunal/Desktop/FactoryAI/backend/app/core/exceptions.py#L18-L25) returns top-level `{ code, message, details }`, while `api.ts` only checked `payload.error.message` and `payload.detail`.
   - *Fix*: Updated `requestJson` to read top-level `payload.message` and `payload.code`.
3. **Stale WebSocket/HTTP Overwrite & StrictMode Duplicate Burst ([useFactoryData.ts](file:///C:/Users/kunal/Desktop/FactoryAI/frontend/src/hooks/useFactoryData.ts))**:
   - *Cause*: Out-of-order HTTP responses or WS frames could overwrite newer machine `updated_at` timestamps; React 18 StrictMode double-mount triggered duplicate initial `refreshAll` bursts.
   - *Fix*: Added `isNewerOrEqualTimestamp()` guards across `machines`, `twinMachines`, and `liveSeriesByMachine`, plus a single-flight `refreshInFlightRef` guard.
4. **CORS Wildcard + Credentials Fallback ([main.py](file:///C:/Users/kunal/Desktop/FactoryAI/backend/app/main.py#L159-L165))**:
   - *Cause*: Fallback `["*"]` when `CORS_ORIGINS` was empty combined insecurely with `allow_credentials=True`.
   - *Fix*: Changed fallback to explicit `["http://localhost:5173"]`.

### Non-Blocking Observations / Deferred Items
- **Legacy Scaffolding Directory (`digital_twin/`)**: Phase 1 empty scaffolding (`digital_twin/isaac_sim`, `digital_twin/omniverse_bridge`, `digital_twin/usd/.gitkeep`) remains alongside Phase 9 `omniverse/` and `backend/app/digital_twin/` (left untouched to avoid deleting scaffolding).
- **Rate Limiting**: Dedicated rate-limiting middleware is not enabled on local dev FastAPI routes; if exposed publicly, an API gateway or `slowapi` limiter should be added.
- **Automated Chrome Browser Screenshots**: Blocked on host because Chrome remote debugging (`chrome://inspect/#remote-debugging`) is not enabled (`DevToolsActivePort` missing).
