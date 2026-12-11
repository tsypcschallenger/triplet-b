"""POST /v1/actuator-calls: the City Brain's actuator calls, audited (audit/brain_calls.py) and forwarded to
the Twin. Always HTTP 200 with the Twin's reply shape ({status: ok|rejected, ...}) plus `audit`, like the Twin
itself answers; only a bad key is an HTTP error (when GUARDIAN_REQUIRE_BRAIN_KEY=1).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Header

from guardian.api import problem
from guardian.signing import keys_equal


def router(g: Any) -> APIRouter:
    r = APIRouter(tags=["brain"])

    @r.post("/v1/actuator-calls")
    async def actuator_call(call: Any = Body(...), x_api_key: str | None = Header(default=None)):
        if g.settings.require_brain_key and not keys_equal(x_api_key, g.settings.brain_api_key):
            raise problem(401, "auth_required", "missing or invalid X-API-Key")
        answer = await g.audit.handle(call)
        g.after_batch()
        return answer

    @r.get("/v1/actuator-calls")
    def recent_calls(limit: int = 100, x_api_key: str | None = Header(default=None)):
        if g.settings.require_brain_key and not keys_equal(x_api_key, g.settings.brain_api_key):
            raise problem(401, "auth_required", "missing or invalid X-API-Key")
        rows = [{k: v for k, v in e.items() if not k.startswith("_")} for e in g.audit.records]
        return {"calls": rows[-max(0, min(limit, 500)):][::-1]}

    return r
