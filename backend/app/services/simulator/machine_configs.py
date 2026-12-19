"""Extensible declarative factory configuration for machines and sensors."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class SensorSpec:
    """Normal operating ranges, warning/critical limits, and noise dynamics for a sensor."""

    name: str
    unit: str
    normal_min: float
    normal_max: float
    warning_high: Optional[float] = None
    critical_high: Optional[float] = None
    warning_low: Optional[float] = None
    critical_low: Optional[float] = None
    hard_min: float = 0.0
    hard_max: float = 10000.0
    noise_std: float = 0.5
    cycle_amplitude: float = 1.0

    @property
    def nominal_midpoint(self) -> float:
        return (self.normal_min + self.normal_max) / 2.0

    def to_config_dict(self) -> dict:
        return {
            "unit": self.unit,
            "normal_min": self.normal_min,
            "normal_max": self.normal_max,
            "warning_low": self.warning_low,
            "critical_low": self.critical_low,
            "warning_high": self.warning_high,
            "critical_high": self.critical_high,
            "hard_min": self.hard_min,
            "hard_max": self.hard_max,
        }


@dataclass(frozen=True)
class MachineSpec:
    """Factory machine definition supporting arbitrary sensor combinations."""

    machine_id: str
    name: str
    machine_type: str
    line_id: str
    usd_prim_path: str
    cycle_increment_prob: float
    sensors: Dict[str, SensorSpec]

    def sensor_config_payload(self) -> Dict[str, dict]:
        return {name: spec.to_config_dict() for name, spec in self.sensors.items()}


DEFAULT_FACTORY_MACHINES: List[MachineSpec] = [
    MachineSpec(
        machine_id="M-101",
        name="CNC Cutting Machine",
        machine_type="cnc_cutting_machine",
        line_id="LINE-A",
        usd_prim_path="/Factory/Lines/LINE_A/M_101",
        cycle_increment_prob=0.85,
        sensors={
            "temperature": SensorSpec(
                name="temperature",
                unit="C",
                normal_min=45.0,
                normal_max=75.0,
                warning_high=82.0,
                critical_high=92.0,
                hard_min=15.0,
                hard_max=150.0,
                noise_std=0.6,
                cycle_amplitude=4.5,
            ),
            "vibration": SensorSpec(
                name="vibration",
                unit="mm/s",
                normal_min=0.8,
                normal_max=3.5,
                warning_high=5.2,
                critical_high=7.8,
                hard_min=0.0,
                hard_max=30.0,
                noise_std=0.18,
                cycle_amplitude=0.45,
            ),
            "rpm": SensorSpec(
                name="rpm",
                unit="RPM",
                normal_min=2800.0,
                normal_max=4500.0,
                warning_high=4900.0,
                critical_high=5400.0,
                warning_low=2200.0,
                critical_low=1500.0,
                hard_min=0.0,
                hard_max=8000.0,
                noise_std=35.0,
                cycle_amplitude=220.0,
            ),
        },
    ),
    MachineSpec(
        machine_id="M-102",
        name="Hydraulic Press",
        machine_type="hydraulic_press",
        line_id="LINE-A",
        usd_prim_path="/Factory/Lines/LINE_A/M_102",
        cycle_increment_prob=0.75,
        sensors={
            "temperature": SensorSpec(
                name="temperature",
                unit="C",
                normal_min=40.0,
                normal_max=68.0,
                warning_high=76.0,
                critical_high=88.0,
                hard_min=15.0,
                hard_max=150.0,
                noise_std=0.5,
                cycle_amplitude=3.5,
            ),
            "hydraulic_pressure": SensorSpec(
                name="hydraulic_pressure",
                unit="bar",
                normal_min=160.0,
                normal_max=210.0,
                warning_low=135.0,
                critical_low=110.0,
                warning_high=225.0,
                critical_high=245.0,
                hard_min=0.0,
                hard_max=320.0,
                noise_std=2.2,
                cycle_amplitude=8.0,
            ),
            "vibration": SensorSpec(
                name="vibration",
                unit="mm/s",
                normal_min=0.6,
                normal_max=3.0,
                warning_high=4.8,
                critical_high=7.2,
                hard_min=0.0,
                hard_max=30.0,
                noise_std=0.15,
                cycle_amplitude=0.4,
            ),
        },
    ),
    MachineSpec(
        machine_id="M-103",
        name="Robotic Arm",
        machine_type="robotic_arm",
        line_id="LINE-A",
        usd_prim_path="/Factory/Lines/LINE_A/M_103",
        cycle_increment_prob=0.9,
        sensors={
            "temperature": SensorSpec(
                name="temperature",
                unit="C",
                normal_min=35.0,
                normal_max=62.0,
                warning_high=72.0,
                critical_high=84.0,
                hard_min=15.0,
                hard_max=140.0,
                noise_std=0.45,
                cycle_amplitude=3.0,
            ),
            "motor_load": SensorSpec(
                name="motor_load",
                unit="%",
                normal_min=30.0,
                normal_max=75.0,
                warning_high=84.0,
                critical_high=94.0,
                hard_min=0.0,
                hard_max=120.0,
                noise_std=1.8,
                cycle_amplitude=7.5,
            ),
            "vibration": SensorSpec(
                name="vibration",
                unit="mm/s",
                normal_min=0.3,
                normal_max=2.0,
                warning_high=3.5,
                critical_high=5.5,
                hard_min=0.0,
                hard_max=25.0,
                noise_std=0.12,
                cycle_amplitude=0.25,
            ),
        },
    ),
    MachineSpec(
        machine_id="M-104",
        name="Conveyor System",
        machine_type="conveyor_system",
        line_id="LINE-A",
        usd_prim_path="/Factory/Lines/LINE_A/M_104",
        cycle_increment_prob=0.95,
        sensors={
            "motor_temperature": SensorSpec(
                name="motor_temperature",
                unit="C",
                normal_min=38.0,
                normal_max=65.0,
                warning_high=75.0,
                critical_high=87.0,
                hard_min=15.0,
                hard_max=140.0,
                noise_std=0.45,
                cycle_amplitude=3.0,
            ),
            "conveyor_speed": SensorSpec(
                name="conveyor_speed",
                unit="m/min",
                normal_min=18.0,
                normal_max=26.0,
                warning_low=14.0,
                critical_low=10.0,
                warning_high=30.0,
                critical_high=35.0,
                hard_min=0.0,
                hard_max=60.0,
                noise_std=0.35,
                cycle_amplitude=1.2,
            ),
            "vibration": SensorSpec(
                name="vibration",
                unit="mm/s",
                normal_min=0.5,
                normal_max=2.5,
                warning_high=4.3,
                critical_high=6.8,
                hard_min=0.0,
                hard_max=25.0,
                noise_std=0.14,
                cycle_amplitude=0.35,
            ),
        },
    ),
    MachineSpec(
        machine_id="M-105",
        name="Assembly Machine",
        machine_type="assembly_machine",
        line_id="LINE-A",
        usd_prim_path="/Factory/Lines/LINE_A/M_105",
        cycle_increment_prob=0.8,
        sensors={
            "temperature": SensorSpec(
                name="temperature",
                unit="C",
                normal_min=36.0,
                normal_max=64.0,
                warning_high=74.0,
                critical_high=86.0,
                hard_min=15.0,
                hard_max=140.0,
                noise_std=0.45,
                cycle_amplitude=3.2,
            ),
            "vibration": SensorSpec(
                name="vibration",
                unit="mm/s",
                normal_min=0.4,
                normal_max=2.4,
                warning_high=4.1,
                critical_high=6.4,
                hard_min=0.0,
                hard_max=25.0,
                noise_std=0.14,
                cycle_amplitude=0.3,
            ),
            "motor_load": SensorSpec(
                name="motor_load",
                unit="%",
                normal_min=25.0,
                normal_max=70.0,
                warning_high=82.0,
                critical_high=92.0,
                hard_min=0.0,
                hard_max=120.0,
                noise_std=1.6,
                cycle_amplitude=6.5,
            ),
        },
    ),
]


def get_machine_registry(
    machines: Optional[List[MachineSpec]] = None,
) -> Dict[str, MachineSpec]:
    """Return dictionary mapping machine_id -> MachineSpec."""
    items = machines if machines is not None else DEFAULT_FACTORY_MACHINES
    return {m.machine_id: m for m in items}
