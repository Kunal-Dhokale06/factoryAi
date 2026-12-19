"""Environment-driven NVIDIA AI Infrastructure configuration."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"
_BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"


class NvidiaSettings(BaseSettings):
    """Configuration for NVIDIA NIM, Nemotron, Embeddings, and NeMo Evaluation.

    Never hardcode credentials. Supports both Phase 7 env names (NVIDIA_BASE_URL,
    NVIDIA_NIM_MODEL, NVIDIA_REQUEST_TIMEOUT, NVIDIA_AI_ENABLED) and Phase 1
    template aliases as fallbacks.
    """

    model_config = SettingsConfigDict(
        env_file=(str(_BACKEND_ENV), str(_ROOT_ENV)),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    nvidia_api_key: SecretStr = Field(default=SecretStr(""), alias="NVIDIA_API_KEY")
    nvidia_base_url: str = Field(
        default="https://integrate.api.nvidia.com/v1",
        alias="NVIDIA_BASE_URL",
    )
    nvidia_nim_base_url_legacy: str = Field(
        default="",
        alias="NVIDIA_NIM_BASE_URL",
    )
    nvidia_nim_model: str = Field(
        default="nvidia/llama-3.3-nemotron-super-49b-v1.5",
        alias="NVIDIA_NIM_MODEL",
    )
    nvidia_embedding_model: str = Field(
        default="nvidia/llama-3.2-nv-embedqa-1b-v2",
        alias="NVIDIA_EMBEDDING_MODEL",
    )
    nvidia_embedding_dim: int = Field(default=2048, ge=64, le=8192, alias="NVIDIA_EMBEDDING_DIM")
    nvidia_request_timeout: float = Field(
        default=30.0, gt=0.5, le=300.0, alias="NVIDIA_REQUEST_TIMEOUT"
    )
    nvidia_ai_enabled: bool = Field(default=False, alias="NVIDIA_AI_ENABLED")
    nvidia_max_retries: int = Field(default=2, ge=0, le=5, alias="NVIDIA_MAX_RETRIES")
    nvidia_allow_local_embedding_fallback: bool = Field(
        default=False, alias="NVIDIA_ALLOW_LOCAL_EMBEDDING_FALLBACK"
    )
    nat_tracing_enabled: bool = Field(default=False, alias="NAT_TRACING_ENABLED")
    nat_otlp_endpoint: str = Field(
        default="http://localhost:6006/v1/traces", alias="NAT_OTLP_ENDPOINT"
    )

    @property
    def resolved_base_url(self) -> str:
        url = self.nvidia_base_url.strip()
        if not url and self.nvidia_nim_base_url_legacy.strip():
            url = self.nvidia_nim_base_url_legacy.strip()
        return url.rstrip("/")

    @property
    def api_key_value(self) -> str:
        return self.nvidia_api_key.get_secret_value().strip()

    @property
    def has_api_key(self) -> bool:
        return bool(self.api_key_value)

    @property
    def is_live_ready(self) -> bool:
        return self.nvidia_ai_enabled and self.has_api_key and bool(self.resolved_base_url)


@lru_cache(maxsize=1)
def get_nvidia_settings() -> NvidiaSettings:
    """Return cached NvidiaSettings instance."""
    return NvidiaSettings()
