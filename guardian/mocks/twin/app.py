"""MOCK Twin for running the Guardian alone (R1). It replays honest Twin output recorded from the real Twin
(tests/fixtures/honest_t*.ndjson) to the Guardian's POST /v1/readings, one batch per second, re-timed to now,
renumbered so each loop continues the sequence, and re-signed with TWIN_HMAC_SECRET. It answers what the Guardian
calls on the Twin: GET /topology (recorded), GET /quarantine, POST /tools/{action} (containment like the real Twin:
a contained sensor stops being sent; HTTP 200 always; unknown devices refused). No Guardian code is imported.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import os
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import Body, FastAPI

FIXTURES = Path(os.environ.get("FIXTURES_DIR", Path(__file__).resolve().parents[2] / "tests" / "fixtures"))
GUARDIAN_URL = os.environ.get("GUARDIAN_URL", "http://localhost:8003").rstrip("/")
KEY = os.environ.get("TWIN_HMAC_SECRET") or os.environ.get("TWIN_HMAC_KEY") or "dev-only-hmac-key"
API_KEY = os.environ.get("TWIN_API_KEY", "")
TOPOLOGY = json.loads((FIXTURES / "topology.json").read_text()) if (FIXTURES / "topology.json").exists() else {"sensors": [], "zones": [], "facilities": []}
KNOWN = {s["id"] for s in TOPOLOGY.get("sensors", [])} | {f.get("actuator_id") for f in TOPOLOGY.get("facilities", [])}

blocked: dict[str, dict[str, Any]] = {}
calls: deque[dict[str, Any]] = deque(maxlen=500)
sent: deque[dict[str, Any]] = deque(maxlen=500)
seq: dict[str, int] = {}


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sign(env: dict[str, Any]) -> str:
    body = {k: v for k, v in env.items() if k != "hmac"}
    return hmac.new(KEY.encode(), json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(), hashlib.sha256).hexdigest()


def is_blocked(sensor_id: str) -> bool:
    sid = "wl-" + sensor_id.removeprefix("flow-") if sensor_id.startswith("flow-") else sensor_id
    return any(sid == d or sid.startswith(f"{d}-") for d in blocked)


def recording() -> list[list[tuple[float, list[dict[str, Any]]]]]:
    """Each fixture as one-second batches of envelopes, in order. Each fixture replays like a fresh Twin process
    (numbers from 1, sequence_reset on each sensor's first reading), since one run does not continue the last."""
    runs = []
    for path in sorted(FIXTURES.glob("honest_t*.ndjson")):
        batches: list[tuple[float, list[dict[str, Any]]]] = []      # (seconds until the next batch, readings)
        for row in (json.loads(line) for line in path.read_text().splitlines() if line.strip()):
            if batches and abs(row["received_at"] - batches[-1][0]) < 0.2:
                batches[-1][1].append(row["reading"])
            else:
                batches.append((row["received_at"], [row["reading"]]))
        runs.append([(min(5.0, max(0.0, nxt[0] - cur[0])) if nxt else 1.0, cur[1])
                     for cur, nxt in zip(batches, batches[1:] + [None])])
    return runs


async def feed() -> None:
    runs = recording()
    lap = 0
    async with httpx.AsyncClient(timeout=5.0) as client:
        while runs:
            for item in (b for run in runs for b in ([None] + run)):
                if item is None:      # a new recorded run: a new Twin process
                    seq.clear()
                    lap += 1          # sequence numbers start again, call ids must not: the Guardian flags a reused one
                    continue
                pause, batch = item
                out = []
                now = iso(datetime.now(timezone.utc))
                for r in batch:
                    if is_blocked(r["sensor_id"]):
                        continue
                    seq[r["sensor_id"]] = seq.get(r["sensor_id"], 0) + 1
                    env = {**r, "timestamp": now, "sequence_no": seq[r["sensor_id"]], "sequence_reset": seq[r["sensor_id"]] == 1}
                    if env["sensor_type"] == "emergency_call":   # a call id is used once: each loop makes new ones
                        env["value"] = {**env["value"], "call_id": f"{env['value']['call_id']}-{lap}-{seq[r['sensor_id']]}"}
                    env["hmac"] = sign(env)
                    out.append(env)
                if out:
                    with contextlib.suppress(httpx.HTTPError):
                        await client.post(f"{GUARDIAN_URL}/v1/readings", json=out, headers={"X-API-Key": API_KEY} if API_KEY else {})
                    sent.extend(out)
                await asyncio.sleep(pause)     # the recording's own timing: cadences stay what the Twin sent


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(feed())
    yield
    task.cancel()


app = FastAPI(title="Mock Twin (for the Guardian)", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "mock": True}


@app.get("/topology")
def topology():
    return TOPOLOGY


@app.get("/quarantine")
def quarantine():
    return {"contract_version": "mock", "devices": list(blocked.values())}


@app.get("/readings")
def readings(limit: int = 100):
    """What was sent lately (the mock Brain asks the Guardian for verdicts on these)."""
    return {"readings": list(sent)[-limit:]}


@app.get("/calls")
def tool_calls(limit: int = 100):
    return {"calls": list(calls)[-limit:]}


@app.post("/tools/{action}")
def tools(action: str, call: Any = Body(...)):
    calls.append({"action": action, **(call if isinstance(call, dict) else {})})
    params = (call or {}).get("params") or {}
    dev = str(params.get("device_id") or "")
    dev = "wl-" + dev.removeprefix("flow-") if dev.startswith("flow-") else dev
    if action in ("isolate_sensor", "quarantine_device"):
        if (call or {}).get("requesting_layer") != "guardian":
            return {"status": "rejected", "reason": "http_403: containment is the Guardian's", "current_state": None, "reverts_at": None}
        if dev not in KNOWN:
            return {"status": "rejected", "reason": "unknown_device", "current_state": {"status": "rejected"}, "reverts_at": None}
        blocked[dev] = {"device_id": dev, "mode": "isolate" if action == "isolate_sensor" else "quarantine", "reason": call.get("justification")}
        return {"status": "ok", "current_state": {"status": "isolated" if action == "isolate_sensor" else "quarantined", "device_id": dev}, "reverts_at": None}
    if action == "clear_quarantine":
        blocked.pop(dev, None)
        return {"status": "ok", "current_state": {"status": "cleared", "device_id": dev}, "reverts_at": None}
    if action == "dispatch_unit":
        station = params.get("station_id") or call.get("actuator_id")
        if f"dispatch-{str(station).replace('_', '-')}" in blocked:
            return {"status": "rejected", "reason": "station_quarantined", "current_state": {"status": "rejected"}, "reverts_at": None}
        return {"status": "ok", "current_state": {"status": "dispatched", "unit_id": "amb1"}, "reverts_at": None, "unit_id": "amb1", "eta_s": 13.8}
    if action in ("broadcast_alert",):
        return {"status": "rejected", "reason": "not_supported", "current_state": {"status": "rejected"}, "reverts_at": None}
    return {"status": "ok", "current_state": {"status": "ok"}, "reverts_at": None}
