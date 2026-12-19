"""Service layer coordinating OpenUSD factory generation, sync, and telemetry state."""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.ws.manager import FactoryWebSocketManager
from app.core.exceptions import NotFoundError
from app.digital_twin.machine_sync import build_twin_machines_state
from app.digital_twin.schemas import (
    DigitalTwinMachineState,
    DigitalTwinSceneResponse,
    DigitalTwinStatusResponse,
    DigitalTwinSyncResponse,
)
from app.digital_twin.twin_events import broadcast_twin_sync
from app.digital_twin.usd_scene import (
    OMNIVERSE_ASSETS_PATH,
    OMNIVERSE_SCENE_PATH,
    build_scene_hierarchy_model,
    ensure_openusd_scene,
    get_openusd_info,
    update_openusd_machines,
    validate_openusd_scene,
)


class DigitalTwinService:
    """Coordinates OpenUSD stage management and PostgreSQL digital twin state queries."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        ws_manager: FactoryWebSocketManager,
        scene_path: Path = OMNIVERSE_SCENE_PATH,
        assets_path: Path = OMNIVERSE_ASSETS_PATH,
    ) -> None:
        self._session_factory = session_factory
        self._ws_manager = ws_manager
        self._scene_path = scene_path
        self._assets_path = assets_path
        self._last_sync_at: Optional[datetime] = None

    async def initialize(self) -> None:
        """Ensure initial OpenUSD stage exists and reflects DB machines."""
        async with self._session_factory() as session:
            machines = await build_twin_machines_state(session)
        pxr_ok, _ = get_openusd_info()
        if pxr_ok and machines:
            ensure_openusd_scene(
                machines,
                scene_path=self._scene_path,
                assets_path=self._assets_path,
            )
            self._last_sync_at = datetime.now(timezone.utc)

    async def get_machines(self) -> list[DigitalTwinMachineState]:
        async with self._session_factory() as session:
            return await build_twin_machines_state(session)

    async def get_machine(self, machine_id: str) -> DigitalTwinMachineState:
        async with self._session_factory() as session:
            items = await build_twin_machines_state(session, machine_id=machine_id)
        if not items:
            raise NotFoundError(
                "MACHINE_NOT_FOUND",
                f"Machine '{machine_id}' not found in digital twin.",
                {"machine_id": machine_id},
            )
        return items[0]

    async def get_scene(self) -> DigitalTwinSceneResponse:
        machines = await self.get_machines()
        pxr_ok, pxr_ver = get_openusd_info()
        root_node = build_scene_hierarchy_model(machines)
        return DigitalTwinSceneResponse(
            stage_path=str(self._scene_path),
            assets_path=str(self._assets_path),
            openusd_available=pxr_ok,
            openusd_version=pxr_ver,
            up_axis="Y",
            meters_per_unit=1.0,
            root_node=root_node,
            machines=machines,
            generated_at=datetime.now(timezone.utc),
        )

    async def get_status(self) -> DigitalTwinStatusResponse:
        pxr_ok, pxr_ver = get_openusd_info()
        omni_kit_installed = importlib.util.find_spec("omni") is not None
        isaac_installed = importlib.util.find_spec("isaacsim") is not None
        machines = await self.get_machines()
        validation = validate_openusd_scene(self._scene_path)

        return DigitalTwinStatusResponse(
            status="ready" if validation.get("valid") else "degraded",
            hardware_profile="browser_webgl_integrated_gpu_compatible",
            rendering_mode="hybrid_openusd_plus_react_three_fiber",
            openusd_pxr_available=pxr_ok,
            openusd_version=pxr_ver,
            omniverse_kit_installed=omni_kit_installed,
            isaac_sim_installed=isaac_installed,
            scene_file_exists=self._scene_path.exists(),
            assets_file_exists=self._assets_path.exists(),
            scene_valid=bool(validation.get("valid", False)),
            scene_path=str(self._scene_path),
            assets_path=str(self._assets_path),
            synced_machine_count=len(machines),
            last_sync_at=self._last_sync_at,
            active_ws_clients=self._ws_manager.client_count,
            capabilities={
                "openusd_generation": pxr_ok,
                "browser_webgl_3d": True,
                "websocket_realtime_sync": True,
                "omniverse_nucleus_live": False,
                "isaac_sim_physics": False,
            },
        )

    async def sync_to_usd(self, broadcast: bool = True) -> DigitalTwinSyncResponse:
        machines = await self.get_machines()
        _, usd_updated = update_openusd_machines(
            machines,
            scene_path=self._scene_path,
            assets_path=self._assets_path,
        )
        now = datetime.now(timezone.utc)
        self._last_sync_at = now
        if broadcast:
            await broadcast_twin_sync(
                self._ws_manager,
                machines=machines,
                usd_stage_updated=usd_updated,
            )
        return DigitalTwinSyncResponse(
            synced_count=len(machines),
            usd_stage_updated=usd_updated,
            openusd_pxr_used=usd_updated,
            stage_path=str(self._scene_path),
            synced_at=now,
            machines=machines,
        )
