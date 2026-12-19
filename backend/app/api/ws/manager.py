"""Thread/async-safe WebSocket connection manager for real-time factory broadcasts."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Set

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class FactoryWebSocketManager:
    """Manages active WebSocket clients for WS /ws/factory."""

    def __init__(self) -> None:
        self._connections: Set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)
        logger.info("WebSocket client connected. active_clients=%d", len(self._connections))

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(websocket)
        logger.info("WebSocket client disconnected. active_clients=%d", len(self._connections))

    @property
    def client_count(self) -> int:
        return len(self._connections)

    async def broadcast(self, event_type: str, data: Dict[str, Any]) -> None:
        """Broadcast a typed JSON event envelope safely to all connected clients."""
        async with self._lock:
            clients = list(self._connections)

        if not clients:
            return

        envelope = {
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }

        stale: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_json(envelope)
            except Exception as exc:
                logger.debug("Removing unreachable WebSocket client: %s", exc)
                stale.append(ws)

        if stale:
            async with self._lock:
                for ws in stale:
                    self._connections.discard(ws)


ws_manager = FactoryWebSocketManager()
