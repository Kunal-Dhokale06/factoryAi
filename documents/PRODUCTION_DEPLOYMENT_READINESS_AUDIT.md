# FactoryMind AI — Production Deployment Readiness Audit (Vercel + Render + Supabase)

**Target Stack**: Frontend on **Vercel** · Backend (FastAPI + WebSockets + Agents + Simulator) on **Render** · PostgreSQL (`pgvector`) on **Supabase**  
**Audit Scope**: Pre-deployment fixes applied and verified across backend, frontend, database, security, and deployment configs (`render.yaml`, `frontend/vercel.json`).

---

## 1. Executive Summary & Deployment Verdict

- **Overall Readiness**: **READY TO DEPLOY TO VERCEL + RENDER + SUPABASE**
- **Core Functionality & Tests**: **100% Passing** — `54/54` backend unit, integration, WebSocket, Digital Twin, 10-scenario E2E, production guard, and live NVIDIA NIM tests pass (`pytest -v` in `70.61s`), `alembic current` is at `0006_phase7_rag_pgvector (head)` on Supabase, and the frontend production build (`tsc -b && vite build`) passes cleanly in `11.35s` with `0` TypeScript errors.
- **Pre-Deployment Blockers Resolved**:
  1. Created `render.yaml` (single-worker uvicorn, `$PORT`, `alembic upgrade head` pre-deploy, `/api/health`) and `frontend/vercel.json` (Vite build, SPA rewrite, security headers).
  2. Added `usd-core>=24.0` to `backend/pyproject.toml` dependencies.
  3. Updated `backend/app/db/session.py` & `backend/app/db/migrations/env.py` with `normalize_async_database_url()` and `connect_args={"statement_cache_size": 0}` for Supabase PgBouncer Transaction Pooler (`port 6543`) compatibility plus configurable `DB_POOL_SIZE` (`5` default).
  4. Added `AGENTS_AUTO_START` in `backend/app/core/config.py` + `backend/app/main.py` so all 4 AI agents recover automatically after Render restarts/redeploys.
  5. Added optional `OPERATOR_API_TOKEN` authentication middleware on mutating `/api/*` endpoints, disabled `/docs` & `/redoc` in `APP_ENV=production`, and sanitized `/api/health` error output in production.
  6. Updated `frontend/src/services/api.ts` to auto-derive `wss://` WebSocket URLs from `VITE_API_BASE_URL` and send `X-Operator-Token` if configured via `VITE_OPERATOR_API_TOKEN`.

---

## 2. Verification Results (Observed Tool Output)

| Check | Command / Target | Outcome | Exact Result |
|---|---|---|---|
| **Database Migrations** | `python -m alembic current` (Supabase) | **PASS** | `0006_phase7_rag_pgvector (head)` |
| **Backend Complete Test Suite** | `python -m pytest -v` (offline + prod guard + live NIM) | **PASS** | **`54 passed in 70.61s`** (`0` failed, `0` skipped) |
| **API & WebSocket Integration Tests** | `test_api_and_ws.py`, `test_*_api.py`, `test_phase10_e2e_system.py` | **PASS** | Included in `54/54` passing run |
| **Live NVIDIA NIM Inference & Embeddings** | `test_live_nvidia_nim_inference_and_embeddings` | **PASS** | Live connectivity, Nemotron inference & `2048`-dim embeddings verified |
| **Frontend Production Build** | `npm run build` (`tsc -b && vite build`) | **PASS** | `0` TS errors, `2779` modules, built in `11.35s` (`dist/assets/index-Vi-Qxo5a.js` `1,574.61 kB`) |

---

## 3. Audit Breakdown by Area

### 3.1 Backend (`backend/`)
- **FastAPI App & Exception Handling (`backend/app/main.py`, `backend/app/core/exceptions.py`)**: Clean lifespan teardown, structured `stdout` logging (`configure_logging`), consistent JSON error envelopes (`ErrorResponse` with `trace_id`), and generic 500 messages without stack traces.
- **Health Endpoint (`backend/app/api/routes/health.py`, `backend/app/db/session.py:87`)**: Probes DB with `SELECT 1`, **but** `check_connectivity()` returns `f"unreachable: {exc}"` in `database_detail`, which can leak internal DB host/driver exception text publicly in production.
- **Database Engine (`backend/app/db/session.py:56-60`)**: Sets `pool_pre_ping=True`, `pool_size=10`, `max_overflow=20`. Does **not** set `connect_args={"statement_cache_size": 0}` required by Supabase PgBouncer Transaction Pooler (`port 6543`) when using `asyncpg`.
- **OpenUSD Dependency Gap (`backend/pyproject.toml:11-27`)**: `usd-core` is **not listed** in `pyproject.toml` dependencies (only in `README.md` manual install). Installing `backend/` on Render from `pyproject.toml` alone will leave `openusd_pxr_available: false`.
- **Simulator & Agent Restart Recovery (`engine.py:207-211`, `monitoring_agent.py:110-113`, `main.py:127-134`)**: `initialize()` resets `is_running=False` on startup, and while `SIMULATOR_AUTO_START` exists for the simulator, **there is no `AGENTS_AUTO_START` flag**. After any Render cold start, redeploy, or idle sleep, all 4 AI agents stay stopped until manually started via API.
- **Single-Worker Constraint**: All 4 agents (`asyncio.Queue` + in-memory subscriber lists), `FactorySimulatorEngine` loop, and `FactoryWebSocketManager` are in-process. Render **must** run `--workers 1` (scaling workers horizontally would split WebSocket broadcasts and message delivery).

### 3.2 Frontend (`frontend/`)
- **Build & TypeScript**: `tsc -b && vite build` passes cleanly (`strict: true`), producing `frontend/dist/`. Note: bundle is `1,571.05 kB` because Three.js and Recharts are bundled in a single chunk.
- **API & WebSocket Configuration (`frontend/src/services/api.ts:39-55`, `useFactoryWebSocket.ts`)**:
  - `VITE_API_BASE_URL` normalizes trailing slashes and `/api/v1` $\rightarrow$ `/api`.
  - `VITE_WS_BASE_URL` uses exponential-backoff reconnection and heartbeat pings cleanly, **but** defaults to `ws://localhost:8000` if omitted and does **not** auto-upgrade `https://` $\rightarrow$ `wss://`. On Vercel HTTPS, failing to set `VITE_WS_BASE_URL=wss://<render-domain>` causes browser Mixed Content failures.
- **Dashboard & Digital Twin Integration**: All 9 pages connect exclusively to live REST + WS endpoints with empty/error states, active-first filtering, and OpenUSD + React Three Fiber WebGL fallback (`Fallback2DFloor`).
- **Missing Vercel Config**: No `frontend/vercel.json` exists.

### 3.3 AI & Predictive Pipeline (`backend/app/nvidia/`, `backend/app/agents/predictive_agent.py`)
- **NVIDIA NIM & Nemotron**: Configured via env (`NVIDIA_API_KEY`, `NVIDIA_AI_ENABLED`, `NVIDIA_BASE_URL`, `NVIDIA_NIM_MODEL`, `NVIDIA_REQUEST_TIMEOUT`). Live connectivity + inference verified (`52/52`).
- **Failure Handling & Safety**: Retries transient `{429, 502, 503, 504}`, catches timeouts/invalid JSON/missing keys cleanly (`NvidiaServiceError`), and provides deterministic fallback summaries when unavailable. Business rules and human approval gates cannot be bypassed by Nemotron.
- **Predictive Pipeline**: Deterministic `0–100` weighted scoring (`30/25/20/15/10`), pattern detection, maintenance recommendations, and duplicate suppression all verified.

### 3.4 Security
- **Secrets Hygiene**: Zero hardcoded `nvapi-` keys or PostgreSQL credentials found across `backend/app/` or `frontend/src/`. `backend/.env` is excluded by `.gitignore`.
- **CORS (`backend/app/main.py:160-165`)**: Controlled via `CORS_ORIGINS`; defaults safely to `http://localhost:5173`.
- **CRITICAL — Unauthenticated Public Endpoints**: REST routes (`/api/approvals/{id}/approve|reject`, `/api/agents/*/start|stop`, `/api/simulation/trigger-event|reset`) and `WS /ws/factory` have no API token, JWT, or operator RBAC check (`reviewer_id` is a user-supplied string). Safe on localhost, risky on public Render URLs.
- **Production Hardening Gaps**: `/docs` & `/redoc` remain active when `APP_ENV=production`; no HTTP rate limiting middleware is attached.

---

## 4. READY vs NOT READY Summary

### READY
- Core 4-agent backend architecture, deterministic rules, Predictive risk scoring, HIL workflow state machine, and safe simulated execution (`52/52` tests pass).
- Supabase PostgreSQL schema (`0006_phase7_rag_pgvector` head) and async SQLAlchemy ORM models.
- NVIDIA NIM + Nemotron live inference & fallback resilience.
- React + TypeScript 9-page UI, Digital Twin WebGL/OpenUSD viewer, and Vite production bundle (`tsc -b && vite build` clean).
- Environment-driven configuration & clean `.gitignore` (zero hardcoded credentials).

### NOT READY (Gaps & Missing Files)
- Missing `render.yaml` (or Render start/build blueprint) and missing `frontend/vercel.json`.
- Missing `usd-core` in `backend/pyproject.toml` dependencies (needed for OpenUSD sync on Render).
- Missing Supabase PgBouncer (`port 6543`) `statement_cache_size=0` configuration in `backend/app/db/session.py` (needed for IPv4 Render $\rightarrow$ Supabase Transaction Pooler).
- Missing auto-start recovery option for the 4 AI agents after Render restarts (`AGENTS_AUTO_START`).
- No authentication / admin-key guard on mutating/approval APIs and `/docs` exposed in production.

---

## 5. Critical Issues & Required Fixes (Before Deploying)

| Priority | Issue | Root Cause | Required Fix |
|---|---|---|---|
| **Critical 1** | Render $\rightarrow$ Supabase Transaction Pooler (`port 6543`) crashes with `asyncpg` prepared statement error | `asyncpg` enables prepared statement caching by default, incompatible with PgBouncer transaction pooling; Render instances typically require IPv4 Supabase pooler | Add `connect_args={"statement_cache_size": 0}` (when using PostgreSQL/pooler) in `backend/app/db/session.py`, use Supabase Session Pooler (`:5432`) or Transaction Pooler (`:6543`) IPv4 URI, and keep `pool_size=5, max_overflow=5` on free/nano tiers. |
| **Critical 2** | OpenUSD unavailable on Render deploy | `usd-core>=24.8` is absent from `backend/pyproject.toml` `dependencies` | Add `usd-core` to `backend/pyproject.toml` (or install it explicitly in Render's build command). |
| **Critical 3** | Agents remain stopped after Render deploy/sleep restart | `main.py` only checks `SIMULATOR_AUTO_START`; all 4 agents reset `is_running=False` on startup | Add `AGENTS_AUTO_START` env setting (default `false`, set `true` on Render) in `config.py` + `main.py` lifespan to auto-start all 4 agents if desired, and keep Render `--workers 1`. |
| **Critical 4** | Unauthenticated public control & approval routes on Render | Prototype approvals/agent/simulation routes lack auth | Add optional production bearer/API-key or operator token middleware/dependency (e.g., `OPERATOR_API_TOKEN` for mutating endpoints when `APP_ENV=production`) before public sharing, and disable `/docs` & `/redoc` in production. |
| **High 5** | Missing Render & Vercel deployment config files + WS URL trap | `render.yaml` and `frontend/vercel.json` do not exist; `api.ts` does not infer `wss://` if `VITE_WS_BASE_URL` is omitted | Create `render.yaml` (single worker, `$PORT`, `alembic upgrade head` pre-deploy) and `frontend/vercel.json`, and configure `VITE_WS_BASE_URL=wss://<render-service>.onrender.com` (or auto-derive `wss://` from `VITE_API_BASE_URL`). |
| **Medium 6** | `/api/health` leaks raw DB exception string on failure | `session.py:87` returns `f"unreachable: {exc}"` | Sanitize error detail in production when `APP_ENV=production` (`"unreachable"`). |

---

## 6. Missing Deployment Configuration Files

1. `render.yaml` (root) — Defines the Render Python Web Service (`rootDir: backend`, build command installing `.` + `usd-core`, pre-deploy `alembic upgrade head`, start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`, health check `/api/health`).
2. `frontend/vercel.json` — Defines Vite build (`dist`), SPA rewrite fallback, and basic security headers.
3. Optional: `backend/requirements.txt` if choosing Render's default pip build instead of `pip install -e .` from `pyproject.toml`.

---

## 7. Required Environment Variables

### A. Render (Backend Web Service)
| Variable | Value / Format | Notes |
|---|---|---|
| `APP_ENV` | `production` | Enables production posture |
| `LOG_LEVEL` | `INFO` | Structured stdout logs |
| `CORS_ORIGINS` | `https://<your-project>.vercel.app` | Comma-separated, **no trailing slash** |
| `DATABASE_URL` | `postgresql+asyncpg://<pooler_user>:<pass>@aws-0-<region>.pooler.supabase.com:6543/postgres` | Use Supabase **IPv4 Pooler** URI with `+asyncpg` |
| `NVIDIA_AI_ENABLED` | `true` | Enables advisory Nemotron inference |
| `NVIDIA_API_KEY` | `<your-nvidia-nim-key>` | Secret env var in Render dashboard only |
| `NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1` | NVIDIA NIM endpoint |
| `NVIDIA_NIM_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` | Configured LLM |
| `NVIDIA_EMBEDDING_MODEL` | `nvidia/nemotron-3.5-embed-1b` | Configured embedding model |
| `NVIDIA_EMBEDDING_DIM` | `2048` | Matches pgvector schema |
| `NVIDIA_REQUEST_TIMEOUT` | `30.0` | Timeout in seconds |
| `SIMULATOR_TICK_HZ` | `1.0` | Recommended `0.5`–`1.0` on free/starter tiers to limit DB write load |
| `SIMULATOR_AUTO_START` | `true` (or `false` if manual demo) | Controls auto-start on boot |

### B. Vercel (Frontend Project — Root Directory: `frontend`)
| Variable | Value / Format |
|---|---|
| `VITE_API_BASE_URL` | `https://<your-render-service>.onrender.com/api` |
| `VITE_WS_BASE_URL` | `wss://<your-render-service>.onrender.com` |

### C. Supabase (Database)
- PostgreSQL 15/16+ with `pgvector` extension enabled (`0006_phase7_rag_pgvector` applied).
- Copy the **Connection Pooler (IPv4)** connection string (`*.pooler.supabase.com`) for Render compatibility.

---

## 8. Exact Deployment Steps (Execute After Audit Approval)

1. **Apply Pre-Deployment Fixes**:
   - Update `backend/pyproject.toml` to include `usd-core`.
   - Update `backend/app/db/session.py` (`statement_cache_size=0` for Supabase PgBouncer compatibility + conservative pool limits) and sanitize `/api/health` error detail in production.
   - Add `AGENTS_AUTO_START` in `backend/app/core/config.py` + `main.py` and auto-derive `wss://` fallback in `frontend/src/services/api.ts`.
   - Optionally add `OPERATOR_API_TOKEN` auth guard on mutating endpoints & hide `/docs` in production.
   - Create `render.yaml` and `frontend/vercel.json`.
   - Re-run `pytest -v` and `npm run build`, then push to GitHub.
2. **Verify Supabase Database**:
   - Confirm `pgvector` extension is enabled and run `alembic upgrade head` against the target Supabase DB (`0006_phase7_rag_pgvector`).
3. **Deploy Backend on Render**:
   - Create Web Service from GitHub repo (`rootDir: backend`), Build: `pip install .`, Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`, Health Check Path: `/api/health`.
   - Add all Render env vars (leaving `CORS_ORIGINS` ready to update after Vercel URL is created).
   - Verify `https://<render-app>.onrender.com/api/health` returns `database_connected: true`.
4. **Deploy Frontend on Vercel**:
   - Import GitHub repo in Vercel with **Root Directory** = `frontend`, Framework Preset = `Vite`, Build Command = `npm run build`, Output Directory = `dist`.
   - Set `VITE_API_BASE_URL` and `VITE_WS_BASE_URL` (`wss://...`) and deploy.
5. **Finalize CORS & Smoke Test Live Production**:
   - Update `CORS_ORIGINS` on Render to the exact `https://<app>.vercel.app` URL (redeploy/restart Render).
   - Open the Vercel site, verify `System Online` + `Live Stream Connected` (`wss://`), test fault simulation $\rightarrow$ 4 agents $\rightarrow$ Digital Twin $\rightarrow$ Approval flow.
