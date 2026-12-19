"""Deterministic rule-based machine health scoring engine.

NOTE: This module implements purely deterministic threshold/rule-based health
scoring for Phase 2 telemetry monitoring. It is intentionally separated from
Phase 3 AI-agent failure predictions (Predictive Intelligence Agent).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional


@dataclass(frozen=True)
class HealthAssessment:
    """Deterministic health calculation output."""

    health_score: float
    health_status: str  # healthy | warning | critical | offline
    violated_sensors: List[str]


_EVENT_SEVERITY_PENALTY: Dict[str, float] = {
    "warning": 12.0,
    "high": 25.0,
    "critical": 45.0,
}


def _sensor_excursion_penalty(value: float, cfg: Dict[str, Any]) -> tuple[float, Optional[str]]:
    """Compute rule-based penalty (0..35) and severity tier for a single sensor reading."""
    normal_min = float(cfg["normal_min"])
    normal_max = float(cfg["normal_max"])
    span = max(normal_max - normal_min, 1.0)

    crit_high = cfg.get("critical_high")
    warn_high = cfg.get("warning_high")
    crit_low = cfg.get("critical_low")
    warn_low = cfg.get("warning_low")

    if crit_high is not None and value >= float(crit_high):
        excess_ratio = min((value - float(crit_high)) / span, 1.0)
        return 25.0 + 10.0 * excess_ratio, "critical"
    if crit_low is not None and value <= float(crit_low):
        excess_ratio = min((float(crit_low) - value) / span, 1.0)
        return 25.0 + 10.0 * excess_ratio, "critical"

    if warn_high is not None and value >= float(warn_high):
        ratio = min((value - float(warn_high)) / max((float(crit_high or warn_high + span) - float(warn_high)), 1.0), 1.0)
        return 14.0 + 10.0 * ratio, "high"
    if warn_low is not None and value <= float(warn_low):
        ratio = min((float(warn_low) - value) / max((float(warn_low) - float(crit_low or warn_low - span)), 1.0), 1.0)
        return 14.0 + 10.0 * ratio, "high"

    if value > normal_max:
        ratio = min((value - normal_max) / span, 1.0)
        return 4.0 + 8.0 * ratio, "warning"
    if value < normal_min:
        ratio = min((normal_min - value) / span, 1.0)
        return 4.0 + 8.0 * ratio, "warning"

    return 0.0, None


def calculate_machine_health(
    readings: Dict[str, float],
    sensor_config: Dict[str, Dict[str, Any]],
    active_event_severities: Iterable[str],
    operating_status: str,
) -> HealthAssessment:
    """Calculate deterministic health score (0..100) and status from rules."""
    status_lower = operating_status.lower()
    if status_lower == "offline":
        return HealthAssessment(health_score=0.0, health_status="offline", violated_sensors=[])

    score = 100.0
    violated_sensors: List[str] = []
    worst_sensor_tier: Optional[str] = None

    for sensor_name, cfg in sensor_config.items():
        if sensor_name not in readings:
            continue
        penalty, tier = _sensor_excursion_penalty(float(readings[sensor_name]), cfg)
        if penalty > 0.0:
            score -= penalty
            violated_sensors.append(sensor_name)
            if tier == "critical" or (tier == "high" and worst_sensor_tier != "critical") or (
                tier == "warning" and worst_sensor_tier is None
            ):
                worst_sensor_tier = tier

    severities = [s.lower() for s in active_event_severities]
    for sev in severities:
        score -= _EVENT_SEVERITY_PENALTY.get(sev, 10.0)

    if status_lower == "breakdown":
        score = min(score, 15.0)
    elif status_lower == "idle":
        score -= 2.0

    bounded_score = round(max(0.0, min(100.0, score)), 2)

    if (
        status_lower == "breakdown"
        or "critical" in severities
        or worst_sensor_tier == "critical"
        or bounded_score < 50.0
    ):
        health_status = "critical"
    elif (
        "high" in severities
        or "warning" in severities
        or worst_sensor_tier in ("warning", "high")
        or bounded_score < 80.0
    ):
        health_status = "warning"
    else:
        health_status = "healthy"

    return HealthAssessment(
        health_score=bounded_score,
        health_status=health_status,
        violated_sensors=violated_sensors,
    )
