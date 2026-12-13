"""Triplet B observation and response candidates for Onymous's native contract."""

import hashlib
import hmac
import json
import math
from collections import OrderedDict, deque
from copy import deepcopy
from datetime import UTC, datetime
from time import perf_counter

from langsmith import tracing_context

from civis_brain.integration.journal import Journal
from civis_brain.operations import BLOCKER, area_assessments, compile_operations

CONTRACT = "2026-09-17"
MAX_AGE = 30
MAX_ITEMS = 2_000
CALL_KINDS = {"medical": "medical", "police": "crash", "fire": "fire", "flood": "flood"}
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
        self.history = OrderedDict()
        self.events = deque(maxlen=1_000)
        self.topology = {}
        self.actions = {}
        self.action_schemas = {}
        self.units = None
        self.feedback = {}
        self.snapshot_time = None
        self._clock = utc_now()
        self._reported = {}
        self.decision_history = OrderedDict()
        self.operations = compile_operations()
        self.twin_status = "connecting"
        self.guardian_status = "unconfigured"
        self.debug_counts = dict(pages=0, accepted=0, ignored=0, gaps=0, stream_changes=0)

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
        self.invalidate_situation()
        self.record("stream_started", "Twin stream identity changed. Previous candidates were cleared.")

    @property
    def run_id(self):
        return self.stream_id if self.twin_run is None else f"{self.stream_id}-r{self.twin_run}"

    def invalidate_situation(self):
        self.telemetry.clear()
        self.history.clear()
        self.units, self.feedback, self.snapshot_time = None, {}, None
        self._reported.clear()

    def accept_page(self, page, *, now=None):
        if not isinstance(page, dict):
            raise ValueError("Expected a Twin reading page")
        stream, rows, cursor = page.get("stream_id"), page.get("readings"), page.get("next_cursor")
        if (not identifier(stream) or not isinstance(rows, list) or len(rows) > 200
                or type(cursor) is not int or cursor < len(rows)):
            raise ValueError("Malformed Twin reading page")
        if self.stream_id != stream:
            self.debug_counts["stream_changes"] += 1
            self.reset(stream)
            return False
        if cursor - len(rows) < self.cursor:
            raise ValueError("Twin cursor moved backwards")
        if cursor - len(rows) > self.cursor:
            self.debug_counts["gaps"] += 1
            self.candidates.clear()
            self.invalidate_situation()
            self.record("feed_gap", "Twin retained history starts after the requested cursor.")
        now = now or utc_now()
        self._clock = now
        rejected = sum(not self.observe(row, now) for row in rows)
        self.debug_counts["pages"] += 1
        self.debug_counts["accepted"] += len(rows) - rejected
        self.debug_counts["ignored"] += rejected
        if rejected:
            self.record("readings_ignored", "Twin readings failed freshness, signature, or sequence checks.",
                        count=rejected)
        self.cursor = cursor
        cutoff = now.timestamp() - MAX_AGE
        for incident_id, candidate in list(self.candidates.items()):
            if datetime.fromisoformat(candidate["observed_at"]).timestamp() < cutoff:
                del self.candidates[incident_id]
                self._reported.pop(candidate["decision_id"], None)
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
                self.invalidate_situation()
                self.twin_run = run
                self.record("scenario_run_observed", "Signed Twin reports identify a new simulation run.")
        elif self.twin_run is not None and kind in {"emergency_call", "cctv_anomaly", "building_fire", "unit_status"}:
            return False
        # Length-delimited canonical identity avoids accidental collisions between separators in IDs.
        ref = hashlib.sha256(canonical([self.stream_id, sensor, sequence])).hexdigest()
        for metric, unit in METRICS.get(kind, {}).items():
            measured = value.get(metric)
            if type(measured) in (int, float) and abs(measured) <= 1e308 and math.isfinite(measured):
                entry = {
                    "sensor_id": sensor, "zone_id": row["zone_id"], "sequence_no": sequence,
                    "reading_id": ref, "timestamp": row["timestamp"], "metric": metric,
                    "value": measured, "unit": unit,
                }
                if metric in {"level_m", "road_depth_m"} and identifier(value.get("pump_id")):
                    entry["pump_id"] = value["pump_id"]
                    if type(value.get("pump_on")) is bool:
                        entry["pump_on"] = value["pump_on"]
                self.remember(self.telemetry, (sensor, metric), entry)
                self.remember(self.history, (sensor, metric), [*self.history.get((sensor, metric), [])[-7:], entry])
        incident = value.get("incident_id")
        if not identifier(incident):
            return True
        category = None
        if kind == "emergency_call" and isinstance(value.get("category"), str):
            category = CALL_KINDS.get(value["category"])
        elif kind == "building_fire" and value.get("smoke_detected") is True:
            category = "fire"
        elif kind == "cctv_anomaly" and value.get("anomaly_type") in ("collision", "stopped_vehicle"):
            kind = "collision_camera" if value["anomaly_type"] == "collision" else "stopped_camera"
        elif kind == "unit_status":
            if incident in self.candidates and identifier(value.get("unit_id")) and identifier(value.get("state")):
                candidate = self.candidates[incident]
                updates = candidate.setdefault("unit_updates", {})
                updates[value["unit_id"]] = {
                    "unit_id": value["unit_id"], "state": value["state"], "reading_id": ref,
                    "unit_type": value.get("unit_type") if value.get("unit_type") in ("police", "ambulance", "fire") else None,
                }
                candidate["unit_progress"] = updates[value["unit_id"]]
                candidate["observed_at"] = max(candidate["observed_at"], row["timestamp"], key=datetime.fromisoformat)
            return True
        if category is None and kind not in {"collision_camera", "stopped_camera"}:
            return True
        candidate = self.candidates.get(incident)
        if candidate is None:
            decision_id = hashlib.sha256(canonical([self.run_id, incident, ref])).hexdigest()[:24]
            candidate = {"incident_id": incident, "observed_at": row["timestamp"],
                         "first_observed_at": row["timestamp"],
                         "decision_id": f"p2-{decision_id}", "reports": [], "status": "blocked",
                         "code": BLOCKER}
            self.record("incident_candidate", "CIVIS is tracking a Twin incident candidate.",
                        refs=[ref], incident_id=incident, sensor_id=sensor, sequence_no=sequence,
                        decision_id=candidate["decision_id"], code=BLOCKER)
        candidate["observed_at"] = max(candidate["observed_at"], row["timestamp"],
                                       key=datetime.fromisoformat)
        candidate["reports"] = [*candidate["reports"][-31:], {
            "reading_id": ref, "sensor_id": sensor, "sequence_no": sequence, "zone_id": row["zone_id"],
            "source": kind, "category": category, "timestamp": row["timestamp"],
            "source_instance": value["caller_id"] if kind == "emergency_call" and identifier(value.get("caller_id")) else sensor,
        }]
        location = value.get("location")
        if isinstance(location, dict) and all(type(location.get(axis)) in (int, float)
                                               and abs(location[axis]) <= 1e7 for axis in ("x", "y")):
            candidate["reports"][-1]["location"] = {axis: location[axis] for axis in ("x", "y")}
        self.remember(self.candidates, incident, candidate)
        return True

    def report(self, now=None, *, journal=False, without=None, debug=False):
        now = now or self._clock
        snapshot_fresh = self.snapshot_time is not None and 0 <= (now - self.snapshot_time).total_seconds() <= 5
        areas = area_assessments(self.history, now)
        candidates = list(self.candidates.values())
        if without:
            candidates = [{**row, "reports": [r for r in row["reports"] if r["reading_id"] not in without]}
                          for row in candidates]
            areas = [area for area in areas if not without.intersection(area["reading_ids"])]
        started = perf_counter()
        with tracing_context(enabled=False):
            graph = self.operations.invoke({
                "now": now, "reports": candidates, "topology": self.topology,
                "offered": self.actions, "catalog": self.action_schemas,
                "units": self.units if snapshot_fresh else None,
                "feedback": self.feedback if snapshot_fresh else {}, "areas": areas,
                **({"debug_trace": []} if debug else {}),
            })
        elapsed = (perf_counter() - started) * 1000
        decisions = graph.get("decisions", [])
        if journal:
            self._record_plans(decisions)
        return {"run_id": self.run_id, "stream_id": self.stream_id, "twin_run_id": self.twin_run,
                "cursor": self.cursor, "twin": self.twin_status,
                "guardian": self.guardian_status, "actuation_enabled": False,
                "blockers": ["GUARDIAN_READING_CORRELATION_UNAVAILABLE", BLOCKER],
                "incidents": decisions, "area_assessments": areas,
                "resource_snapshot_fresh": snapshot_fresh, "telemetry": list(self.telemetry.values()),
                **({"debug": {
                    "graph_ms": round(elapsed, 3), "nodes": graph.get("debug_trace", []),
                    "input_incidents": len(candidates), "feed_totals": dict(self.debug_counts),
                    "resource_age_ms": round((now - self.snapshot_time).total_seconds() * 1000, 1)
                    if self.snapshot_time is not None else None,
                    "units": [{k: row.get(k) for k in ("unit_id", "unit_type", "station_id", "status")}
                              for row in (self.units or [])] if snapshot_fresh else [],
                    "captured_at": now.isoformat(),
                }} if debug else {})}

    def _record_plans(self, decisions):
        for decision in decisions:
            key = decision["decision_id"]
            explanation = decision["assessment"]
            self.remember(self.decision_history, key, {**deepcopy(decision), "run_id": self.run_id})
            summary = {
                "objectives": [row["id"] for row in explanation["objectives"]],
                "findings": [row["code"] for row in explanation["findings"]],
                "alternatives": [{k: row[k] for k in ("action", "actuator_id", "params", "status", "reason_codes",
                                                        "resource_id", "queue_priority", "competing_decision_id",
                                                        "reading_ids")}
                                 for row in decision["responses"]],
                "twin_reported_phase": explanation["twin_reported_phase"],
                "lifecycle": explanation["lifecycle"],
            }
            digest = hashlib.sha256(canonical({**summary, "alternatives": [
                {k: v for k, v in row.items() if k != "reading_ids"} for row in summary["alternatives"]
            ]})).hexdigest()
            if self._reported.get(key) != digest:
                self._reported[key] = digest
                refs = {row["reading_id"] for row in explanation["evidence"]}
                refs.update(ref for row in decision["responses"] for ref in row["reading_ids"])
                self.record("response_plan_updated", "CIVIS evaluated provisional responses from current evidence.",
                            refs=sorted(refs), decision_id=key, **summary)
