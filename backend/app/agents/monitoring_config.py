"""Configurable threshold rules, anomaly classifications, and confidence policy."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class SensorAnomalyRule:
    """Configurable mapping from sensor deviations to anomaly classifications & actions."""

    high_anomaly_type: Optional[str] = None
    low_anomaly_type: Optional[str] = None
    # Optional fallback relative margins if a machine's sensor_config omits warning/critical bounds
    default_warning_margin_ratio: float = 0.25
    default_critical_margin_ratio: float = 0.65
    high_investigation: str = "Inspect machine subsystem and verify sensor calibration."
    low_investigation: str = "Inspect supply subsystem, actuators, and sensor integrity."


@dataclass(frozen=True)
class ConfidenceRuleConfig:
    """Deterministic rule-based confidence scoring weights (distinct from ML predictions)."""

    base_by_severity: Dict[str, float] = field(
        default_factory=lambda: {
            "warning": 0.62,
            "high": 0.78,
            "critical": 0.90,
        }
    )
    max_excursion_bonus: float = 0.06
    persistence_bonus_step: float = 0.01
    max_persistence_bonus: float = 0.03
    max_confidence: float = 0.99


@dataclass(frozen=True)
class MonitoringThresholdsConfig:
    """Centralized, overridable Monitoring Agent detection & policy configuration."""

    sensor_rules: Dict[str, SensorAnomalyRule] = field(
        default_factory=lambda: {
            "temperature": SensorAnomalyRule(
                high_anomaly_type="high_temperature",
                low_anomaly_type="low_temperature",
                high_investigation=(
                    "Inspect cooling system, lubrication flow, thermal vents, and spindle/bearing friction."
                ),
                low_investigation="Verify ambient warmup cycle and thermocouple calibration.",
            ),
            "motor_temperature": SensorAnomalyRule(
                high_anomaly_type="high_temperature",
                low_anomaly_type="low_temperature",
                high_investigation=(
                    "Inspect drive motor cooling fins, winding current draw, and mechanical belt drag."
                ),
                low_investigation="Verify motor thermal sensor wiring and ambient operating conditions.",
            ),
            "vibration": SensorAnomalyRule(
                high_anomaly_type="excessive_vibration",
                high_investigation=(
                    "Inspect bearings, shaft alignment, mounting bolts, and rotating tool/chuck balance."
                ),
            ),
            "hydraulic_pressure": SensorAnomalyRule(
                high_anomaly_type="high_hydraulic_pressure",
                low_anomaly_type="low_hydraulic_pressure",
                high_investigation="Check relief valve calibration and accumulator backpressure.",
                low_investigation=(
                    "Inspect hydraulic lines, seals, pump intake, and fluid reservoir level for leaks."
                ),
            ),
            "motor_load": SensorAnomalyRule(
                high_anomaly_type="excessive_motor_load",
                high_investigation=(
                    "Check mechanical jam, excessive feed torque, drive inverter load, and servo brake."
                ),
            ),
            "conveyor_speed": SensorAnomalyRule(
                high_anomaly_type="abnormal_conveyor_speed",
                low_anomaly_type="abnormal_conveyor_speed",
                high_investigation="Verify VFD speed reference and encoder feedback scaling.",
                low_investigation=(
                    "Check belt tension, roller jam, drive chain slip, and VFD motor frequency."
                ),
            ),
            "rpm": SensorAnomalyRule(
                high_anomaly_type="abnormal_rpm",
                low_anomaly_type="abnormal_rpm",
                high_investigation="Verify spindle speed governor and CNC G-code feed override.",
                low_investigation="Check spindle drive belt, chuck obstruction, and VFD torque limit.",
            ),
        }
    )
    shutdown_statuses: Tuple[str, ...] = ("offline", "breakdown")
    shutdown_investigation: str = (
        "Perform safety lockout check, inspect emergency-stop circuit, power feed, and fault codes."
    )
    confidence_rules: ConfidenceRuleConfig = field(default_factory=ConfidenceRuleConfig)
    severity_to_priority: Dict[str, str] = field(
        default_factory=lambda: {
            "warning": "medium",
            "high": "high",
            "critical": "critical",
        }
    )
    receiver_agent: str = "predictive_intelligence_agent"
    sender_agent: str = "monitoring_agent"
