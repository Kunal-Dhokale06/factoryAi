"""Synchronize OpenUSD prim attributes from backend state or CLI parameters."""

from __future__ import annotations

import argparse
import asyncio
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
    resolve_visual_state,
    update_openusd_machines,
)
from app.services.simulator.machine_configs import DEFAULT_FACTORY_MACHINES


async def sync_from_api(api_base: str) -> int:
    import httpx

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(f"{api_base.rstrip('/')}/digital-twin/machines")
        resp.raise_for_status()
        payload = resp.json()

    machines = [DigitalTwinMachineState.model_validate(item) for item in payload]
    scene_path, updated = update_openusd_machines(
        machines,
        scene_path=OMNIVERSE_SCENE_PATH,
        assets_path=OMNIVERSE_ASSETS_PATH,
    )
    print(
        json.dumps(
            {
                "synced_from": api_base,
                "machine_count": len(machines),
                "usd_stage_updated": updated,
                "scene_path": str(scene_path),
            },
            indent=2,
        )
    )
    return 0 if updated else 1


def update_single_machine(
    machine_id: str,
    health_status: str,
    operating_status: str,
    health_score: float,
) -> int:
    spec = next((m for m in DEFAULT_FACTORY_MACHINES if m.machine_id == machine_id), None)
    if spec is None:
        print(f"ERROR: Unknown machine_id '{machine_id}'", file=sys.stderr)
        return 1

    layout = MACHINE_LAYOUTS[machine_id]
    visual = resolve_visual_state(health_status, operating_status)
    machine = DigitalTwinMachineState(
        machine_id=spec.machine_id,
        name=spec.name,
        machine_type=spec.machine_type,
        line_id=spec.line_id,
        usd_prim_path=spec.usd_prim_path,
        twin_prim_path=layout.twin_prim_path,
        operating_status=operating_status,
        health_status=health_status,
        health_score=health_score,
        production_count=0,
        latest_readings={k: round(s.nominal_midpoint, 2) for k, s in spec.sensors.items()},
        sensor_config=spec.sensor_config_payload(),
        updated_at=datetime.now(timezone.utc),
        pose=MachineSpatialPose(
            position=list(layout.position),
            rotation_deg=[0.0, 0.0, 0.0],
            dimensions=list(layout.dimensions),
            safety_zone_radius=layout.safety_zone_radius,
            beacon_color_rgb=list(STATUS_BEACON_COLORS[visual]),
            visual_state=visual,
        ),
    )
    scene_path, updated = update_openusd_machines([machine])
    print(f"Updated {machine_id} ({visual}) in {scene_path}: ok={updated}")
    return 0 if updated else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Update FactoryMind OpenUSD stage state.")
    parser.add_argument("--api-base", default=None, help="Sync all machines from FastAPI URL")
    parser.add_argument("--machine-id", default="M-102", help="Machine ID for manual override")
    parser.add_argument("--health-status", default="warning", help="healthy|warning|critical|offline")
    parser.add_argument("--operating-status", default="warning", help="running|warning|critical|offline")
    parser.add_argument("--health-score", type=float, default=65.0)
    args = parser.parse_args()

    if args.api_base:
        return asyncio.run(sync_from_api(args.api_base))
    return update_single_machine(
        machine_id=args.machine_id,
        health_status=args.health_status,
        operating_status=args.operating_status,
        health_score=args.health_score,
    )


if __name__ == "__main__":
    raise SystemExit(main())
