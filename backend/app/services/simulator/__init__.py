"""Smart Factory Simulator service exports."""

from app.services.simulator.anomalies import (
    EVENT_SCENARIOS,
    classify_sensor_severity,
    compute_fault_target_value,
    resolve_scenario_sensor,
)
from app.services.simulator.engine import FactorySimulatorEngine
from app.services.simulator.health import HealthAssessment, calculate_machine_health
from app.services.simulator.machine_configs import (
    DEFAULT_FACTORY_MACHINES,
    MachineSpec,
    SensorSpec,
    get_machine_registry,
)

__all__ = [
    "DEFAULT_FACTORY_MACHINES",
    "EVENT_SCENARIOS",
    "FactorySimulatorEngine",
    "HealthAssessment",
    "MachineSpec",
    "SensorSpec",
    "calculate_machine_health",
    "classify_sensor_severity",
    "compute_fault_target_value",
    "get_machine_registry",
    "resolve_scenario_sensor",
]
