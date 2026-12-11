"""GET /health (no auth, for Docker and partners) and GET /events (the latest log events, the fallback the
mock Guardian offers to a timeline that does not use the WebSocket)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter


def router(g: Any) -> APIRouter:
    r = APIRouter(tags=["health"])

    @r.get("/health")
    def health():
        return {"status": "ok", "layer": "guardian", "contract_version": g.registry.contract_version,
                "topology": g.topology.source, "twin_reachable": g.containment.twin_up, "threat": g.threat.level,
                "readings": g.stats["readings"], "untrusted": g.stats["untrusted"], "timeline_clients": g.bus.client_count}

    @r.get("/events")
    def events(limit: int = 200):
        return {"events": g.log.recent(max(0, min(limit, 2000)))}

    return r
