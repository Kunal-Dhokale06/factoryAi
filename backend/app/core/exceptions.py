"""Typed domain exceptions and FastAPI error handlers."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ErrorResponse(BaseModel):
    """Uniform error payload returned by all REST endpoints."""

    code: str
    message: str
    details: Dict[str, Any] = Field(default_factory=dict)
    trace_id: str
    timestamp: datetime


class AppError(Exception):
    """Base application exception."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class NotFoundError(AppError):
    """Resource not found."""

    def __init__(self, code: str, message: str, details: Dict[str, Any] | None = None) -> None:
        super().__init__(code=code, message=message, status_code=status.HTTP_404_NOT_FOUND, details=details)


class ConflictError(AppError):
    """Invalid state transition or duplicate operation."""

    def __init__(self, code: str, message: str, details: Dict[str, Any] | None = None) -> None:
        super().__init__(code=code, message=message, status_code=status.HTTP_409_CONFLICT, details=details)


class DomainValidationError(AppError):
    """Domain-level validation error."""

    def __init__(self, code: str, message: str, details: Dict[str, Any] | None = None) -> None:
        super().__init__(
            code=code,
            message=message,
            status_code=422,
            details=details,
        )


def _error_json(
    status_code: int,
    code: str,
    message: str,
    details: Dict[str, Any] | None = None,
) -> JSONResponse:
    payload = ErrorResponse(
        code=code,
        message=message,
        details=details or {},
        trace_id=str(uuid4()),
        timestamp=datetime.now(timezone.utc),
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent exception handlers to the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return _error_json(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_json(
            422,
            "REQUEST_VALIDATION_ERROR",
            "Request payload or query parameters failed validation.",
            {"errors": exc.errors()},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", exc)
        return _error_json(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "INTERNAL_SERVER_ERROR",
            "An unexpected internal error occurred.",
        )
