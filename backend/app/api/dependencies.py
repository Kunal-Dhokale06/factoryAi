"""FastAPI dependency providers."""

from __future__ import annotations

from fastapi import Request

from app.agents.decision_agent import DecisionMakingAgent
from app.agents.monitoring_agent import MonitoringAgent
from app.agents.orchestration_agent import ExecutionOrchestrationAgent
from app.agents.predictive_agent import PredictiveIntelligenceAgent
from app.digital_twin.twin_service import DigitalTwinService
from app.nvidia.embedding_service import NvidiaEmbeddingService
from app.nvidia.health import NvidiaHealthService
from app.nvidia.nemo_evaluation import NemoEvaluationService
from app.nvidia.nemotron_service import NemotronReasoningService
from app.services.rag.rag_service import FactoryKnowledgeRagService
from app.services.simulator.engine import FactorySimulatorEngine


def get_simulator(request: Request) -> FactorySimulatorEngine:
    """Return the active FactorySimulatorEngine from application state."""
    simulator = getattr(request.app.state, "simulator", None)
    if simulator is None:
        raise RuntimeError("Simulator engine is not initialized on app.state.")
    return simulator


def get_monitoring_agent(request: Request) -> MonitoringAgent:
    """Return the active MonitoringAgent from application state."""
    agent = getattr(request.app.state, "monitoring_agent", None)
    if agent is None:
        raise RuntimeError("MonitoringAgent is not initialized on app.state.")
    return agent


def get_predictive_agent(request: Request) -> PredictiveIntelligenceAgent:
    """Return the active PredictiveIntelligenceAgent from application state."""
    agent = getattr(request.app.state, "predictive_agent", None)
    if agent is None:
        raise RuntimeError("PredictiveIntelligenceAgent is not initialized on app.state.")
    return agent


def get_decision_agent(request: Request) -> DecisionMakingAgent:
    """Return the active DecisionMakingAgent from application state."""
    agent = getattr(request.app.state, "decision_agent", None)
    if agent is None:
        raise RuntimeError("DecisionMakingAgent is not initialized on app.state.")
    return agent


def get_orchestration_agent(request: Request) -> ExecutionOrchestrationAgent:
    """Return the active ExecutionOrchestrationAgent from application state."""
    agent = getattr(request.app.state, "orchestration_agent", None)
    if agent is None:
        raise RuntimeError("ExecutionOrchestrationAgent is not initialized on app.state.")
    return agent


def get_nemotron_service(request: Request) -> NemotronReasoningService:
    svc = getattr(request.app.state, "nemotron_service", None)
    if svc is None:
        raise RuntimeError("NemotronReasoningService is not initialized on app.state.")
    return svc


def get_nvidia_embedding_service(request: Request) -> NvidiaEmbeddingService:
    svc = getattr(request.app.state, "nvidia_embedding_service", None)
    if svc is None:
        raise RuntimeError("NvidiaEmbeddingService is not initialized on app.state.")
    return svc


def get_rag_service(request: Request) -> FactoryKnowledgeRagService:
    svc = getattr(request.app.state, "rag_service", None)
    if svc is None:
        raise RuntimeError("FactoryKnowledgeRagService is not initialized on app.state.")
    return svc


def get_nvidia_health_service(request: Request) -> NvidiaHealthService:
    svc = getattr(request.app.state, "nvidia_health_service", None)
    if svc is None:
        raise RuntimeError("NvidiaHealthService is not initialized on app.state.")
    return svc


def get_nemo_eval_service(request: Request) -> NemoEvaluationService:
    svc = getattr(request.app.state, "nemo_eval_service", None)
    if svc is None:
        raise RuntimeError("NemoEvaluationService is not initialized on app.state.")
    return svc


def get_digital_twin_service(request: Request) -> DigitalTwinService:
    svc = getattr(request.app.state, "digital_twin_service", None)
    if svc is None:
        raise RuntimeError("DigitalTwinService is not initialized on app.state.")
    return svc
