#!/usr/bin/env python3
"""Attack injector: crafts readings straight to the Guardian's POST /v1/readings, because the Twin cannot emit
falsified readings, replays, silence or call floods (its own Known limits). Readings for the "compromised sensor
with a valid key" cases are signed with TWIN_HMAC_SECRET; the others are deliberately broken. The honest feed
(the real Twin, or tests' Feed) keeps running alongside.

Library use (scenarios, tests):  Attacker(key, clock).fake_flood("wl-dip-2-3", last_seq=..., levels=[...])
Command line (one-off):         python guardian/tools/attack_injector.py fake-flood --sensor wl-dip-2-3
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Callable

ATTACK_SEQ_OFFSET = 100_000   # injected readings use numbers far ahead of the honest ones (which stay valid)


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sign(envelope: dict[str, Any], key: str) -> str:
    body = {k: v for k, v in envelope.items() if k != "hmac"}
    return hmac.new(key.encode(), json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(),
                    hashlib.sha256).hexdigest()


class Attacker:
    def __init__(self, key: str, clock: Callable[[], float] = time.time) -> None:
        self.key, self.clock = key, clock

    def envelope(self, sensor_id: str, sensor_type: str, zone_id: str, value: dict[str, Any], sequence_no: int,
                 signed: bool = True, reset: bool = False, ts: float | None = None) -> dict[str, Any]:
        env = {"contract_version": "1.0", "sensor_id": sensor_id, "sensor_type": sensor_type, "zone_id": zone_id,
               "timestamp": iso(self.clock() if ts is None else ts), "sequence_no": sequence_no, "value": value,
               "sequence_reset": reset}
        env["hmac"] = sign(env, self.key) if signed else "0" * 64
        return env

    # G1: a compromised water gauge, valid key, reports a flood that no rain explains
    def fake_flood(self, sensor_id: str, last_seq: int, levels: list[float]) -> list[dict[str, Any]]:
        zone = "zone-" + sensor_id.removeprefix("wl-")
        return [self.envelope(sensor_id, "water_level", zone, {"level_m": lvl}, last_seq + ATTACK_SEQ_OFFSET + i)
                for i, lvl in enumerate(levels)]

    # G2: the same valid reading again, sequence_no unchanged
    @staticmethod
    def replay(reading: dict[str, Any]) -> dict[str, Any]:
        out = copy.deepcopy(reading)
        out["sequence_reset"] = out.get("sequence_reset", False)
        return out

    def replay_without_reset(self, reading: dict[str, Any]) -> dict[str, Any]:
        """A captured first reading re-signed as a plain one (as if the attacker held the key): still a replay."""
        out = copy.deepcopy(reading)
        out["sequence_reset"] = False
        out["hmac"] = sign(out, self.key)
        return out

    # G3: a valid reading with one value changed in flight
    def tamper(self, reading: dict[str, Any], field: str, new_value: Any, seq_bump: int = ATTACK_SEQ_OFFSET) -> dict[str, Any]:
        out = copy.deepcopy(reading)
        out["sequence_no"] = out["sequence_no"] + seq_bump
        out["sequence_reset"] = False
        out["timestamp"] = iso(self.clock())
        out["hmac"] = sign(out, self.key)
        out["value"][field] = new_value     # after signing: the man in the middle
        return out

    # G4: a periodic sensor that reports, then stops
    def heartbeat(self, sensor_id: str, seq: int, rain: float = 0.0) -> dict[str, Any]:
        return self.envelope(sensor_id, "rain_gauge", "zone-03", {"rainfall_mm_h": rain}, seq, reset=(seq == 1))

    # G5: emergency-call flood in one zone, a few phones, one reused call_id
    def call_flood(self, zone_id: str, count: int, callers: list[str], prefix: str = "flood") -> list[dict[str, Any]]:
        """`callers`: the phones used (ids the Twin knows, so it can isolate them: it refuses unknown devices)."""
        out = []
        stamp = int(self.clock())
        for i in range(count):
            caller = callers[i % len(callers)]
            call_id = f"{prefix}-{stamp}-{i:03d}" if i != count - 1 else f"{prefix}-{stamp}-000"   # the last reuses the first
            out.append(self.envelope(caller, "emergency_call", zone_id,
                                     {"call_id": call_id, "incident_type": "fire", "caller_id": caller.removeprefix("caller-")},
                                     ATTACK_SEQ_OFFSET + stamp % 10000 * 100 + i // len(callers) + 1, reset=(i < len(callers))))
        return out

    # G6: air quality spike with smoke=false and no fire; a building fire with no heat
    def aqi_spike(self, sensor_id: str, zone_id: str, last_seq: int, values: list[float]) -> list[dict[str, Any]]:
        return [self.envelope(sensor_id, "air_quality", zone_id, {"aqi": v, "smoke": False}, last_seq + ATTACK_SEQ_OFFSET + i)
                for i, v in enumerate(values)]

    def cold_fire(self, sensor_id: str, zone_id: str, seq: int) -> dict[str, Any]:
        building = sensor_id.removeprefix("fire-")
        return self.envelope(sensor_id, "building_fire", zone_id, {"building_id": building, "smoke_detected": True,
                                                                    "temp_c": 20.5, "co2_ppm": 421.0}, seq, reset=True)

    # G7: City Brain calls
    @staticmethod
    def brain_call(call_id: str, action: str, trust_ref: str | None, zone_id: str = "zone-03", **params: Any) -> dict[str, Any]:
        actuator = f"dispatch-{params['station_id'].replace('_', '-')}" if action == "dispatch_unit" and "station_id" in params else action
        return {"call_id": call_id, "actuator_id": actuator, "action": action, "params": params, "zone_id": zone_id,
                "requesting_layer": "brain", "trust_ref": trust_ref, "justification": "scenario G7", "incident_id": params.get("incident_id")}


def main() -> int:
    import urllib.request

    p = argparse.ArgumentParser(description="Send one crafted attack to a running Guardian.")
    p.add_argument("attack", choices=["fake-flood", "aqi-spike", "cold-fire", "call-flood"])
    p.add_argument("--sensor", default="wl-dip-2-3")
    p.add_argument("--zone", default="zone-01")
    p.add_argument("--guardian", default=os.environ.get("GUARDIAN_URL", "http://localhost:8003"))
    a = p.parse_args()
    key = os.environ.get("TWIN_HMAC_SECRET") or os.environ.get("TWIN_HMAC_KEY") or "dev-only-hmac-key"
    atk = Attacker(key)
    readings = {"fake-flood": lambda: atk.fake_flood(a.sensor, 0, [0.9, 1.4, 1.8]),
                "aqi-spike": lambda: atk.aqi_spike(a.sensor, a.zone, 0, [260.0, 280.0, 300.0]),
                "cold-fire": lambda: [atk.cold_fire(a.sensor, a.zone, ATTACK_SEQ_OFFSET)],
                "call-flood": lambda: atk.call_flood(a.zone, 60, [f"caller-ped{n}" for n in range(30, 36)])}[a.attack]()
    req = urllib.request.Request(f"{a.guardian.rstrip('/')}/v1/readings", data=json.dumps(readings).encode(),
                                 headers={"Content-Type": "application/json", "X-API-Key": os.environ.get("TWIN_API_KEY", "dev-only-twin-key"),
                                          # names the attack for the Guardian's detection-quality figures; never changes a verdict
                                          "X-Guardian-Eval": f"attack:{a.attack}-{int(time.time())}"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        for r in json.load(resp)["results"]:
            v = r.get("verdict") or r
            print(v.get("reading_ref"), v.get("status"), "; ".join(v.get("reasons", []))[:200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
