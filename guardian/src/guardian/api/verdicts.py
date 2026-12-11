"""Verdict lookups. POST /v1/verdicts/request {sensor_id, sequence_no|null} answers from memory in
milliseconds: the stored verdict, or `unknown` with reason `no_verdict` (the Brain asks again).
X-API-Key: BRAIN_API_KEY is enforced only with GUARDIAN_REQUIRE_BRAIN_KEY=1 (the mock Brain sends none).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header

from guardian.api import problem
from guardian.models import VerdictRequest
from guardian.signing import keys_equal


def router(g: Any) -> APIRouter:
    r = APIRouter(tags=["verdicts"])

    def brain_auth(key: str | None) -> None:
        if g.settings.require_brain_key and not keys_equal(key, g.settings.brain_api_key):
            raise problem(401, "auth_required", "missing or invalid X-API-Key")

    # async on purpose: answered from memory on the event loop, no thread hop (the Brain's deadline is tight)
    @r.post("/v1/verdicts/request")
    async def request_verdict(req: VerdictRequest, x_api_key: str | None = Header(default=None)):
        brain_auth(x_api_key)
        return g.verdict_for(req.sensor_id, req.sequence_no)

    @r.get("/v1/verdicts/{verdict_id}")
    async def get_verdict(verdict_id: str, x_api_key: str | None = Header(default=None)):
        brain_auth(x_api_key)
        found = g.verdicts_by_id.get(verdict_id)
        if found is None:
            raise problem(404, "not_found", f"no verdict {verdict_id[:40]}")
        return found

    @r.get("/verdicts")
    def verdicts(limit: int = 50):
        return {"verdicts": list(g.verdict_log)[-max(0, min(limit, 500)):]}

    return r
