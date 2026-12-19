"""Environment-driven application configuration for FactoryMind AI."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"


def normalize_async_database_url(url: str) -> str:
    """Ensure standard postgres:// / postgresql:// URIs use the asyncpg SQLAlchemy driver."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+asyncpg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+asyncpg://" + cleaned[len("postgresql://") :]
    return cleaned


class Settings(BaseSettings):
    """Typed application settings loaded strictly from environment variables / .env."""

    model_config = SettingsConfigDict(
        env_file=(str(_BACKEND_ENV), str(_ROOT_ENV)),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "FactoryMind AI"
    app_env: str = Field(default="development", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    backend_host: str = Field(default="0.0.0.0", alias="BACKEND_HOST")
    backend_port: int = Field(default=8000, alias="BACKEND_PORT")
    cors_origins: str = Field(default="http://localhost:5173", alias="CORS_ORIGINS")
    expose_docs_in_production: bool = Field(default=False, alias="EXPOSE_DOCS_IN_PRODUCTION")

    # Optional operator bearer/header token for mutating /api/* routes in public deployments
    operator_api_token: SecretStr = Field(default=SecretStr(""), alias="OPERATOR_API_TOKEN")

    # Database (never hardcoded; must be provided via DATABASE_URL env var)
    database_url: str = Field(default="", alias="DATABASE_URL")
    db_pool_size: int = Field(default=5, ge=1, le=50, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(default=10, ge=0, le=50, alias="DB_MAX_OVERFLOW")

    # Simulator & Agents startup defaults
    simulator_tick_hz: float = Field(default=1.0, gt=0.05, le=20.0, alias="SIMULATOR_TICK_HZ")
    simulator_auto_start: bool = Field(default=False, alias="SIMULATOR_AUTO_START")
    agents_auto_start: bool = Field(default=False, alias="AGENTS_AUTO_START")

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        return value.strip()

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def operator_token_value(self) -> str:
        return self.operator_api_token.get_secret_value().strip()

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip().rstrip("/") for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def async_database_url(self) -> str:
        return normalize_async_database_url(self.database_url)

    @property
    def sync_database_url(self) -> str:
        """Return synchronous SQLAlchemy URL if needed by tooling."""
        url = self.async_database_url
        if url.startswith("postgresql+asyncpg://"):
            return url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)
        return url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
