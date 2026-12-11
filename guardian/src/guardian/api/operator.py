"""The operator API (`X-Operator-Key: OPS_API_KEY`), the same routes the mock Guardian's console uses plus the
threat level and the audit trail: identity, readings, sensors, overrule trust, containment actions.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header

from guardian.api import problem
from guardian.models import CONTAINMENT_ACTIONS, DeviceRequest, TrustRequest
from guardian.signing import keys_equal
from guardian.twin_client import TwinUnreachable


def router(g: Any) -> APIRouter:
    r = APIRouter(prefix="/api", tags=["operator"])

    def op(key: str | None) -> None:
        if not keys_equal(key, g.settings.ops_api_key):
            raise problem(401, "auth_required", "missing or invalid X-Operator-Key")

    @r.get("/identity")
    def identity(x_operator_key: str | None = Header(default=None)):
        op(x_operator_key)
        return {"layer": "guardian", "team": "NexaGuard", "contract_version": g.registry.contract_version,
                "twin_url": g.settings.twin_url, "topology": g.topology.source, "types": sorted(g.registry.types)}

    @r.get("/readings")
    def readings(limit: int = 50, x_operator_key: str | None = Header(default=None)):
        op(x_operator_key)
        return {"items": list(g.recent)[-max(0, min(limit, 300)):][::-1]}

    @r.get("/sensors")
    async def sensors(x_operator_key: str | None = Header(default=None)):
        op(x_operator_key)
        try:
            twin_view = await g.twin.quarantine()
        except TwinUnreachable:
            twin_view = None
        return {"sensors": g.sensors_view(twin_view)}

    @r.post("/sensors/{sensor_id}/trust")
    def set_trust(sensor_id: str, req: TrustRequest, x_operator_key: str | None = Header(default=None)):
        op(x_operator_key)
        return g.overrule(sensor_id[:128], req.trust, req.reason)

    @r.post("/sensors/{sensor_id}/actions")
    async def action(sensor_id: str, req: DeviceRequest, x_operator_key: str | None = Header(default=None)):
        op(x_operator_key)
        if req.action not in CONTAINMENT_ACTIONS:
            raise problem(422, "unknown_action", f"one of {list(CONTAINMENT_ACTIONS)}")
        sid = sensor_id[:128]
        if req.action == "clear_quarantine":
            changed = g.containment.release(sid, f"operator: {req.reason}", manual=True)
        else:
            changed = g.containment.contain(sid, req.action, f"operator: {req.reason}", manual=True)
        delivered = await g.containment.flush()
        g.after_batch()
        return {"sensor_id": sid, "action": req.action, "changed": changed, "delivered": delivered,
                "queued": len(g.containment.queue), "contained": g.containment.contained.get(sid)}

    @r.get("/threat")
    def threat(x_operator_key: str | None = Header(default=None)):
        op(x_operator_key)
        g.threat.evaluate(g.clock(), len(g.containment.contained))
        return {**g.threat.last, "contained_devices": g.containment.contained}

    @r.get("/metrics")
    def metrics(x_operator_key: str | None = Header(default=None)):
        """Detection quality: false positive rate, detection rate, time to detect, time to contain (trust/metrics.py)."""
        op(x_operator_key)
        return g.metrics.summary()

    @r.post("/metrics/reset")
    def metrics_reset(x_operator_key: str | None = Header(default=None)):
        op(x_operator_key)
        g.metrics.reset()
        g.log.emit("metrics_reset", "operator: detection-quality figures reset", audit=True)
        return g.metrics.summary()

    @r.get("/audit")
    def audit(limit: int = 100, x_operator_key: str | None = Header(default=None)):
        op(x_operator_key)
        return {"events": g.log.audit_trail(max(0, min(limit, 1000)))}

    return r
