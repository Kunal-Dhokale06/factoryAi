"""Configurable business rules, priority scoring weights, and approval policy."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass(frozen=True)
class BusinessRuleConfig:
    """Declarative specification for an operational decision business rule."""

    rule_id: str
    rule_name: str
    description: str
    enabled: bool = True
    default_priority_impact: str = "medium"
    requires_human_approval: bool = False


@dataclass(frozen=True)
class PriorityWeightsConfig:
    """Transparent deterministic priority scoring weights (sum = 100 max points).

    NOTE: Priority scores quantify operational urgency and business impact,
    NOT statistical probability of machine failure.
    """

    max_anomaly_severity_score: float = 25.0
    max_predictive_risk_score: float = 25.0
    max_machine_health_score: float = 20.0
    max_repeated_incidents_score: float = 15.0
    max_production_impact_score: float = 15.0

    medium_threshold: float = 25.0
    high_threshold: float = 55.0
    critical_threshold: float = 80.0

    material_priority_delta: float = 4.0


@dataclass(frozen=True)
class DecisionRulesThresholds:
    """Configurable thresholds driving Rules A-F evaluation."""

    repeated_occurrence_threshold: int = 3
    repeated_finding_count_threshold: int = 2
    critical_vibration_fallback: float = 7.0
    critical_temperature_fallback: float = 88.0


@dataclass(frozen=True)
class DecisionAgentConfig:
    """Top-level configuration container for the Decision-Making Agent."""

    weights: PriorityWeightsConfig = field(default_factory=PriorityWeightsConfig)
    thresholds: DecisionRulesThresholds = field(default_factory=DecisionRulesThresholds)

    agent_name: str = "decision_making_agent"
    monitoring_agent_name: str = "monitoring_agent"
    predictive_agent_name: str = "predictive_intelligence_agent"
    downstream_agent: str = "execution_orchestration_agent"

    # Relative production impact factor per machine (0.0 .. 1.0)
    machine_production_impact: Dict[str, float] = field(
        default_factory=lambda: {
            "M-101": 0.85,  # CNC Cutting Machine
            "M-102": 0.90,  # Hydraulic Press
            "M-103": 0.80,  # Robotic Arm
            "M-104": 1.00,  # Conveyor System (line-wide bottleneck)
            "M-105": 0.85,  # Assembly Machine
        }
    )

    rules: List[BusinessRuleConfig] = field(
        default_factory=lambda: [
            BusinessRuleConfig(
                rule_id="RULE_A_CRITICAL_TEMPERATURE",
                rule_name="Critical Temperature Isolation Rule",
                description=(
                    "If a machine has a critical temperature anomaly, recommend stopping or "
                    "isolating the affected machine, mark decision critical, and require human approval."
                ),
                default_priority_impact="critical",
                requires_human_approval=True,
            ),
            BusinessRuleConfig(
                rule_id="RULE_B_HIGH_VIBRATION",
                rule_name="Critical Vibration Inspection Rule",
                description=(
                    "If vibration exceeds its configured critical threshold, recommend inspecting "
                    "bearings, motors, or mechanical components and increase maintenance priority."
                ),
                default_priority_impact="high",
                requires_human_approval=True,
            ),
            BusinessRuleConfig(
                rule_id="RULE_C_HIGH_PREDICTIVE_RISK",
                rule_name="High Predictive Risk Preventive Maintenance Rule",
                description=(
                    "If predictive risk level is high or critical, recommend preventive maintenance "
                    "and prioritize by risk and production impact."
                ),
                default_priority_impact="high",
                requires_human_approval=True,
            ),
            BusinessRuleConfig(
                rule_id="RULE_D_REPEATED_ANOMALIES",
                rule_name="Repeated Anomaly Escalation Rule",
                description=(
                    "If a machine repeatedly experiences anomalies, escalate incident priority "
                    "and recommend a detailed root-cause inspection."
                ),
                default_priority_impact="escalate_one_tier",
                requires_human_approval=False,
            ),
            BusinessRuleConfig(
                rule_id="RULE_E_OFFLINE_MACHINE",
                rule_name="Unexpected Offline / Breakdown Investigation Rule",
                description=(
                    "If a machine unexpectedly enters offline or breakdown state, recommend "
                    "operational investigation, flag production disruption, and require human approval."
                ),
                default_priority_impact="critical",
                requires_human_approval=True,
            ),
            BusinessRuleConfig(
                rule_id="RULE_F_CONFLICTING_FINDINGS",
                rule_name="Conflicting Agent Findings Safety Gate Rule",
                description=(
                    "If Monitoring Agent and Predictive Intelligence Agent provide conflicting "
                    "findings, record the conflict, avoid unsafe automatic decisions, and require human review."
                ),
                default_priority_impact="high",
                requires_human_approval=True,
            ),
        ]
    )
