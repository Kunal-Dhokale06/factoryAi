"""WebSocket broadcast helpers for Digital Twin state synchronization."""

from __future__ import annotations

from typing import List

from app.api.ws.manager import FactoryWebSocketManager
from app.digital_twin.schemas import DigitalTwinMachineState


async def broadcast_twin_sync(
    ws_manager: FactoryWebSocketManager,
    machines: List[DigitalTwinMachineState],
    usd_stage_updated: bool,
) -> None:
    """Broadcast synchronized digital twin snapshot across /ws/factory clients."""
    await ws_manager.broadcast(
        "digital_twin_sync",
        {
            "synced_count": len(machines),
            "usd_stage_updated": usd_stage_updated,
            "machines": [m.model_dump(mode="json") for m in machines],
        },
    )
