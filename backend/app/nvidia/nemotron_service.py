"""NVIDIA Nemotron decision-support reasoning service with Pydantic validation."""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from app.nvidia.nim_client import NvidiaNimClient, NvidiaServiceError

logger = logging.getLogger(__name__)


class FactoryReasoningContext(BaseModel):
    """Structured factory context passed to Nemotron for decision-support reasoning."""

    machine_id: str
    machine_name: str = ""
    sensor_readings: Dict[str, Any] = Field(default_factory=dict)
    monitoring_findings: List[Dict[str, Any]] = Field(default_factory=list)
    predictive_assessments: List[Dict[str, Any]] = Field(default_factory=list)
    machine_history: List[Dict[str, Any]] = Field(default_factory=list)
    operational_decisions: List[Dict[str, Any]] = Field(default_factory=list)
    maintenance_recommendations: List[Dict[str, Any]] = Field(default_factory=list)
    rag_context: List[Dict[str, Any]] = Field(default_factory=list)
    workflow_summary: Optional[Dict[str, Any]] = None
    focus_question: Optional[str] = None


class NemotronReasoningOutput(BaseModel):
    """Validated structured reasoning output returned by Nemotron."""

    situation_summary: str
    relevant_evidence: List[str] = Field(default_factory=list)
    possible_causes: List[str] = Field(default_factory=list)
    recommended_actions: List[str] = Field(default_factory=list)
    risk_considerations: List[str] = Field(default_factory=list)
    explanation: str
    provider: Literal["nvidia_nemotron", "unavailable_fallback"] = "nvidia_nemotron"
    model: str
    latency_ms: Optional[float] = None
    advisory_only: bool = True


class NemotronReasoningService:
    """Decision-support reasoning wrapper around NVIDIA Nemotron NIM.

    IMPORTANT: Outputs are strictly advisory. Deterministic business rules and
    human-in-the-loop approval gates remain authoritative.
    """

    def __init__(self, nim_client: Optional[NvidiaNimClient] = None) -> None:
        self._client = nim_client or NvidiaNimClient()

    @property
    def client(self) -> NvidiaNimClient:
        return self._client

    def _build_messages(self, context: FactoryReasoningContext) -> List[Dict[str, str]]:
        system_prompt = (
            "You are FactoryMind AI's industrial engineering reasoning assistant running on NVIDIA Nemotron. "
            "Analyze the provided JSON factory context strictly from observed evidence. "
            "Do NOT invent sensor readings, manuals, or execution authority. "
            "All actions remain subject to deterministic safety rules and human approval. "
            "Respond ONLY with valid JSON containing keys: "
            "situation_summary (string), relevant_evidence (array of strings), "
            "possible_causes (array of strings), recommended_actions (array of strings), "
            "risk_considerations (array of strings), explanation (string)."
        )
        user_content = json.dumps(context.model_dump(mode="json"), indent=2)
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

    @staticmethod
    def _extract_json_object(raw_text: str) -> Dict[str, Any]:
        cleaned = raw_text.strip()
        fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
        if fence_match:
            cleaned = fence_match.group(1).strip()
        try:
            parsed = json.loads(cleaned)
        except ValueError as exc:
            raise NvidiaServiceError(
                code="NEMOTRON_INVALID_JSON",
                message="Nemotron response could not be parsed as JSON.",
                status_code=502,
                details={"raw_preview": raw_text[:250]},
            ) from exc
        if not isinstance(parsed, dict):
            raise NvidiaServiceError(
                code="NEMOTRON_INVALID_JSON",
                message="Nemotron JSON output must be an object.",
                status_code=502,
            )
        return parsed

    async def reason(
        self,
        context: FactoryReasoningContext,
        model: Optional[str] = None,
        allow_fallback: bool = False,
    ) -> NemotronReasoningOutput:
        """Invoke NVIDIA Nemotron NIM and validate structured JSON output with Pydantic."""
        settings = self._client.settings
        target_model = model or settings.nvidia_nim_model

        if not settings.nvidia_ai_enabled or not settings.has_api_key:
            if not allow_fallback:
                reason_msg = (
                    "NVIDIA_AI_ENABLED is false."
                    if not settings.nvidia_ai_enabled
                    else "NVIDIA_API_KEY is not configured."
                )
                raise NvidiaServiceError(
                    code="NVIDIA_NOT_ENABLED" if not settings.nvidia_ai_enabled else "NVIDIA_API_KEY_MISSING",
                    message=reason_msg,
                    status_code=503,
                )
            return self._build_unavailable_fallback(context, target_model, "NVIDIA NIM unconfigured/disabled")

        start = time.perf_counter()
        try:
            raw_resp = await self._client.chat_completion(
                messages=self._build_messages(context),
                model=target_model,
                temperature=0.1,
                max_tokens=4096,
            )
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            content = raw_resp["choices"][0]["message"].get("content")
            if not isinstance(content, str) or not content.strip():
                raise NvidiaServiceError(
                    code="NEMOTRON_EMPTY_CONTENT",
                    message="Nemotron returned empty message content.",
                    status_code=502,
                    details={"finish_reason": raw_resp["choices"][0].get("finish_reason")},
                )
            parsed = self._extract_json_object(content)
            return NemotronReasoningOutput(
                situation_summary=parsed["situation_summary"],
                relevant_evidence=parsed.get("relevant_evidence", []),
                possible_causes=parsed.get("possible_causes", []),
                recommended_actions=parsed.get("recommended_actions", []),
                risk_considerations=parsed.get("risk_considerations", []),
                explanation=parsed["explanation"],
                provider="nvidia_nemotron",
                model=raw_resp.get("model", target_model),
                latency_ms=elapsed_ms,
                advisory_only=True,
            )
        except (KeyError, TypeError, ValidationError) as exc:
            raise NvidiaServiceError(
                code="NEMOTRON_SCHEMA_VALIDATION_FAILED",
                message=f"Nemotron response failed schema validation: {exc}",
                status_code=502,
            ) from exc
        except NvidiaServiceError as exc:
            if allow_fallback:
                return self._build_unavailable_fallback(context, target_model, exc.message)
            raise

    @staticmethod
    def _build_unavailable_fallback(
        context: FactoryReasoningContext,
        model: str,
        reason: str,
    ) -> NemotronReasoningOutput:
        """Explicitly labeled non-LLM fallback when optional agent AI enhancement is unavailable."""
        findings_count = len(context.monitoring_findings)
        risk_count = len(context.predictive_assessments)
        return NemotronReasoningOutput(
            situation_summary=(
                f"Deterministic summary for {context.machine_id} (NVIDIA Nemotron unavailable: {reason})."
            ),
            relevant_evidence=[
                f"Sensor readings keys: {sorted(context.sensor_readings.keys())}",
                f"Monitoring findings attached: {findings_count}",
                f"Predictive assessments attached: {risk_count}",
            ],
            possible_causes=["Requires live Nemotron inference or manual engineering analysis."],
            recommended_actions=["Rely on deterministic business rules and human approval gates."],
            risk_considerations=["AI reasoning unavailable; no autonomous override permitted."],
            explanation=f"Fallback summary generated because NVIDIA Nemotron was unavailable ({reason}).",
            provider="unavailable_fallback",
            model=model,
            latency_ms=None,
            advisory_only=True,
        )
