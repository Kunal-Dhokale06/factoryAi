"""Abnormal event scenario definitions, validation, and severity classification."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from app.core.exceptions import DomainValidationError
from app.services.simulator.machine_configs import MachineSpec, SensorSpec


@dataclass(frozen=True)
class AbnormalScenario:
    """Defines how an event_type maps onto a machine sensor and abnormal target."""

    event_type: str
    candidate_sensors: Tuple[str, ...]
    direction: str  # "high" | "low" | "breakdown"
    description_template: str


EVENT_SCENARIOS: Dict[str, AbnormalScenario] = {
    "temperature_anomaly": AbnormalScenario(
        event_type="temperature_anomaly",
        candidate_sensors=("temperature", "motor_temperature"),
        direction="high",
        description_template=(
            "Abnormal thermal elevation detected on {machine_name} ({sensor_name}={observed:.2f} {unit}, "
            "normal {normal_min}-{normal_max} {unit})."
        ),
    ),
    "excessive_vibration": AbnormalScenario(
        event_type="excessive_vibration",
        candidate_sensors=("vibration",),
        direction="high",
        description_template=(
            "Excessive mechanical vibration detected on {machine_name} ({sensor_name}={observed:.2f} {unit}, "
            "normal {normal_min}-{normal_max} {unit})."
        ),
    ),
    "low_hydraulic_pressure": AbnormalScenario(
        event_type="low_hydraulic_pressure",
        candidate_sensors=("hydraulic_pressure",),
        direction="low",
        description_template=(
            "Hydraulic pressure drop detected on {machine_name} ({sensor_name}={observed:.2f} {unit}, "
            "normal {normal_min}-{normal_max} {unit})."
        ),
    ),
    "excessive_motor_load": AbnormalScenario(
        event_type="excessive_motor_load",
        candidate_sensors=("motor_load",),
        direction="high",
        description_template=(
            "Motor overload condition on {machine_name} ({sensor_name}={observed:.2f} {unit}, "
            "normal {normal_min}-{normal_max} {unit})."
        ),
    ),
    "abnormal_conveyor_speed": AbnormalScenario(
        event_type="abnormal_conveyor_speed",
        candidate_sensors=("conveyor_speed",),
        direction="low",
        description_template=(
            "Abnormal conveyor belt speed on {machine_name} ({sensor_name}={observed:.2f} {unit}, "
            "normal {normal_min}-{normal_max} {unit})."
        ),
    ),
    "machine_breakdown": AbnormalScenario(
        event_type="machine_breakdown",
        candidate_sensors=("vibration", "temperature", "motor_temperature", "hydraulic_pressure"),
        direction="breakdown",
        description_template=(
            "Machine breakdown triggered on {machine_name}: primary sensor {sensor_name} at {observed:.2f} {unit}; "
            "production halted."
        ),
    ),
}

SENSOR_DEFAULT_EVENT_TYPE: Dict[str, str] = {
    "temperature": "temperature_anomaly",
    "motor_temperature": "temperature_anomaly",
    "vibration": "excessive_vibration",
    "hydraulic_pressure": "low_hydraulic_pressure",
    "motor_load": "excessive_motor_load",
    "conveyor_speed": "abnormal_conveyor_speed",
    "rpm": "machine_breakdown",
}


def resolve_scenario_sensor(machine: MachineSpec, event_type: str) -> tuple[AbnormalScenario, SensorSpec]:
    """Resolve compatible SensorSpec for an event_type on a given machine."""
    scenario = EVENT_SCENARIOS.get(event_type)
    if scenario is None:
        raise DomainValidationError(
            "UNSUPPORTED_EVENT_TYPE",
            f"Unsupported event_type '{event_type}'.",
            {"supported_event_types": sorted(EVENT_SCENARIOS.keys())},
        )

    for candidate in scenario.candidate_sensors:
        if candidate in machine.sensors:
            return scenario, machine.sensors[candidate]

    raise DomainValidationError(
        "INCOMPATIBLE_EVENT_FOR_MACHINE",
        f"Machine '{machine.machine_id}' ({machine.name}) does not have a compatible sensor for '{event_type}'.",
        {
            "machine_id": machine.machine_id,
            "available_sensors": list(machine.sensors.keys()),
            "required_any_of": list(scenario.candidate_sensors),
        },
    )


def compute_fault_target_value(
    sensor: SensorSpec,
    direction: str,
    severity: str,
) -> float:
    """Compute realistic abnormal sensor target value calibrated to severity."""
    span = max(sensor.normal_max - sensor.normal_min, 1.0)

    if direction == "low":
        warn_low = sensor.warning_low if sensor.warning_low is not None else sensor.normal_min - 0.35 * span
        crit_low = sensor.critical_low if sensor.critical_low is not None else sensor.normal_min - 0.7 * span
        if severity == "warning":
            target = (sensor.normal_min + warn_low) / 2.0
        elif severity == "high":
            target = warn_low - 0.35 * (warn_low - crit_low)
        else:  # critical
            target = crit_low - 0.25 * span
        return round(max(sensor.hard_min, target), 2)

    if direction == "breakdown":
        if sensor.critical_high is not None:
            return round(min(sensor.hard_max, sensor.critical_high + 0.35 * span), 2)
        if sensor.critical_low is not None:
            return round(max(sensor.hard_min, sensor.critical_low - 0.25 * span), 2)
        return round(min(sensor.hard_max, sensor.normal_max + 0.8 * span), 2)

    # direction == "high"
    warn_high = sensor.warning_high if sensor.warning_high is not None else sensor.normal_max + 0.35 * span
    crit_high = sensor.critical_high if sensor.critical_high is not None else sensor.normal_max + 0.7 * span
    if severity == "warning":
        target = (sensor.normal_max + warn_high) / 2.0
    elif severity == "high":
        target = warn_high + 0.4 * (crit_high - warn_high)
    else:  # critical
        target = crit_high + 0.25 * span
    return round(min(sensor.hard_max, target), 2)


def classify_sensor_severity(value: float, sensor: SensorSpec) -> Optional[str]:
    """Classify severity ('warning' | 'high' | 'critical') if value breaches operating bounds."""
    if sensor.critical_high is not None and value >= sensor.critical_high:
        return "critical"
    if sensor.critical_low is not None and value <= sensor.critical_low:
        return "critical"
    if sensor.warning_high is not None and value >= sensor.warning_high:
        return "high"
    if sensor.warning_low is not None and value <= sensor.warning_low:
        return "high"
    if value > sensor.normal_max or value < sensor.normal_min:
        return "warning"
    return None


def build_event_description(
    scenario: AbnormalScenario,
    machine: MachineSpec,
    sensor: SensorSpec,
    observed_value: float,
) -> str:
    """Format clear human-readable description for a FactoryEvent."""
    return scenario.description_template.format(
        machine_name=machine.name,
        sensor_name=sensor.name,
        observed=observed_value,
        unit=sensor.unit,
        normal_min=sensor.normal_min,
        normal_max=sensor.normal_max,
    )
