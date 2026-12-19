"""Unit tests for machine configs, severity classification, health scoring, and abnormal scenarios."""

from __future__ import annotations

import pytest

from app.core.exceptions import DomainValidationError
from app.services.simulator.anomalies import (
    EVENT_SCENARIOS,
    classify_sensor_severity,
    compute_fault_target_value,
    resolve_scenario_sensor,
)
from app.services.simulator.health import calculate_machine_health
from app.services.simulator.machine_configs import DEFAULT_FACTORY_MACHINES, get_machine_registry


def test_default_factory_has_five_required_machines() -> None:
    registry = get_machine_registry()
    assert set(registry.keys()) == {"M-101", "M-102", "M-103", "M-104", "M-105"}

    assert set(registry["M-101"].sensors.keys()) == {"temperature", "vibration", "rpm"}
    assert set(registry["M-102"].sensors.keys()) == {"temperature", "hydraulic_pressure", "vibration"}
    assert set(registry["M-103"].sensors.keys()) == {"temperature", "motor_load", "vibration"}
    assert set(registry["M-104"].sensors.keys()) == {"motor_temperature", "conveyor_speed", "vibration"}
    assert set(registry["M-105"].sensors.keys()) == {"temperature", "vibration", "motor_load"}


def test_severity_classification_high_and_low_bounds() -> None:
    registry = get_machine_registry()
    temp = registry["M-101"].sensors["temperature"]
    assert classify_sensor_severity(60.0, temp) is None
    assert classify_sensor_severity(78.0, temp) == "warning"
    assert classify_sensor_severity(85.0, temp) == "high"
    assert classify_sensor_severity(95.0, temp) == "critical"

    pressure = registry["M-102"].sensors["hydraulic_pressure"]
    assert classify_sensor_severity(185.0, pressure) is None
    assert classify_sensor_severity(150.0, pressure) == "warning"
    assert classify_sensor_severity(130.0, pressure) == "high"
    assert classify_sensor_severity(105.0, pressure) == "critical"


def test_all_event_scenarios_and_incompatible_machine_rejection() -> None:
    registry = get_machine_registry()
    assert len(EVENT_SCENARIOS) == 6

    for sev in ("warning", "high", "critical"):
        scenario, sensor = resolve_scenario_sensor(registry["M-102"], "low_hydraulic_pressure")
        target = compute_fault_target_value(sensor, scenario.direction, sev)
        assert classify_sensor_severity(target, sensor) == sev

    with pytest.raises(DomainValidationError) as exc_info:
        resolve_scenario_sensor(registry["M-101"], "low_hydraulic_pressure")
    assert exc_info.value.code == "INCOMPATIBLE_EVENT_FOR_MACHINE"


def test_deterministic_health_score_calculation() -> None:
    registry = get_machine_registry()
    m101_cfg = registry["M-101"].sensor_config_payload()

    healthy = calculate_machine_health(
        readings={"temperature": 60.0, "vibration": 2.0, "rpm": 3600.0},
        sensor_config=m101_cfg,
        active_event_severities=[],
        operating_status="running",
    )
    assert healthy.health_score == 100.0
    assert healthy.health_status == "healthy"
    assert healthy.violated_sensors == []

    warning = calculate_machine_health(
        readings={"temperature": 79.0, "vibration": 2.0, "rpm": 3600.0},
        sensor_config=m101_cfg,
        active_event_severities=["warning"],
        operating_status="warning",
    )
    assert 50.0 <= warning.health_score < 90.0
    assert warning.health_status == "warning"
    assert "temperature" in warning.violated_sensors

    critical = calculate_machine_health(
        readings={"temperature": 98.0, "vibration": 9.5, "rpm": 0.0},
        sensor_config=m101_cfg,
        active_event_severities=["critical"],
        operating_status="breakdown",
    )
    assert 0.0 <= critical.health_score <= 15.0
    assert critical.health_status == "critical"

    offline = calculate_machine_health(
        readings={"temperature": 0.0, "vibration": 0.0, "rpm": 0.0},
        sensor_config=m101_cfg,
        active_event_severities=[],
        operating_status="offline",
    )
    assert offline.health_score == 0.0
    assert offline.health_status == "offline"


def test_machine_registry_extensible_with_custom_machine() -> None:
    custom_list = list(DEFAULT_FACTORY_MACHINES)
    assert len(custom_list) == 5
    registry = get_machine_registry(custom_list)
    assert "M-105" in registry
