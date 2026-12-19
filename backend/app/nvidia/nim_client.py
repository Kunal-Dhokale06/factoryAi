"""Reusable asynchronous NVIDIA NIM API client using OpenAI-compatible REST contracts."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, List, Optional

import httpx

from app.core.exceptions import AppError
from app.nvidia.config import NvidiaSettings, get_nvidia_settings

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


class NvidiaServiceError(AppError):
    """Typed NVIDIA NIM error (never leaks API credentials)."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 503,
        details: Dict[str, Any] | None = None,
    ) -> None:
        super().__init__(code=code, message=message, status_code=status_code, details=details)


class NvidiaNimClient:
    """Async client for NVIDIA NIM chat completions, embeddings, and model listing."""

    def __init__(
        self,
        settings: Optional[NvidiaSettings] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self._settings = settings or get_nvidia_settings()
        self._transport = transport

    @property
    def settings(self) -> NvidiaSettings:
        return self._settings

    def _build_headers(self) -> Dict[str, str]:
        api_key = self._settings.api_key_value
        if not api_key:
            raise NvidiaServiceError(
                code="NVIDIA_API_KEY_MISSING",
                message="NVIDIA_API_KEY is not configured.",
                status_code=503,
            )
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _new_client(self) -> httpx.AsyncClient:
        kwargs: Dict[str, Any] = {
            "base_url": self._settings.resolved_base_url,
            "timeout": httpx.Timeout(self._settings.nvidia_request_timeout),
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.AsyncClient(**kwargs)

    async def _request_with_retries(
        self,
        method: str,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
        require_auth: bool = True,
    ) -> Dict[str, Any]:
        headers = self._build_headers() if require_auth else {"Accept": "application/json"}
        max_attempts = 1 + self._settings.nvidia_max_retries
        last_exc: Optional[Exception] = None

        async with self._new_client() as client:
            for attempt in range(1, max_attempts + 1):
                try:
                    response = await client.request(method, path, headers=headers, json=json_body)
                    if response.status_code == 200:
                        try:
                            data = response.json()
                        except ValueError as exc:
                            raise NvidiaServiceError(
                                code="NVIDIA_INVALID_JSON",
                                message="NVIDIA NIM returned non-JSON response.",
                                status_code=502,
                            ) from exc
                        if not isinstance(data, dict):
                            raise NvidiaServiceError(
                                code="NVIDIA_INVALID_RESPONSE",
                                message="NVIDIA NIM response must be a JSON object.",
                                status_code=502,
                            )
                        return data

                    if response.status_code in (401, 403):
                        raise NvidiaServiceError(
                            code="NVIDIA_AUTH_FAILED",
                            message=f"NVIDIA NIM authentication failed (HTTP {response.status_code}).",
                            status_code=502,
                            details={"http_status": response.status_code},
                        )

                    if response.status_code in _RETRYABLE_STATUS_CODES and attempt < max_attempts:
                        await asyncio.sleep(0.2 * attempt)
                        continue

                    err_preview = response.text[:300]
                    raise NvidiaServiceError(
                        code="NVIDIA_UPSTREAM_ERROR",
                        message=f"NVIDIA NIM returned HTTP {response.status_code}.",
                        status_code=502 if response.status_code >= 500 else 400,
                        details={"http_status": response.status_code, "detail": err_preview},
                    )
                except httpx.TimeoutException as exc:
                    last_exc = exc
                    if attempt < max_attempts:
                        await asyncio.sleep(0.2 * attempt)
                        continue
                    raise NvidiaServiceError(
                        code="NVIDIA_TIMEOUT",
                        message=f"NVIDIA NIM request timed out after {self._settings.nvidia_request_timeout}s.",
                        status_code=504,
                    ) from exc
                except httpx.RequestError as exc:
                    last_exc = exc
                    if attempt < max_attempts:
                        await asyncio.sleep(0.2 * attempt)
                        continue
                    raise NvidiaServiceError(
                        code="NVIDIA_UNREACHABLE",
                        message=f"Unable to reach NVIDIA NIM endpoint: {type(exc).__name__}",
                        status_code=503,
                    ) from exc

        raise NvidiaServiceError(
            code="NVIDIA_UNREACHABLE",
            message=f"NVIDIA NIM request failed: {last_exc}",
            status_code=503,
        )

    async def chat_completion(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.1,
        max_tokens: int = 1024,
        response_format: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Call OpenAI-compatible NVIDIA NIM /chat/completions endpoint."""
        payload: Dict[str, Any] = {
            "model": model or self._settings.nvidia_nim_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format is not None:
            payload["response_format"] = response_format

        data = await self._request_with_retries("POST", "/chat/completions", json_body=payload)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise NvidiaServiceError(
                code="NVIDIA_INVALID_RESPONSE",
                message="NVIDIA NIM chat completion response missing 'choices'.",
                status_code=502,
            )
        return data

    async def create_embeddings(
        self,
        inputs: List[str],
        model: Optional[str] = None,
        input_type: str = "query",
        encoding_format: str = "float",
    ) -> Dict[str, Any]:
        """Call NVIDIA NIM /embeddings endpoint with asymmetric input_type ('passage' | 'query')."""
        if not inputs:
            raise NvidiaServiceError(
                code="EMPTY_EMBEDDING_INPUT",
                message="At least one text input is required for embedding generation.",
                status_code=422,
            )
        payload: Dict[str, Any] = {
            "model": model or self._settings.nvidia_embedding_model,
            "input": inputs,
            "input_type": input_type,
            "encoding_format": encoding_format,
        }
        data = await self._request_with_retries("POST", "/embeddings", json_body=payload)
        items = data.get("data")
        if not isinstance(items, list) or len(items) != len(inputs):
            raise NvidiaServiceError(
                code="NVIDIA_INVALID_RESPONSE",
                message="NVIDIA NIM embeddings response count does not match input count.",
                status_code=502,
            )
        return data

    async def list_models(self) -> List[Dict[str, Any]]:
        """Query /models on the configured NIM endpoint."""
        data = await self._request_with_retries("GET", "/models", require_auth=True)
        models = data.get("data", [])
        return models if isinstance(models, list) else []

    async def check_connectivity(self) -> Dict[str, Any]:
        """Verify honest connectivity to the configured NVIDIA NIM endpoint."""
        if not self._settings.has_api_key:
            return {
                "connected": False,
                "status": "unconfigured",
                "detail": "NVIDIA_API_KEY is not configured.",
                "base_url": self._settings.resolved_base_url,
            }
        try:
            models = await self.list_models()
            return {
                "connected": True,
                "status": "connected",
                "detail": f"Connected to NIM endpoint ({len(models)} models listed).",
                "base_url": self._settings.resolved_base_url,
            }
        except NvidiaServiceError as exc:
            return {
                "connected": False,
                "status": "unreachable" if exc.code in ("NVIDIA_UNREACHABLE", "NVIDIA_TIMEOUT") else "error",
                "detail": exc.message,
                "error_code": exc.code,
                "base_url": self._settings.resolved_base_url,
            }
