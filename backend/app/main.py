"""FactoryMind AI FastAPI Application Entrypoint (Phase 2: Smart Factory Simulator)."""

from __future__ import annotations

import hmac
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agents.decision_agent import DecisionMakingAgent
from app.agents.monitoring_agent import MonitoringAgent
from app.agents.orchestration_agent import ExecutionOrchestrationAgent
from app.agents.predictive_agent import PredictiveIntelligenceAgent
from app.api.routes import (
    approvals,
    decision,
    digital_twin,
    events,
    health,
    machines,
    monitoring,
    nvidia,
    orchestration,
    predictive,
    simulation,
)
from app.api.ws import factory as ws_factory
from app.api.ws.manager import ws_manager
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import db_manager
from app.digital_twin.twin_service import DigitalTwinService
from app.nvidia.embedding_service import NvidiaEmbeddingService
from app.nvidia.health import NvidiaHealthService
from app.nvidia.nemo_evaluation import NemoEvaluationService
from app.nvidia.nemotron_service import NemotronReasoningService
from app.nvidia.nim_client import NvidiaNimClient
from app.services.rag.rag_service import FactoryKnowledgeRagService
from app.services.simulator.engine import FactorySimulatorEngine

logger = logging.getLogger(__name__)


def create_app(database_url: str | None = None, auto_start_override: bool | None = None) -> FastAPI:
    """Create and configure the FactoryMind AI FastAPI application."""
    settings = get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db_manager.init(database_url=database_url)
        simulator = FactorySimulatorEngine(
            session_factory=db_manager.session_factory,
            ws_manager=ws_manager,
        )
        await simulator.initialize_factory()
        app.state.simulator = simulator

        nim_client = NvidiaNimClient()
        nemotron_service = NemotronReasoningService(nim_client=nim_client)
        nvidia_embedding_service = NvidiaEmbeddingService(nim_client=nim_client)
        rag_service = FactoryKnowledgeRagService(
            session_factory=db_manager.session_factory,
            embedding_service=nvidia_embedding_service,
        )
        nemo_eval_service = NemoEvaluationService(session_factory=db_manager.session_factory)
        nvidia_health_service = NvidiaHealthService(
            nim_client=nim_client,
            embedding_service=nvidia_embedding_service,
            rag_service=rag_service,
            eval_service=nemo_eval_service,
        )
        app.state.nemotron_service = nemotron_service
        app.state.nvidia_embedding_service = nvidia_embedding_service
        app.state.rag_service = rag_service
        app.state.nemo_eval_service = nemo_eval_service
        app.state.nvidia_health_service = nvidia_health_service

        monitoring_agent = MonitoringAgent(
            session_factory=db_manager.session_factory,
            ws_manager=ws_manager,
            simulator=simulator,
            nemotron_service=nemotron_service,
        )
        await monitoring_agent.initialize()
        app.state.monitoring_agent = monitoring_agent

        predictive_agent = PredictiveIntelligenceAgent(
            session_factory=db_manager.session_factory,
            ws_manager=ws_manager,
            monitoring_agent=monitoring_agent,
            nemotron_service=nemotron_service,
        )
        await predictive_agent.initialize()
        app.state.predictive_agent = predictive_agent

        decision_agent = DecisionMakingAgent(
            session_factory=db_manager.session_factory,
            ws_manager=ws_manager,
            monitoring_agent=monitoring_agent,
            predictive_agent=predictive_agent,
            nemotron_service=nemotron_service,
            rag_service=rag_service,
        )
        await decision_agent.initialize()
        app.state.decision_agent = decision_agent

        orchestration_agent = ExecutionOrchestrationAgent(
            session_factory=db_manager.session_factory,
            ws_manager=ws_manager,
            decision_agent=decision_agent,
            nemotron_service=nemotron_service,
        )
        await orchestration_agent.initialize()
        app.state.orchestration_agent = orchestration_agent

        digital_twin_service = DigitalTwinService(
            session_factory=db_manager.session_factory,
            ws_manager=ws_manager,
        )
        await digital_twin_service.initialize()
        app.state.digital_twin_service = digital_twin_service

        should_auto_start = (
            auto_start_override
            if auto_start_override is not None
            else settings.simulator_auto_start
        )
        if should_auto_start:
            await simulator.start()

        should_auto_start_agents = (
            auto_start_override
            if auto_start_override is not None
            else settings.agents_auto_start
        )
        if should_auto_start_agents:
            for agent in (
                monitoring_agent,
                predictive_agent,
                decision_agent,
                orchestration_agent,
            ):
                if not agent.is_running:
                    await agent.start()

        logger.info("FactoryMind AI backend startup complete.")
        try:
            yield
        finally:
            if orchestration_agent.is_running:
                await orchestration_agent.stop()
            if decision_agent.is_running:
                await decision_agent.stop()
            if predictive_agent.is_running:
                await predictive_agent.stop()
            if monitoring_agent.is_running:
                await monitoring_agent.stop()
            if simulator.is_loop_active:
                await simulator.stop()
            await db_manager.dispose()
            logger.info("FactoryMind AI backend shutdown complete.")

    docs_enabled = not settings.is_production or settings.expose_docs_in_production
    app = FastAPI(
        title=settings.app_name,
        version="0.2.0",
        description="FactoryMind AI — Agentic Smart Factory Orchestration Engine",
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    # Register optional operator-token middleware BEFORE CORSMiddleware so CORS remains outermost
    expected_token = settings.operator_token_value
    if expected_token:

        @app.middleware("http")
        async def operator_token_guard(request: Request, call_next):  # type: ignore[no-untyped-def]
            if (
                request.method in {"POST", "PUT", "PATCH", "DELETE"}
                and request.url.path.startswith("/api/")
            ):
                auth_header = request.headers.get("authorization", "")
                bearer = (
                    auth_header[7:].strip()
                    if auth_header.lower().startswith("bearer ")
                    else ""
                )
                header_token = request.headers.get("x-operator-token", "").strip()
                provided = header_token or bearer
                if not provided or not hmac.compare_digest(provided, expected_token):
                    return JSONResponse(
                        status_code=401,
                        content={
                            "code": "OPERATOR_AUTH_REQUIRED",
                            "message": "Valid operator API token is required for mutating operations.",
                            "details": {},
                        },
                    )
            return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list or ["http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    register_exception_handlers(app)

    app.include_router(health.router, prefix="/api")
    app.include_router(machines.router, prefix="/api")
    app.include_router(events.router, prefix="/api")
    app.include_router(simulation.router, prefix="/api")
    app.include_router(monitoring.router, prefix="/api")
    app.include_router(predictive.router, prefix="/api")
    app.include_router(decision.router, prefix="/api")
    app.include_router(orchestration.router, prefix="/api")
    app.include_router(approvals.router, prefix="/api")
    app.include_router(nvidia.router, prefix="/api")
    app.include_router(digital_twin.router, prefix="/api")
    app.include_router(ws_factory.router)

    return app


app = create_app()
