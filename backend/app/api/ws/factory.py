"""WebSocket endpoint WS /ws/factory for live telemetry, status, and events."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.ws.manager import ws_manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websocket"])


@router.websocket("/ws/factory")
async def factory_websocket(websocket: WebSocket) -> None:
    """Stream live sensor readings, machine status changes, events, and simulation status."""
    await ws_manager.connect(websocket)
    try:
        simulator = getattr(websocket.app.state, "simulator", None)
        if simulator is not None:
            status_payload = await simulator.get_status()
            await websocket.send_json(
                {
                    "event_type": "simulation_status",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "data": simulator._serialize_status(status_payload),
                }
            )

        while True:
            # Keep connection alive and handle optional client pings cleanly
            message = await websocket.receive_text()
            if message.strip().lower() == "ping":
                await websocket.send_json(
                    {
                        "event_type": "pong",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                        "data": {},
                    }
                )
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception as exc:
        logger.warning("WebSocket connection error: %s", exc)
        await ws_manager.disconnect(websocket)
