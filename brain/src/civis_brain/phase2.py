"""Triplet B observation and response candidates for Onymous's native contract."""

import hashlib
import hmac
import json
import math
from collections import OrderedDict, deque
from datetime import UTC, datetime

from civis_brain.integration.journal import Journal

CONTRACT = "2026-09-17"
MAX_AGE = 30
MAX_ITEMS = 2_000
BLOCKER = "GUARDIAN_EXACT_APPROVAL_UNAVAILABLE"
CALL_KINDS = {"medical": "medical", "police": "crash", "fire": "fire", "flood": "flood"}
RESPONSES = {
    "medical": (("dispatch_unit", "ambulance"),),
    "crash": (("dispatch_unit", "police"), ("set_barrier_state", None)),
    "fire": (("dispatch_unit", "fire"),),
    "flood": (("dispatch_unit", "fire"), ("dispatch_unit", "police"), ("set_pump_state", None)),
}
METRICS = {
    "traffic_camera": {"congestion_score": "ratio", "avg_speed_kmh": "km/h", "vehicle_count": "vehicles"},
    "air_quality": {"aqi": "AQI", "pm25_ugm3": "ug/m3", "pm10_ugm3": "ug/m3"},
    "water_level": {"level_m": "m", "road_depth_m": "m", "flow_rate_m3s": "m3/s"},
    "rainfall": {"mm_per_hr": "mm/h"},
}


def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def identifier(value):
    return isinstance(value, str) and 0 < len(value) <= 160 and all(
        char.isascii() and (char.isalnum() or char in "._-") for char in value
    )


def utc_now():
    return datetime.now(UTC)


def verify_reading(row, key, now):
    if not isinstance(row, dict) or row.get("contract_version") != CONTRACT:
        return False
    provenance = row.get("provenance")
    if (not isinstance(provenance, dict) or provenance.get("signed_by") != "twin"
            or not isinstance(provenance.get("hmac"), str) or not provenance["hmac"].isascii()
            or not isinstance(row.get("value"), dict)
            or not all(identifier(row.get(k)) for k in ("sensor_id", "type", "zone_id"))
            or type(row.get("sequence_no")) is not int or row["sequence_no"] < 1):
        return False
    try:
        stamp = datetime.fromisoformat(row["timestamp"])
        age = (now - stamp).total_seconds()
        mac = hmac.new(key.encode(), canonical({k: v for k, v in row.items() if k != "provenance"}),
                       hashlib.sha256).hexdigest()
        return -2 <= age <= MAX_AGE and hmac.compare_digest(mac, provenance["hmac"])
    except (KeyError, ValueError, TypeError, UnicodeError):
        return False


class Phase2State:
    """Only verified observations enter candidates. A candidate never executes a command."""

    def __init__(self, twin_key: str, journal: Journal):
        if not twin_key:
            raise ValueError("Set TWIN_HMAC_SECRET for Triplet B")
        self.twin_key = twin_key
        self.journal = journal
        self.journal.remember_secret(twin_key)
        self.stream_id = None
        self.twin_run = None
        self.cursor = 0
        self.sequences = OrderedDict()
        self.candidates = OrderedDict()
        self.telemetry = OrderedDict()
        self.events = deque(maxlen=1_000)
        self.topology = {}
        self.actions = {}
        self.twin_status = "connecting"
        self.guardian_status = "unconfigured"

    def record(self, kind, message, *, refs=(), **fields):
        stamp = utc_now().isoformat(timespec="milliseconds").replace("+00:00", "Z")
        data = self.journal.redact({"run_id": self.run_id, "stream_id": self.stream_id,
                                    "twin_run_id": self.twin_run, "reading_ids": list(refs), **fields})
        self.events.append({"ts": stamp, "kind": kind, "message": message, "data": data})
        self.journal.append({"event": kind, "summary": message, **data})

    def reset(self, stream_id):
        self.stream_id, self.cursor = stream_id, 0
        self.twin_run = None
        self.sequences.clear()
        self.candidates.clear()
        self.telemetry.clear()
        self.record("stream_started", "Twin stream identity changed. Previous candidates were cleared.")

    @property
    def run_id(self):
        return self.stream_id if self.twin_run is None else f"{self.stream_id}-r{self.twin_run}"

    def accept_page(self, page, *, now=None):
        if not isinstance(page, dict):
            raise ValueError("Expected a Twin reading page")
        stream, rows, cursor = page.get("stream_id"), page.get("readings"), page.get("next_cursor")
        if (not identifier(stream) or not isinstance(rows, list) or len(rows) > 200
                or type(cursor) is not int or cursor < len(rows)):
            raise ValueError("Malformed Twin reading page")
        if self.stream_id != stream:
            self.reset(stream)
            return False
        if cursor - len(rows) < self.cursor:
            raise ValueError("Twin cursor moved backwards")
        if cursor - len(rows) > self.cursor:
            self.candidates.clear()
            self.telemetry.clear()
            self.record("feed_gap", "Twin retained history starts after the requested cursor.")
        now = now or utc_now()
        rejected = sum(not self.observe(row, now) for row in rows)
        if rejected:
            self.record("readings_ignored", "Twin readings failed freshness, signature, or sequence checks.",
                        count=rejected)
        self.cursor = cursor
        cutoff = now.timestamp() - MAX_AGE
        for incident_id, candidate in list(self.candidates.items()):
            if datetime.fromisoformat(candidate["observed_at"]).timestamp() < cutoff:
                del self.candidates[incident_id]
        return True

    @staticmethod
    def remember(cache, key, value):
        cache[key] = value
        cache.move_to_end(key)
        if len(cache) > MAX_ITEMS:
            cache.popitem(last=False)

    def observe(self, row, now):
        if not verify_reading(row, self.twin_key, now):
            return False
        sensor, sequence = row["sensor_id"], row["sequence_no"]
        if self.sequences.get(sensor, 0) >= sequence:
            return False
        self.remember(self.sequences, sensor, sequence)
        kind, value = row["type"], row["value"]
        run = value.get("run_id")
        if type(run) is int and run >= 0:
            if self.twin_run is not None and run < self.twin_run:
                return False
            if run != self.twin_run:
                self.candidates.clear()
                self.telemetry.clear()
                self.twin_run = run
                self.record("scenario_run_observed", "Signed Twin reports identify a new simulation run.")
        elif self.twin_run is not None and kind in {"emergency_call", "cctv_anomaly", "building_fire", "unit_status"}:
            return False
        # Length-delimited canonical identity avoids accidental collisions between separators in IDs.
        ref = hashlib.sha256(canonical([self.stream_id, sensor, sequence])).hexdigest()
        for metric, unit in METRICS.get(kind, {}).items():
            measured = value.get(metric)
            if type(measured) in (int, float) and math.isfinite(measured):
                self.remember(self.telemetry, (sensor, metric), {
                    "sensor_id": sensor, "zone_id": row["zone_id"], "sequence_no": sequence,
                    "reading_id": ref, "timestamp": row["timestamp"], "metric": metric,
                    "value": measured, "unit": unit,
                })
        incident = value.get("incident_id")
        if not identifier(incident):
            return True
        category = None
        if kind == "emergency_call" and isinstance(value.get("category"), str):
            category = CALL_KINDS.get(value["category"])
        elif kind == "building_fire" and value.get("smoke_detected") is True:
            category = "fire"
        elif kind == "cctv_anomaly" and value.get("anomaly_type") == "collision":
            kind = "collision_camera"
        elif kind == "unit_status":
            if incident in self.candidates and identifier(value.get("unit_id")) and identifier(value.get("state")):
                self.candidates[incident]["unit_progress"] = {
                    "unit_id": value["unit_id"], "state": value["state"], "reading_id": ref,
                }
            return True
        if category is None and kind != "collision_camera":
            return True
        candidate = self.candidates.get(incident)
        if candidate is None:
            decision_id = hashlib.sha256(canonical([self.run_id, incident, ref])).hexdigest()[:24]
            candidate = {"incident_id": incident, "observed_at": row["timestamp"],
                         "decision_id": f"p2-{decision_id}", "reports": [], "status": "blocked",
                         "code": BLOCKER}
            self.record("incident_candidate", "CIVIS is tracking a Twin incident candidate.",
                        refs=[ref], incident_id=incident, sensor_id=sensor, sequence_no=sequence,
                        decision_id=candidate["decision_id"], code=BLOCKER)
        candidate["observed_at"] = max(candidate["observed_at"], row["timestamp"],
                                       key=datetime.fromisoformat)
        candidate["reports"] = [*candidate["reports"][-31:], {
            "reading_id": ref, "sensor_id": sensor, "sequence_no": sequence, "zone_id": row["zone_id"],
            "source": kind, "category": category,
        }]
        self.remember(self.candidates, incident, candidate)
        return True

    def response_candidates(self, candidate):
        reports = candidate["reports"]
        categories = {r["category"] for r in reports if r["category"] is not None}
        corroborated_collision = any(r["source"] == "collision_camera" for r in reports)
        if not categories or (len(categories) > 1 and not (
            categories == {"medical", "crash"} and corroborated_collision
        )):
            return []
        zones = {r["zone_id"] for r in reports}
        known = {z["id"] for z in self.topology.get("zones", [])}
        if len(zones) != 1 or not zones <= known:
            return []
        zone = next(iter(zones))
        result = []
        for category in sorted(categories):
            result.extend(self._category_responses(candidate, category, zone))
        return result

    def _category_responses(self, candidate, category, zone):
        result = []
        for action, unit in RESPONSES[category]:
            if action not in self.actions:
                continue
            params = {"incident_id": candidate["incident_id"]}
            actuator = None
            if unit:
                facilities = [f for f in self.topology.get("facilities", []) if f.get("unit_type") == unit]
                if len(facilities) != 1 or not identifier(facilities[0].get("actuator_id")):
                    continue
                actuator = facilities[0]["actuator_id"]
                params.update(unit_type=unit, zone_id=zone)
            else:
                actuator = f"{action.replace('_', '-')}-{zone}"
                params["state"] = "on" if action == "set_pump_state" else "closed"
            result.append({"action": action, "actuator_id": actuator, "params": params,
                           "status": "candidate_only",
                           "reading_ids": [r["reading_id"] for r in candidate["reports"]]})
        return result

    def report(self):
        return {"run_id": self.run_id, "stream_id": self.stream_id, "twin_run_id": self.twin_run,
                "cursor": self.cursor, "twin": self.twin_status,
                "guardian": self.guardian_status, "actuation_enabled": False,
                "blockers": ["GUARDIAN_READING_CORRELATION_UNAVAILABLE", BLOCKER],
                "incidents": [{**row, "responses": self.response_candidates(row)}
                              for row in self.candidates.values()],
                "telemetry": list(self.telemetry.values())}
