"""Generate and validate the FactoryMind AI OpenUSD factory scene.

Works with standard Python OpenUSD (`usd-core`) on non-RTX machines and produces
NVIDIA Omniverse USD Composer-compatible `.usda` stages under `omniverse/`.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_BACKEND = _ROOT / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.digital_twin.schemas import DigitalTwinMachineState, MachineSpatialPose
from app.digital_twin.usd_scene import (
    MACHINE_LAYOUTS,
    OMNIVERSE_ASSETS_PATH,
    OMNIVERSE_SCENE_PATH,
    STATUS_BEACON_COLORS,
    ensure_openusd_scene,
    get_openusd_info,
    validate_openusd_scene,
)
from app.services.simulator.machine_configs import DEFAULT_FACTORY_MACHINES


def _default_machine_states() -> list[DigitalTwinMachineState]:
    now = datetime.now(timezone.utc)
    items: list[DigitalTwinMachineState] = []
    for spec in DEFAULT_FACTORY_MACHINES:
        layout = MACHINE_LAYOUTS[spec.machine_id]
        nominal = {k: round(s.nominal_midpoint, 2) for k, s in spec.sensors.items()}
        items.append(
            DigitalTwinMachineState(
                machine_id=spec.machine_id,
                name=spec.name,
                machine_type=spec.machine_type,
                line_id=spec.line_id,
                usd_prim_path=spec.usd_prim_path,
                twin_prim_path=layout.twin_prim_path,
                operating_status="running",
                health_status="healthy",
                health_score=100.0,
                production_count=0,
                latest_readings=nominal,
                sensor_config=spec.sensor_config_payload(),
                updated_at=now,
                pose=MachineSpatialPose(
                    position=list(layout.position),
                    rotation_deg=[0.0, 0.0, 0.0],
                    dimensions=list(layout.dimensions),
                    safety_zone_radius=layout.safety_zone_radius,
                    beacon_color_rgb=list(STATUS_BEACON_COLORS["healthy"]),
                    visual_state="healthy",
                ),
            )
        )
    return items


def main() -> int:
    pxr_ok, pxr_ver = get_openusd_info()
    if not pxr_ok:
        print(
            "ERROR: 'usd-core' (pxr) is not installed. Run: python -m pip install usd-core",
            file=sys.stderr,
        )
        return 1

    machines = _default_machine_states()
    scene_path, updated = ensure_openusd_scene(
        machines,
        scene_path=OMNIVERSE_SCENE_PATH,
        assets_path=OMNIVERSE_ASSETS_PATH,
    )
    validation = validate_openusd_scene(scene_path)
    print(
        json.dumps(
            {
                "openusd_version": pxr_ver,
                "assets_path": str(OMNIVERSE_ASSETS_PATH),
                "scene_path": str(scene_path),
                "updated": updated,
                "validation": validation,
            },
            indent=2,
        )
    )
    return 0 if validation.get("valid") else 1


if __name__ == "__main__":
    raise SystemExit(main())
