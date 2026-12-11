"""WS /v1/ws/timeline: every Guardian event, live, no history, to whoever connects with
`X-API-Key: TWIN_API_KEY` (closed with 1008 policy violation otherwise). Each client reads from its own
bounded queue (bus.py); a client that cannot keep up is dropped instead of slowing the pipeline.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from guardian.signing import keys_equal


def router(g: Any) -> APIRouter:
    r = APIRouter(tags=["timeline"])

    @r.websocket("/v1/ws/timeline")
    async def timeline(ws: WebSocket):
        if not keys_equal(ws.headers.get("x-api-key"), g.settings.twin_api_key):
            await ws.close(code=1008, reason="missing or invalid X-API-Key")
            return
        await ws.accept()
        queue = g.bus.subscribe()
        g.log.emit("timeline_client", f"timeline client connected ({g.bus.client_count} now)")
        try:
            while True:
                message = await queue.get()
                if message is None:       # dropped by the bus: too slow
                    await ws.close(code=1013, reason="too slow, reconnect")
                    return
                await ws.send_json(message)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            g.bus.unsubscribe(queue)

    return r
