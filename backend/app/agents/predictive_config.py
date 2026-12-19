"""Configurable windows, scoring weights, and pattern thresholds for Predictive Agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Tuple


@dataclass(frozen=True)
class PredictiveWindowsConfig:
    """Configurable historical lookback windows (in minutes)."""

    short_window_minutes: int = 15
    medium_window_minutes: int = 60
    long_window_minutes: int = 1440  # 24 hours
    default_analysis_window_minutes: int = 60
    min_samples_for_trend: int = 3
    min_samples_for_sufficient: int = 5


@dataclass(frozen=True)
class PredictiveRiskWeightsConfig:
    """Transparent deterministic risk scoring weights (sum = 100 max points)."""

    max_current_deviation_score: float = 30.0
    max_historical_trend_score: float = 25.0
    max_anomaly_frequency_score: float = 20.0
    max_abnormal_duration_score: float = 15.0
    max_operating_state_score: float = 10.0

    # Risk classification thresholds (0..100)
    medium_threshold: float = 25.0
    high_threshold: float = 55.0
    critical_threshold: float = 80.0

    # Material change delta for duplicate assessment suppression
    material_score_delta: float = 3.0


@dataclass(frozen=True)
class PatternThresholdsConfig:
    """Configurable thresholds for temporal and multi-sensor failure pattern detection."""

    # Normalized slope thresholds relative to sensor normal span per minute
    temp_rising_slope_per_min: float = 0.08
    vibration_rising_slope_per_min: float = 0.025
    pressure_falling_slope_per_min: float = -0.35
    motor_load_high_avg_ratio: float = 0.85  # Fraction toward warning_high / normal_max
    conveyor_speed_cv_threshold: float = 0.08  # Coefficient of variation or std threshold
    conveyor_speed_std_threshold: float = 1.5
    repeated_anomaly_min_count: int = 2
    repeated_shutdown_min_count: int = 2


@dataclass(frozen=True)
class FailureCategoryTemplate:
    """Maps a failure category to recommended maintenance action and urgency."""

    category: str
    maintenance_action: str
    urgency_by_risk: Dict[str, str] = field(
        default_factory=lambda: {
            "critical": "immediate_dispatch",
            "high": "within_current_shift",
            "medium": "within_24_hours",
            "low": "next_scheduled_pm",
        }
    )


@dataclass(frozen=True)
class PredictiveAgentConfig:
    """Top-level configuration container for the Predictive Intelligence Agent."""

    windows: PredictiveWindowsConfig = field(default_factory=PredictiveWindowsConfig)
    weights: PredictiveRiskWeightsConfig = field(default_factory=PredictiveRiskWeightsConfig)
    patterns: PatternThresholdsConfig = field(default_factory=PatternThresholdsConfig)

    agent_name: str = "predictive_intelligence_agent"
    upstream_agent: str = "monitoring_agent"
    downstream_agent: str = "decision_making_agent"

    risk_to_priority: Dict[str, str] = field(
        default_factory=lambda: {
            "low": "low",
            "medium": "medium",
            "high": "high",
            "critical": "urgent",
        }
    )
    risk_to_message_priority: Dict[str, str] = field(
        default_factory=lambda: {
            "low": "low",
            "medium": "medium",
            "high": "high",
            "critical": "critical",
        }
    )

    category_templates: Dict[str, FailureCategoryTemplate] = field(
        default_factory=lambda: {
            "hydraulic_system_failure": FailureCategoryTemplate(
                category="hydraulic_system_failure",
                maintenance_action=(
                    "Inspect hydraulic fluid reservoir level, pump pressure regulation valve, "
                    "seals, and cooling circuit."
                ),
            ),
            "thermal_overload_or_cooling_failure": FailureCategoryTemplate(
                category="thermal_overload_or_cooling_failure",
                maintenance_action=(
                    "Inspect cooling fans, heat exchanger, lubrication flow, and thermal sensors "
                    "for overheating root cause."
                ),
            ),
            "bearing_or_mechanical_imbalance": FailureCategoryTemplate(
                category="bearing_or_mechanical_imbalance",
                maintenance_action=(
                    "Perform bearing vibration spectrum check, shaft/spindle alignment, and "
                    "fastener torque inspection."
                ),
            ),
            "motor_drive_overload": FailureCategoryTemplate(
                category="motor_drive_overload",
                maintenance_action=(
                    "Inspect motor drive inverter current limits, mechanical linkage resistance, "
                    "and servo/gearbox load."
                ),
            ),
            "conveyor_drive_instability": FailureCategoryTemplate(
                category="conveyor_drive_instability",
                maintenance_action=(
                    "Check conveyor belt tension, roller bearings, VFD speed reference, and "
                    "tachometer/encoder feedback."
                ),
            ),
            "critical_system_breakdown": FailureCategoryTemplate(
                category="critical_system_breakdown",
                maintenance_action=(
                    "Execute lockout/tagout safety inspection, review controller fault codes, "
                    "and inspect power/drive subsystems before restart."
                ),
            ),
            "nominal_operation": FailureCategoryTemplate(
                category="nominal_operation",
                maintenance_action="Continue routine telemetry monitoring per standard preventive schedule.",
            ),
        }
    )
