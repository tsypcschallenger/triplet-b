"""Shared test wiring: a Guardian on a fake clock, its FastAPI app, a stub Twin (httpx.MockTransport) that records
every call, and the reference Twin dialect (tests/dialect.py, independent of the Twin's code)."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from dialect import KEY, Dialect
from guardian.config import Settings
from guardian.main import create_app
from guardian.service import Guardian
from tools.replay import FakeClock

FIXTURES = Path(__file__).parent / "fixtures"
TWIN_KEY_HEADER = {"X-API-Key": "dev-only-twin-key"}
OPS = {"X-Operator-Key": "dev-only-ops-key"}


class StubTwin:
    """Mirrors the real Twin (modes `isolate` / `quarantine` in GET /quarantine). The Twin's /topology, /quarantine and /tools/* as the real one answers them (HTTP 200 even for a refusal)."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.blocked: dict[str, str] = {}
        self.down = False
        self.topology = json.loads((FIXTURES / "topology.json").read_text())

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("twin down")
        path = request.url.path
        if path == "/topology":
            return httpx.Response(200, json=self.topology)
        if path == "/quarantine":
            return httpx.Response(200, json={"devices": [{"device_id": d, "mode": m} for d, m in self.blocked.items()]})
        if path.startswith("/tools/"):
            action = path.removeprefix("/tools/")
            call = json.loads(request.content)
            self.calls.append({"action": action, **call})
            dev = (call.get("params") or {}).get("device_id")
            known = {x["id"] for x in self.topology["sensors"]} | {f["actuator_id"] for f in self.topology["facilities"]}
            if action in ("isolate_sensor", "quarantine_device") and dev not in known:
                return httpx.Response(200, json={"status": "rejected", "current_state": {"status": "rejected", "reason": "unknown_device"},
                                                 "reverts_at": None, "reason": "unknown_device"})
            if action == "isolate_sensor":
                self.blocked[dev] = "isolate"
                return httpx.Response(200, json={"status": "ok", "current_state": {"status": "isolated"}, "reverts_at": None})
            if action == "quarantine_device":
                self.blocked[dev] = "quarantine"
                return httpx.Response(200, json={"status": "ok", "current_state": {"status": "quarantined"}, "reverts_at": None})
            if action == "clear_quarantine":
                self.blocked.pop(dev, None)
                return httpx.Response(200, json={"status": "ok", "current_state": {"status": "cleared"}, "reverts_at": None})
            if action == "dispatch_unit":
                return httpx.Response(200, json={"status": "ok", "current_state": {"status": "dispatched", "unit_id": "amb1"},
                                                 "reverts_at": None, "unit_id": "amb1", "eta_s": 13.8})
            return httpx.Response(200, json={"status": "ok", "current_state": {"status": "on"}, "reverts_at": None})
        return httpx.Response(404, json={})

    def actions(self, action: str) -> list[dict[str, Any]]:
        return [c for c in self.calls if c["action"] == action]


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(time.time())


@pytest.fixture
def twin() -> StubTwin:
    return StubTwin()


@pytest.fixture
def dialect() -> Dialect:
    return Dialect(KEY)


@pytest.fixture
def make_guardian(clock, twin, tmp_path):
    def make(**overrides: Any) -> Guardian:
        overrides.setdefault("state_dir", str(tmp_path / "state"))
        overrides.setdefault("log_dir", str(tmp_path / "logs"))
        g = Guardian(Settings.for_tests(twin_hmac_key=KEY, **overrides), clock=clock,
                     twin_transport=httpx.MockTransport(twin.handler))
        g.load_topology(twin.topology, "fixture")
        return g
    return make


@pytest.fixture
def guardian(make_guardian) -> Guardian:
    return make_guardian()


@pytest.fixture
def client(guardian):
    with TestClient(create_app(guardian.settings, guardian=guardian)) as c:
        yield c


def post(client: TestClient, readings: Any) -> list[dict[str, Any]]:
    resp = client.post("/v1/readings", json=readings, headers=TWIN_KEY_HEADER)
    assert resp.status_code == 200, resp.text
    return resp.json()["results"]


def wait_for(predicate, timeout: float = 3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


class Feed:
    """An honest background feed: every periodic sensor at its cadence, signed, on the fake clock."""

    PERIODIC = [("traffic_camera", "cam-n2", "zone-03", {"vehicle_count": 4, "avg_speed_kmh": 24.0, "congestion_score": 0.2}, 10),
                ("traffic_camera", "cam-n5", "zone-03", {"vehicle_count": 3, "avg_speed_kmh": 26.0, "congestion_score": 0.15}, 10),
                ("air_quality", "aq-zone-01", "zone-01", {"aqi": 31.0, "smoke": False}, 10),
                ("air_quality", "aq-zone-02", "zone-02", {"aqi": 33.0, "smoke": False}, 10),
                ("air_quality", "aq-zone-03", "zone-03", {"aqi": 35.0, "smoke": False}, 10),
                ("rain_gauge", "rain-dip-2-3", "zone-03", {"rainfall_mm_h": 0.0}, 10),
                ("rain_gauge", "rain-dip-1-2", "zone-03", {"rainfall_mm_h": 0.0}, 10),
                ("water_level", "wl-dip-2-3", "zone-dip-2-3", {"level_m": 0.0}, 5),
                ("flow_meter", "flow-dip-2-3", "zone-dip-2-3", {"flow_rate_m3s": 0.0}, 5),
                ("water_level", "wl-dip-1-2", "zone-dip-1-2", {"level_m": 0.0}, 5),
                ("flow_meter", "flow-dip-1-2", "zone-dip-1-2", {"flow_rate_m3s": 0.0}, 5)]

    def __init__(self, dialect: Dialect, clock: FakeClock, skip: set[str] | None = None) -> None:
        self.dialect, self.clock, self.skip = dialect, clock, skip or set()
        self.last: dict[str, float] = {}

    def due(self) -> list[dict[str, Any]]:
        out = []
        for kind, sid, zone, value, cadence in self.PERIODIC:
            if sid in self.skip:
                continue
            if self.clock.t - self.last.get(sid, -1e9) >= cadence:
                self.last[sid] = self.clock.t
                out.append(self.dialect.envelope(sid, kind, zone, dict(value), self.clock.t))
        return out
