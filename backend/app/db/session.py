"""Async SQLAlchemy 2.0 engine, session factory, and health check helpers."""

from __future__ import annotations

import logging
from typing import AsyncGenerator, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class DatabaseManager:
    """Manages lifecycle of the async SQLAlchemy engine and session factory."""

    def __init__(self) -> None:
        self._engine: Optional[AsyncEngine] = None
        self._session_factory: Optional[async_sessionmaker[AsyncSession]] = None

    @property
    def engine(self) -> AsyncEngine:
        if self._engine is None:
            raise RuntimeError("Database engine is not initialized. Call init() first.")
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        if self._session_factory is None:
            raise RuntimeError("Database session factory is not initialized. Call init() first.")
        return self._session_factory

    def init(self, database_url: Optional[str] = None) -> None:
        """Initialize async engine from provided URL or environment Settings."""
        if self._engine is not None:
            return

        url = database_url or get_settings().database_url
        if not url:
            raise RuntimeError(
                "DATABASE_URL is not configured. Set DATABASE_URL in environment or .env."
            )

        engine_kwargs: dict = {"pool_pre_ping": True}
        if not url.startswith("sqlite"):
            engine_kwargs.update({"pool_size": 10, "max_overflow": 20})

        self._engine = create_async_engine(url, **engine_kwargs)
        self._session_factory = async_sessionmaker(
            bind=self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
        logger.info("Initialized async database engine.")

    async def dispose(self) -> None:
        """Dispose engine connections cleanly on shutdown."""
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
            self._session_factory = None
            logger.info("Disposed async database engine.")

    async def check_connectivity(self) -> tuple[bool, str]:
        """Probe database connectivity honestly; never fabricate success."""
        if self._engine is None:
            return False, "unconfigured"
        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True, "connected"
        except Exception as exc:
            logger.warning("Database connectivity check failed: %s", exc)
            return False, f"unreachable: {exc}"


db_manager = DatabaseManager()


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an AsyncSession."""
    async with db_manager.session_factory() as session:
        yield session
