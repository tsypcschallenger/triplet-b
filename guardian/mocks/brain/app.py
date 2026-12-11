"""MOCK City Brain for running the Guardian alone (R1). Every second it reads what the mock Twin sent lately, asks the
Guardian for the verdict on each reading by (sensor_id, sequence_no), as the real City Brain does, and for a trusted
emergency call sends an audited `dispatch_unit` to POST /v1/actuator-calls with that verdict as trust_ref.
GET /api/calls shows what it sent and what came back. No Guardian code is imported.
"""
from __future__ import annotations

import asyncio
import contextlib
import itertools
import os
from collections import deque
from typing import Any

import httpx
from fastapi import FastAPI

GUARDIAN_URL = os.environ.get("GUARDIAN_URL", "http://localhost:8003").rstrip("/")
TWIN_URL = os.environ.get("TWIN_URL", "http://localhost:8001").rstrip("/")
BRAIN_API_KEY = os.environ.get("BRAIN_API_KEY", "")
STATION = {"fire": "fire_station", "medical": "hospital", "crime": "police_station", "flood": "fire_station"}
UNIT = {"fire": "fire", "medical": "ambulance", "crime": "police", "flood": "fire"}

seen: set[tuple[str, int]] = set()
log: deque[dict[str, Any]] = deque(maxlen=300)
ids = itertools.count(1)
stats = {"asked": 0, "trusted": 0, "untrusted": 0, "unknown": 0}


async def loop() -> None:
    headers = {"X-API-Key": BRAIN_API_KEY} if BRAIN_API_KEY else {}
    async with httpx.AsyncClient(timeout=5.0) as client:
        while True:
            await asyncio.sleep(1.0)
            with contextlib.suppress(httpx.HTTPError, ValueError, KeyError):
                readings = (await client.get(f"{TWIN_URL}/readings?limit=200")).json()["readings"]
                for r in readings:
                    key = (r["sensor_id"], r["sequence_no"])
                    if key in seen:
                        continue
                    seen.add(key)
                    v = (await client.post(f"{GUARDIAN_URL}/v1/verdicts/request", json={"sensor_id": key[0], "sequence_no": key[1]},
                                           headers=headers)).json()
                    stats["asked"] += 1
                    stats[v.get("status", "unknown")] = stats.get(v.get("status", "unknown"), 0) + 1
                    if r["sensor_type"] == "emergency_call" and v.get("status") == "trusted":
                        kind = r["value"]["incident_type"]
                        call = {"call_id": f"bcall-{next(ids):04d}", "actuator_id": f"dispatch-{STATION[kind].replace('_', '-')}",
                                "action": "dispatch_unit", "params": {"unit_type": UNIT[kind], "station_id": STATION[kind],
                                                                       "incident_id": r["value"]["call_id"]},
                                "zone_id": r["zone_id"], "requesting_layer": "brain", "trust_ref": v["verdict_id"],
                                "justification": f"{kind} call from {r['sensor_id']}", "incident_id": r["value"]["call_id"]}
                        answer = (await client.post(f"{GUARDIAN_URL}/v1/actuator-calls", json=call, headers=headers)).json()
                        log.append({"call": call, "answer": answer})


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(loop())
    yield
    task.cancel()


app = FastAPI(title="Mock City Brain (for the Guardian)", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok", "mock": True, **stats}


@app.get("/api/calls")
def calls(limit: int = 50):
    return {"calls": list(log)[-limit:][::-1]}
