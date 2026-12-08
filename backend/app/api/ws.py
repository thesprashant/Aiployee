"""WebSocket connection hub for live run telemetry streaming."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.app.db.models import utc_now_iso

ws_router = APIRouter()


class RunWebSocketHub:
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)

    async def connect(self, run_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[run_id].add(websocket)

    def disconnect(self, run_id: str, websocket: WebSocket) -> None:
        self._connections[run_id].discard(websocket)

    async def broadcast(self, run_id: str, event: str, payload: dict[str, Any]) -> None:
        conns = list(self._connections.get(run_id, ()))
        if not conns:
            return
        message = {
            "event": event,
            "run_id": run_id,
            "timestamp": utc_now_iso(),
            "payload": payload,
        }
        dead: list[WebSocket] = []
        for ws in conns:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._connections[run_id].discard(ws)


ws_hub = RunWebSocketHub()


@ws_router.websocket("/ws/runs/{run_id}")
async def run_websocket_endpoint(websocket: WebSocket, run_id: str) -> None:
    await ws_hub.connect(run_id, websocket)
    try:
        while True:
            # Keep socket alive; client may send ping text
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_hub.disconnect(run_id, websocket)
    except Exception:
        ws_hub.disconnect(run_id, websocket)
