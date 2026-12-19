"""OpenUSD factory scene generation, attribute mutation, and validation."""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.digital_twin.schemas import DigitalTwinMachineState, DigitalTwinSceneNode, TwinVisualState

_PXR_AVAILABLE = importlib.util.find_spec("pxr") is not None

if _PXR_AVAILABLE:
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux  # type: ignore[import-not-found]


_PROJECT_ROOT = Path(__file__).resolve().parents[3]
OMNIVERSE_DIR = _PROJECT_ROOT / "omniverse"
OMNIVERSE_ASSETS_PATH = OMNIVERSE_DIR / "assets" / "machine_assemblies.usda"
OMNIVERSE_SCENE_PATH = OMNIVERSE_DIR / "scenes" / "factory_main.usda"


@dataclass(frozen=True)
class MachineLayoutSpec:
    """Deterministic floor layout and OpenUSD prim mapping for a factory machine."""

    machine_id: str
    usd_name: str
    label: str
    machine_type: str
    position: Tuple[float, float, float]
    dimensions: Tuple[float, float, float]
    safety_zone_radius: float
    asset_prim_name: str

    @property
    def twin_prim_path(self) -> str:
        return f"/Factory/ProductionLine/{self.usd_name}"


MACHINE_LAYOUTS: Dict[str, MachineLayoutSpec] = {
    "M-101": MachineLayoutSpec(
        machine_id="M-101",
        usd_name="CNC_M101",
        label="CNC Cutting Machine",
        machine_type="cnc_cutting_machine",
        position=(-8.0, 0.0, 0.0),
        dimensions=(2.4, 2.2, 2.0),
        safety_zone_radius=2.1,
        asset_prim_name="CNCAssembly",
    ),
    "M-102": MachineLayoutSpec(
        machine_id="M-102",
        usd_name="HydraulicPress_M102",
        label="Hydraulic Press",
        machine_type="hydraulic_press",
        position=(-4.0, 0.0, 0.0),
        dimensions=(2.0, 2.9, 2.0),
        safety_zone_radius=2.1,
        asset_prim_name="HydraulicPressAssembly",
    ),
    "M-103": MachineLayoutSpec(
        machine_id="M-103",
        usd_name="RoboticArm_M103",
        label="Robotic Arm",
        machine_type="robotic_arm",
        position=(0.0, 0.0, 0.0),
        dimensions=(1.6, 2.4, 1.6),
        safety_zone_radius=2.3,
        asset_prim_name="RoboticArmAssembly",
    ),
    "M-104": MachineLayoutSpec(
        machine_id="M-104",
        usd_name="Conveyor_M104",
        label="Conveyor System",
        machine_type="conveyor_system",
        position=(4.2, 0.0, 0.0),
        dimensions=(3.2, 1.1, 1.4),
        safety_zone_radius=2.2,
        asset_prim_name="ConveyorAssembly",
    ),
    "M-105": MachineLayoutSpec(
        machine_id="M-105",
        usd_name="AssemblyMachine_M105",
        label="Assembly Machine",
        machine_type="assembly_machine",
        position=(8.4, 0.0, 0.0),
        dimensions=(2.4, 2.3, 2.0),
        safety_zone_radius=2.1,
        asset_prim_name="AssemblyStationAssembly",
    ),
}

STATUS_BEACON_COLORS: Dict[TwinVisualState, Tuple[float, float, float]] = {
    "healthy": (0.06, 0.72, 0.50),
    "warning": (0.96, 0.62, 0.04),
    "critical": (0.94, 0.27, 0.27),
    "offline": (0.39, 0.45, 0.55),
}


def get_openusd_info() -> Tuple[bool, Optional[str]]:
    """Return whether pxr.Usd is importable and its version string."""
    if not _PXR_AVAILABLE:
        return False, None
    ver = Usd.GetVersion()
    return True, ".".join(str(x) for x in ver)


def resolve_visual_state(health_status: str, operating_status: str) -> TwinVisualState:
    """Map backend machine health & operating state cleanly to visual state."""
    op = (operating_status or "").lower()
    hs = (health_status or "").lower()
    if op in ("offline", "breakdown") or hs == "offline":
        return "offline" if op == "offline" else "critical"
    if hs == "critical":
        return "critical"
    if hs == "warning" or op == "warning":
        return "warning"
    return "healthy"


def _set_cube_geometry(
    stage: "Usd.Stage",
    path: str,
    size_xyz: Tuple[float, float, float],
    translate_xyz: Tuple[float, float, float],
    color_rgb: Tuple[float, float, float],
) -> None:
    cube = UsdGeom.Cube.Define(stage, path)
    cube.CreateSizeAttr(1.0)
    xform = UsdGeom.Xformable(cube)
    xform.AddTranslateOp().Set(Gf.Vec3d(*translate_xyz))
    xform.AddScaleOp().Set(Gf.Vec3f(*size_xyz))
    cube.CreateDisplayColorAttr([Gf.Vec3f(*color_rgb)])


def build_reusable_assets_usda(assets_path: Path = OMNIVERSE_ASSETS_PATH) -> Path:
    """Generate reusable OpenUSD machine prototype definitions."""
    assets_path.parent.mkdir(parents=True, exist_ok=True)
    if not _PXR_AVAILABLE:
        raise RuntimeError("pxr (usd-core) is required to build OpenUSD asset files cleanly.")

    stage = Usd.Stage.CreateNew(str(assets_path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)

    root = UsdGeom.Xform.Define(stage, "/MachineAssets")
    stage.SetDefaultPrim(root.GetPrim())

    # 1. CNC Cutting Machine prototype
    cnc = UsdGeom.Xform.Define(stage, "/MachineAssets/CNCAssembly")
    _set_cube_geometry(stage, "/MachineAssets/CNCAssembly/Chassis", (2.4, 2.0, 1.8), (0.0, 1.0, 0.0), (0.16, 0.20, 0.26))
    _set_cube_geometry(stage, "/MachineAssets/CNCAssembly/SpindleHead", (0.7, 0.8, 0.7), (0.0, 1.5, 0.1), (0.28, 0.35, 0.44))

    # 2. Hydraulic Press prototype
    press = UsdGeom.Xform.Define(stage, "/MachineAssets/HydraulicPressAssembly")
    _set_cube_geometry(stage, "/MachineAssets/HydraulicPressAssembly/BaseBed", (2.0, 0.6, 1.8), (0.0, 0.3, 0.0), (0.18, 0.22, 0.28))
    _set_cube_geometry(stage, "/MachineAssets/HydraulicPressAssembly/UpperCrown", (1.8, 2.2, 1.5), (0.0, 1.7, 0.0), (0.22, 0.28, 0.36))

    # 3. Robotic Arm prototype
    arm = UsdGeom.Xform.Define(stage, "/MachineAssets/RoboticArmAssembly")
    _set_cube_geometry(stage, "/MachineAssets/RoboticArmAssembly/Pedestal", (1.2, 0.7, 1.2), (0.0, 0.35, 0.0), (0.17, 0.21, 0.27))
    _set_cube_geometry(stage, "/MachineAssets/RoboticArmAssembly/ShoulderLink", (0.45, 1.4, 0.45), (0.0, 1.4, 0.0), (0.85, 0.55, 0.12))

    # 4. Conveyor System prototype
    conv = UsdGeom.Xform.Define(stage, "/MachineAssets/ConveyorAssembly")
    _set_cube_geometry(stage, "/MachineAssets/ConveyorAssembly/BeltFrame", (3.2, 0.35, 1.2), (0.0, 0.85, 0.0), (0.15, 0.19, 0.25))
    _set_cube_geometry(stage, "/MachineAssets/ConveyorAssembly/Supports", (2.8, 0.7, 0.9), (0.0, 0.35, 0.0), (0.12, 0.15, 0.20))

    # 5. Assembly Station prototype
    asm = UsdGeom.Xform.Define(stage, "/MachineAssets/AssemblyStationAssembly")
    _set_cube_geometry(stage, "/MachineAssets/AssemblyStationAssembly/Workcell", (2.4, 1.8, 1.8), (0.0, 0.9, 0.0), (0.16, 0.22, 0.28))
    _set_cube_geometry(stage, "/MachineAssets/AssemblyStationAssembly/GantryHeader", (2.4, 0.4, 0.5), (0.0, 2.0, 0.0), (0.25, 0.33, 0.42))

    # Ensure prototypes don't require external file path when referenced cleanly
    _ = (cnc, press, arm, conv, asm)
    stage.GetRootLayer().Save()
    return assets_path


def _apply_machine_prim_state(
    stage: "Usd.Stage",
    prim: "Usd.Prim",
    beacon_prim: "Usd.Prim",
    machine: DigitalTwinMachineState,
) -> None:
    visual_state = resolve_visual_state(machine.health_status, machine.operating_status)
    beacon_rgb = STATUS_BEACON_COLORS[visual_state]

    prim.CreateAttribute("factorymind:machineId", Sdf.ValueTypeNames.String).Set(machine.machine_id)
    prim.CreateAttribute("factorymind:machineName", Sdf.ValueTypeNames.String).Set(machine.name)
    prim.CreateAttribute("factorymind:machineType", Sdf.ValueTypeNames.String).Set(machine.machine_type)
    prim.CreateAttribute("factorymind:backendPrimPath", Sdf.ValueTypeNames.String).Set(machine.usd_prim_path)
    prim.CreateAttribute("factorymind:operatingStatus", Sdf.ValueTypeNames.String).Set(machine.operating_status)
    prim.CreateAttribute("factorymind:healthStatus", Sdf.ValueTypeNames.String).Set(machine.health_status)
    prim.CreateAttribute("factorymind:healthScore", Sdf.ValueTypeNames.Float).Set(float(machine.health_score))
    prim.CreateAttribute("factorymind:productionCount", Sdf.ValueTypeNames.Int).Set(int(machine.production_count))
    prim.CreateAttribute("factorymind:visualState", Sdf.ValueTypeNames.String).Set(visual_state)
    prim.CreateAttribute("factorymind:activeAnomalyCount", Sdf.ValueTypeNames.Int).Set(
        len(machine.active_anomalies)
    )
    prim.CreateAttribute("factorymind:updatedAt", Sdf.ValueTypeNames.String).Set(
        machine.updated_at.isoformat()
    )

    for sensor_key, value in (machine.latest_readings or {}).items():
        attr_name = f"factorymind:sensor:{sensor_key}"
        prim.CreateAttribute(attr_name, Sdf.ValueTypeNames.Float).Set(float(value))

    if machine.latest_predictive:
        prim.CreateAttribute("factorymind:riskScore", Sdf.ValueTypeNames.Float).Set(
            float(machine.latest_predictive.failure_risk_score)
        )
        prim.CreateAttribute("factorymind:riskLevel", Sdf.ValueTypeNames.String).Set(
            machine.latest_predictive.risk_level
        )
    if machine.latest_workflow:
        prim.CreateAttribute("factorymind:workflowState", Sdf.ValueTypeNames.String).Set(
            machine.latest_workflow.current_state
        )

    beacon_geom = UsdGeom.Sphere(beacon_prim)
    beacon_geom.CreateDisplayColorAttr([Gf.Vec3f(*beacon_rgb)])


def ensure_openusd_scene(
    machines: List[DigitalTwinMachineState],
    scene_path: Path = OMNIVERSE_SCENE_PATH,
    assets_path: Path = OMNIVERSE_ASSETS_PATH,
) -> Tuple[Path, bool]:
    """Create or update the OpenUSD factory_main.usda scene and reusable assets."""
    if not _PXR_AVAILABLE:
        return scene_path, False

    build_reusable_assets_usda(assets_path)
    scene_path.parent.mkdir(parents=True, exist_ok=True)

    stage = Usd.Stage.CreateNew(str(scene_path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)

    factory_root = UsdGeom.Xform.Define(stage, "/Factory")
    stage.SetDefaultPrim(factory_root.GetPrim())

    # Environment
    UsdGeom.Xform.Define(stage, "/Factory/Environment")
    _set_cube_geometry(
        stage,
        "/Factory/Environment/ProductionFloor",
        (24.0, 0.2, 14.0),
        (0.0, -0.1, 0.0),
        (0.07, 0.09, 0.12),
    )
    light = UsdLux.DistantLight.Define(stage, "/Factory/Environment/KeyLight")
    light.CreateIntensityAttr(1500.0)
    light_xform = UsdGeom.Xformable(light)
    light_xform.AddRotateXYZOp().Set(Gf.Vec3f(-45.0, 35.0, 0.0))

    UsdGeom.Xform.Define(stage, "/Factory/ProductionLine")
    UsdGeom.Xform.Define(stage, "/Factory/SafetyZones")
    UsdGeom.Xform.Define(stage, "/Factory/MonitoringPoints")

    machine_by_id = {m.machine_id: m for m in machines}
    rel_assets = "../assets/machine_assemblies.usda"

    for machine_id, spec in MACHINE_LAYOUTS.items():
        machine_prim_xform = UsdGeom.Xform.Define(stage, spec.twin_prim_path)
        machine_prim_xform.AddTranslateOp().Set(Gf.Vec3d(*spec.position))
        machine_prim = machine_prim_xform.GetPrim()

        # Sub-prim referencing reusable asset geometry
        geom_prim = stage.DefinePrim(f"{spec.twin_prim_path}/Geometry")
        geom_prim.GetReferences().AddReference(rel_assets, f"/MachineAssets/{spec.asset_prim_name}")

        # Status beacon sphere above machine
        beacon = UsdGeom.Sphere.Define(stage, f"{spec.twin_prim_path}/StatusBeacon")
        beacon.CreateRadiusAttr(0.22)
        UsdGeom.Xformable(beacon).AddTranslateOp().Set(
            Gf.Vec3d(0.0, spec.dimensions[1] + 0.45, 0.0)
        )

        # Safety Zone ring/pad
        zone = UsdGeom.Cylinder.Define(stage, f"/Factory/SafetyZones/Zone_{spec.machine_id.replace('-', '')}")
        zone.CreateRadiusAttr(spec.safety_zone_radius)
        zone.CreateHeightAttr(0.02)
        UsdGeom.Xformable(zone).AddTranslateOp().Set(
            Gf.Vec3d(spec.position[0], 0.01, spec.position[2])
        )
        UsdGeom.Xformable(zone).AddRotateXOp().Set(90.0)
        zone.CreateDisplayColorAttr([Gf.Vec3f(0.08, 0.35, 0.45)])

        # Monitoring Point marker
        sensor_pt = UsdGeom.Sphere.Define(
            stage, f"/Factory/MonitoringPoints/SensorNode_{spec.machine_id.replace('-', '')}"
        )
        sensor_pt.CreateRadiusAttr(0.12)
        UsdGeom.Xformable(sensor_pt).AddTranslateOp().Set(
            Gf.Vec3d(spec.position[0], 0.4, spec.position[2] + (spec.dimensions[2] / 2.0) + 0.35)
        )
        sensor_pt.CreateDisplayColorAttr([Gf.Vec3f(0.13, 0.83, 0.93)])

        if machine_id in machine_by_id:
            _apply_machine_prim_state(stage, machine_prim, beacon.GetPrim(), machine_by_id[machine_id])

    stage.GetRootLayer().Save()
    return scene_path, True


def update_openusd_machines(
    machines: List[DigitalTwinMachineState],
    scene_path: Path = OMNIVERSE_SCENE_PATH,
    assets_path: Path = OMNIVERSE_ASSETS_PATH,
) -> Tuple[Path, bool]:
    """Update existing OpenUSD stage attributes in-place, creating stage if missing."""
    if not _PXR_AVAILABLE:
        return scene_path, False

    if not scene_path.exists():
        return ensure_openusd_scene(machines, scene_path=scene_path, assets_path=assets_path)

    stage = Usd.Stage.Open(str(scene_path))
    if stage is None:
        return ensure_openusd_scene(machines, scene_path=scene_path, assets_path=assets_path)

    for machine in machines:
        spec = MACHINE_LAYOUTS.get(machine.machine_id)
        if spec is None:
            continue
        prim = stage.GetPrimAtPath(spec.twin_prim_path)
        beacon_prim = stage.GetPrimAtPath(f"{spec.twin_prim_path}/StatusBeacon")
        if not prim.IsValid() or not beacon_prim.IsValid():
            return ensure_openusd_scene(machines, scene_path=scene_path, assets_path=assets_path)
        _apply_machine_prim_state(stage, prim, beacon_prim, machine)

    stage.GetRootLayer().Save()
    return scene_path, True


def validate_openusd_scene(scene_path: Path = OMNIVERSE_SCENE_PATH) -> Dict[str, Any]:
    """Validate OpenUSD stage structure, defaultPrim, and all 5 machine prims."""
    if not scene_path.exists():
        return {
            "valid": False,
            "reason": f"Scene file does not exist: {scene_path}",
            "prim_count": 0,
            "machines_present": [],
        }
    if not _PXR_AVAILABLE:
        return {
            "valid": False,
            "reason": "pxr (usd-core) not installed",
            "prim_count": 0,
            "machines_present": [],
        }

    stage = Usd.Stage.Open(str(scene_path))
    if stage is None:
        return {
            "valid": False,
            "reason": "Failed to open stage with pxr.Usd.Stage.Open",
            "prim_count": 0,
            "machines_present": [],
        }

    required_groups = [
        "/Factory",
        "/Factory/Environment",
        "/Factory/ProductionLine",
        "/Factory/SafetyZones",
        "/Factory/MonitoringPoints",
    ]
    missing_groups = [p for p in required_groups if not stage.GetPrimAtPath(p).IsValid()]

    machines_present: List[str] = []
    for machine_id, spec in MACHINE_LAYOUTS.items():
        prim = stage.GetPrimAtPath(spec.twin_prim_path)
        if prim.IsValid():
            machines_present.append(machine_id)

    all_prims = list(stage.Traverse())
    return {
        "valid": len(missing_groups) == 0 and len(machines_present) == len(MACHINE_LAYOUTS),
        "default_prim": stage.GetDefaultPrim().GetName() if stage.GetDefaultPrim() else None,
        "up_axis": UsdGeom.GetStageUpAxis(stage),
        "meters_per_unit": UsdGeom.GetStageMetersPerUnit(stage),
        "prim_count": len(all_prims),
        "missing_groups": missing_groups,
        "machines_present": machines_present,
    }


def build_scene_hierarchy_model(machines: List[DigitalTwinMachineState]) -> DigitalTwinSceneNode:
    """Build JSON-serializable OpenUSD scene hierarchy for REST /api/digital-twin/scene."""
    machine_children: List[DigitalTwinSceneNode] = []
    safety_children: List[DigitalTwinSceneNode] = []
    monitoring_children: List[DigitalTwinSceneNode] = []

    for m in machines:
        spec = MACHINE_LAYOUTS.get(m.machine_id)
        twin_path = spec.twin_prim_path if spec else m.twin_prim_path
        machine_children.append(
            DigitalTwinSceneNode(
                path=twin_path,
                name=twin_path.rsplit("/", 1)[-1],
                prim_type="Xform",
                attributes={
                    "factorymind:machineId": m.machine_id,
                    "factorymind:machineType": m.machine_type,
                    "factorymind:backendPrimPath": m.usd_prim_path,
                    "factorymind:operatingStatus": m.operating_status,
                    "factorymind:healthStatus": m.health_status,
                    "factorymind:healthScore": m.health_score,
                    "factorymind:visualState": m.pose.visual_state,
                    "factorymind:sensors": m.latest_readings,
                },
                children=[
                    DigitalTwinSceneNode(
                        path=f"{twin_path}/Geometry",
                        name="Geometry",
                        prim_type="Reference",
                        attributes={"asset": spec.asset_prim_name if spec else m.machine_type},
                    ),
                    DigitalTwinSceneNode(
                        path=f"{twin_path}/StatusBeacon",
                        name="StatusBeacon",
                        prim_type="Sphere",
                        attributes={"displayColor": m.pose.beacon_color_rgb},
                    ),
                ],
            )
        )
        short_id = m.machine_id.replace("-", "")
        safety_children.append(
            DigitalTwinSceneNode(
                path=f"/Factory/SafetyZones/Zone_{short_id}",
                name=f"Zone_{short_id}",
                prim_type="Cylinder",
                attributes={"radius": m.pose.safety_zone_radius, "machine_id": m.machine_id},
            )
        )
        monitoring_children.append(
            DigitalTwinSceneNode(
                path=f"/Factory/MonitoringPoints/SensorNode_{short_id}",
                name=f"SensorNode_{short_id}",
                prim_type="Sphere",
                attributes={"machine_id": m.machine_id, "sensors": list(m.latest_readings.keys())},
            )
        )

    return DigitalTwinSceneNode(
        path="/Factory",
        name="Factory",
        prim_type="Xform",
        attributes={"upAxis": "Y", "metersPerUnit": 1.0},
        children=[
            DigitalTwinSceneNode(
                path="/Factory/Environment",
                name="Environment",
                prim_type="Xform",
                children=[
                    DigitalTwinSceneNode(
                        path="/Factory/Environment/ProductionFloor",
                        name="ProductionFloor",
                        prim_type="Cube",
                        attributes={"size_m": [24.0, 0.2, 14.0]},
                    ),
                    DigitalTwinSceneNode(
                        path="/Factory/Environment/KeyLight",
                        name="KeyLight",
                        prim_type="DistantLight",
                        attributes={"intensity": 1500.0},
                    ),
                ],
            ),
            DigitalTwinSceneNode(
                path="/Factory/ProductionLine",
                name="ProductionLine",
                prim_type="Xform",
                children=machine_children,
            ),
            DigitalTwinSceneNode(
                path="/Factory/SafetyZones",
                name="SafetyZones",
                prim_type="Xform",
                children=safety_children,
            ),
            DigitalTwinSceneNode(
                path="/Factory/MonitoringPoints",
                name="MonitoringPoints",
                prim_type="Xform",
                children=monitoring_children,
            ),
        ],
    )
