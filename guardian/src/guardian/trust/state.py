"""What the Guardian remembers: one SensorRecord per sensor (sequence, last trusted value, trust state) and
the CityMemory the physics and behaviour stages read (latest trusted values, rain and fire memory, calls,
dispatches). Everything is bounded. The parts that must survive a restart (last sequence numbers and
timestamps, rain/fire memory) are exported by `snapshot()` and restored by `restore()`.

Trust states:  HEALTHY -> SUSPECT -> CONTAINED -> PROBATION -> HEALTHY, plus STALE (silent) and OVERRULED
(an operator marked it untrusted). Transitions are decided in trust/containment.py.
"""
from __future__ import annotations

import hashlib
import json
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any

STATES = ("HEALTHY", "SUSPECT", "CONTAINED", "PROBATION", "STALE", "OVERRULED")


@dataclass
class SensorRecord:
    sensor_id: str
    sensor_type: str | None = None
    zone_id: str | None = None
    state: str = "HEALTHY"
    last_seq: int | None = None          # last accepted (trusted) sequence number
    last_ts: float | None = None         # its timestamp
    last_value: dict[str, Any] | None = None
    last_value_ts: float = 0.0
    last_signed_ts: float | None = None  # last validly signed reading, trusted or not (flooding)
    last_seen: float | None = None       # Guardian clock when anything last arrived for it
    last_status: str | None = None
    last_score: float | None = None
    last_verdict_id: str | None = None
    prev_anomalies: frozenset[str] = frozenset()
    fast_strikes: int = 0
    resets: deque[float] = field(default_factory=lambda: deque(maxlen=10))
    untrusted_at: deque[float] = field(default_factory=lambda: deque(maxlen=20))
    overruled: str | None = None
    contained_mode: str | None = None    # isolated | quarantined (our view)
    contained_since: float | None = None
    hold_s: float = 0.0
    strikes: int = 0                     # times contained: exponential backoff
    probation_left: int = 0
    stale_since: float | None = None
    epoch: int = 0                       # accepted sequence resets (a Twin restart starts a new numbering)
    manual: bool = False                 # contained by an operator: never released automatically

    def view(self) -> dict[str, Any]:
        return {"sensor_id": self.sensor_id, "type": self.sensor_type, "zone_id": self.zone_id, "state": self.state,
                "sequence_no": self.last_seq, "last_seen": self.last_seen, "trust": self.last_status,
                "trust_score": self.last_score, "verdict_id": self.last_verdict_id, "overruled": self.overruled,
                "contained": self.contained_mode, "strikes": self.strikes, "manual": self.manual}


def payload_digest(reading: dict[str, Any]) -> str:
    body = {k: v for k, v in reading.items() if k not in ("hmac", "sequence_reset")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()[:32]


class BoundedMap(OrderedDict):
    def __init__(self, maxlen: int) -> None:
        super().__init__()
        self.maxlen = maxlen

    def __setitem__(self, key: Any, value: Any) -> None:
        super().__setitem__(key, value)
        self.move_to_end(key)
        while len(self) > self.maxlen:
            self.popitem(last=False)


class CityMemory:
    """Cross-sensor facts, from trusted readings only (an attacker's readings never become evidence)."""

    def __init__(self, rules: dict[str, Any]) -> None:
        self.latest: dict[str, tuple[float, dict[str, Any]]] = {}
        self.rain_observed = False
        self.last_rain_ts: float | None = None
        self.last_fire_ts: float | None = None
        self.fire_started: dict[str, float] = {}
        self.aqi_baseline: dict[str, float] = {}
        self.calls: deque[tuple[float, str, str]] = deque(maxlen=5000)      # (ts, zone, caller)
        self.call_ids: BoundedMap = BoundedMap(int(rules.get("call_id_memory", 20000)))
        self.evidence: dict[str, float] = {}                                  # zone -> last evidence ts
        self.dispatches: BoundedMap = BoundedMap(5000)                        # incident id -> ts
        self.hashes: BoundedMap = BoundedMap(20000)                           # (sensor, seq) -> payload digest

    # --- reads (stages) ---
    def latest_value(self, sensor_id: str) -> dict[str, Any] | None:
        got = self.latest.get(sensor_id)
        return got[1] if got else None

    def rain_within(self, ts: float, window: float) -> bool:
        return self.last_rain_ts is not None and ts - self.last_rain_ts <= window

    def fire_within(self, ts: float, window: float) -> bool:
        return bool(self.fire_started) or (self.last_fire_ts is not None and ts - self.last_fire_ts <= window)

    def calls_in_zone(self, zone: str | None, ts: float, window: float) -> int:
        return sum(1 for t, z, _ in self.calls if z == zone and 0 <= ts - t <= window)

    def calls_by_caller(self, caller: str, ts: float, window: float) -> int:
        return sum(1 for t, _, c in self.calls if c == caller and 0 <= ts - t <= window)

    def call_id_seen(self, call_id: str) -> bool:
        return call_id in self.call_ids

    def evidence_within(self, zone: str | None, ts: float, window: float) -> bool:
        t = max(self.evidence.get(zone or "", -1e18), self.evidence.get("*", -1e18))
        return ts - t <= window

    def dispatch_known(self, incident_id: str) -> bool:
        return incident_id in self.dispatches

    def payload_hash(self, sensor_id: Any, epoch: int, seq: Any) -> str | None:
        return self.hashes.get((sensor_id, epoch, seq))

    # --- writes (service, after the verdict) ---
    def remember_signed(self, reading: dict[str, Any], epoch: int, digest: str) -> None:
        self.hashes[(reading.get("sensor_id"), epoch, reading.get("sequence_no"))] = digest

    def remember_call(self, reading: dict[str, Any], ts: float) -> None:
        """Every validly signed call counts towards the rate limits, trusted or not (a flood is a flood)."""
        v = reading["value"]
        self.calls.append((ts, reading.get("zone_id"), v.get("caller_id")))
        self.call_ids[v.get("call_id")] = ts

    def remember_trusted(self, sensor_type: str, reading: dict[str, Any], ts: float, rules: dict[str, Any]) -> None:
        sid, v, zone = reading["sensor_id"], reading["value"], reading.get("zone_id") or ""
        self.latest[sid] = (ts, v)
        if sensor_type == "rain_gauge":
            self.rain_observed = True
            if v["rainfall_mm_h"] >= rules["rain_min_mm_h"]:
                self.last_rain_ts = ts
                self.evidence["*"] = ts
        elif sensor_type == "building_fire":
            if v["smoke_detected"]:
                self.fire_started.setdefault(sid, ts)
                self.last_fire_ts = ts
                self.evidence[zone] = ts
            else:
                self.fire_started.pop(sid, None)
                self.last_fire_ts = ts
        elif sensor_type == "air_quality":
            if v["smoke"]:
                self.evidence[zone] = ts
            elif not self.fire_within(ts, rules["fire_memory_s"]):
                old = self.aqi_baseline.get(sid)
                self.aqi_baseline[sid] = v["aqi"] if old is None else 0.9 * old + 0.1 * v["aqi"]
        elif sensor_type == "cctv_anomaly":
            self.evidence[zone] = ts
        elif sensor_type == "traffic_camera" and v["congestion_score"] >= 0.5:
            self.evidence[zone] = ts
        elif sensor_type == "water_level" and v["level_m"] > rules["dry_level_m"]:
            self.evidence[zone] = self.evidence["zone-03"] = ts   # flood calls come from the streets

    def note_dispatch(self, incident_id: str | None, ts: float) -> None:
        if incident_id:
            self.dispatches[incident_id] = ts

    # --- persistence ---
    def snapshot(self) -> dict[str, Any]:
        return {"last_rain_ts": self.last_rain_ts, "last_fire_ts": self.last_fire_ts, "rain_observed": self.rain_observed,
                "aqi_baseline": self.aqi_baseline, "call_ids": list(self.call_ids.keys())[-2000:]}

    def restore(self, data: dict[str, Any]) -> None:
        self.last_rain_ts = data.get("last_rain_ts")
        self.last_fire_ts = data.get("last_fire_ts")
        self.rain_observed = bool(data.get("rain_observed"))
        self.aqi_baseline.update(data.get("aqi_baseline") or {})
        for cid in data.get("call_ids") or []:
            self.call_ids[cid] = 0.0
