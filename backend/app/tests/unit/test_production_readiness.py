"""Unit & app tests verifying Render/Vercel/Supabase production readiness fixes."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.testclient import TestClient

from app.core.config import get_settings, normalize_async_database_url
from app.db.session import Base
from app.main import create_app


def test_normalize_async_database_url() -> None:
    assert (
        normalize_async_database_url("postgres://user:pass@host:6543/postgres")
        == "postgresql+asyncpg://user:pass@host:6543/postgres"
    )
    assert (
        normalize_async_database_url("postgresql://user:pass@host:5432/postgres")
        == "postgresql+asyncpg://user:pass@host:5432/postgres"
    )
    assert (
        normalize_async_database_url("postgresql+asyncpg://user:pass@host:6543/postgres")
        == "postgresql+asyncpg://user:pass@host:6543/postgres"
    )


def test_production_docs_disabled_and_operator_token_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "prod_guard.db"
    db_url = f"sqlite+aiosqlite:///{db_file}"

    async def _create_schema() -> None:
        engine = create_async_engine(db_url)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(_create_schema())

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("OPERATOR_API_TOKEN", "prod-secret-token-123")
    monkeypatch.setenv("AGENTS_AUTO_START", "true")
    monkeypatch.setenv("SIMULATOR_AUTO_START", "false")
    get_settings.cache_clear()

    try:
        app = create_app(database_url=db_url, auto_start_override=None)
        with TestClient(app) as client:
            # Docs disabled in production
            assert client.get("/docs").status_code == 404
            assert client.get("/openapi.json").status_code == 404

            # GET health remains readable
            health_res = client.get("/api/health")
            assert health_res.status_code == 200
            assert health_res.json()["app_env"] == "production"

            # AGENTS_AUTO_START=true started all 4 agents on boot
            for path in ("monitoring", "predictive", "decision", "orchestration"):
                st = client.get(f"/api/agents/{path}/status").json()
                assert st["is_running"] is True

            # Mutating route rejected without token, allowed with valid token
            no_auth = client.post("/api/simulation/start")
            assert no_auth.status_code == 401
            assert no_auth.json()["code"] == "OPERATOR_AUTH_REQUIRED"

            bad_auth = client.post(
                "/api/simulation/start", headers={"X-Operator-Token": "wrong"}
            )
            assert bad_auth.status_code == 401

            ok_auth = client.post(
                "/api/simulation/start",
                headers={"X-Operator-Token": "prod-secret-token-123"},
            )
            assert ok_auth.status_code == 200

            stop_auth = client.post(
                "/api/simulation/stop",
                headers={"Authorization": "Bearer prod-secret-token-123"},
            )
            assert stop_auth.status_code == 200
    finally:
        get_settings.cache_clear()
