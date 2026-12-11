"""POST /v1/readings: the Twin pushes one envelope or a list (at most GUARDIAN max_batch, 1000), with
`X-API-Key: TWIN_API_KEY`. The answer is aligned with the input: {"results": [{"verdict"} | {"error"}]}.
`error` is used only for an item that is not a JSON object; everything else, even malformed, gets a verdict
(untrusted), because the Twin counts errors as delivery failures and the Brain still needs a verdict.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from guardian.api import problem
from guardian.signing import keys_equal
from guardian.trust.metrics import parse_label


def _record(path: str, items: list[Any], now: float) -> None:
    """Development aid (GUARDIAN_RECORD_FILE): keep what arrived, exactly, to build honest-baseline fixtures."""
    try:
        with open(path, "a", encoding="utf-8") as fh:
            for item in items:
                fh.write(json.dumps({"received_at": now, "reading": item}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def router(g: Any) -> APIRouter:
    r = APIRouter(tags=["readings"])

    @r.post("/v1/readings")
    async def readings(request: Request, x_api_key: str | None = Header(default=None)):
        arrived = g.clock()
        if not keys_equal(x_api_key, g.settings.twin_api_key):
            raise problem(401, "auth_required", "missing or invalid X-API-Key")
        raw = await request.body()
        if len(raw) > g.settings.max_body_bytes:
            raise problem(413, "payload_too_large", f"body over {g.settings.max_body_bytes} bytes")
        try:
            body = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            return JSONResponse(status_code=400, content={"error": "schema_invalid", "message": "body must be JSON"})
        items = body if isinstance(body, list) else [body]
        if len(items) > g.settings.max_batch:
            raise problem(413, "batch_too_large", f"at most {g.settings.max_batch} readings per request")
        if g.settings.record_file:
            _record(g.settings.record_file, items, g.clock())
        results: list[dict[str, Any]] = []
        label = parse_label(request.headers.get("x-guardian-eval"))   # detection-quality figures only (trust/metrics.py)
        for item in items:
            if isinstance(item, dict):
                results.append({"verdict": g.judge(item, label, arrived)})
            else:
                g.schema_error()
                results.append({"error": {"error": "schema_invalid", "message": "a reading must be a JSON object"}})
        g.after_batch()
        return {"results": results}

    return r
