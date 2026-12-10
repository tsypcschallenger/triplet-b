from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import new

import pytest

from civis_brain.integration.journal import Journal
from civis_brain.phase2 import BLOCKER, CONTRACT, Phase2State, canonical

NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
KEY = "unit-test-key"


def signed(sensor, kind, value, sequence=1, stamp=NOW, zone="zone-03"):
    row = {"contract_version": CONTRACT, "sensor_id": sensor, "type": kind,
           "zone_id": zone, "timestamp": stamp.isoformat(), "sequence_no": sequence, "value": value}
    row["provenance"] = {"signed_by": "twin", "hmac": new(KEY.encode(), canonical(row), sha256).hexdigest()}
    return row


def page(*rows, stream="twin-first", cursor=None):
    return {"readings": list(rows), "stream_id": stream,
            "next_cursor": len(rows) if cursor is None else cursor}


def runtime(tmp_path):
    state = Phase2State(KEY, Journal(run_log_dir=tmp_path))
    assert not state.accept_page(page())
    state.topology = {"zones": [{"id": "zone-03"}], "facilities": [
        {"unit_type": unit, "actuator_id": f"station-{unit}"} for unit in ("ambulance", "police", "fire")
    ]}
    state.actions = {action: "listed" for action in ("dispatch_unit", "set_barrier_state", "set_pump_state")}
    return state


@pytest.mark.parametrize(("category", "expected"), [
    ("medical", [("dispatch_unit", "ambulance")]),
    ("police", [("dispatch_unit", "police"), ("set_barrier_state", None)]),
    ("fire", [("dispatch_unit", "fire")]),
    ("flood", [("dispatch_unit", "fire"), ("dispatch_unit", "police"), ("set_pump_state", None)]),
])
def test_native_reports_propose_only_supported_response_candidates(tmp_path, category, expected):
    state = runtime(tmp_path)
    row = signed("caller-12", "emergency_call", {"category": category, "incident_id": "inc-7"})
    corroboration = signed("cam-3", "cctv_anomaly", {"anomaly_type": "collision", "incident_id": "inc-7"})
    assert state.accept_page(page(row, corroboration, row), now=NOW)
    candidate, = state.report()["incidents"]
    assert candidate["code"] == BLOCKER
    assert len(candidate["reports"]) == 2
    assert [(r["action"], r["params"].get("unit_type")) for r in candidate["responses"]] == expected
    assert not state.report()["actuation_enabled"]
    logs = "".join(file.read_text() for file in tmp_path.glob("*.jsonl"))
    assert row["provenance"]["hmac"] not in logs and KEY not in logs


def test_restart_and_gap_invalidate_evidence(tmp_path):
    state = runtime(tmp_path)
    row = signed("caller-12", "emergency_call", {"category": "fire", "incident_id": "inc-7"})
    assert state.accept_page(page(row), now=NOW)
    assert state.accept_page(page(cursor=6), now=NOW)
    assert not state.candidates
    assert not state.accept_page(page(row, stream="twin-next", cursor=7), now=NOW)
    assert state.cursor == 0 and state.stream_id == "twin-next"
    assert state.accept_page(page(row, stream="twin-next"), now=NOW)
    assert len(state.candidates) == 1


def test_invalid_or_expired_reports_and_conflicting_zones(tmp_path):
    state = runtime(tmp_path)
    value = {"category": "fire", "incident_id": "inc-7"}
    wrong = signed("caller-12", "emergency_call", value)
    wrong["zone_id"] = "changed-after-signing"
    old = signed("caller-13", "emergency_call", value, stamp=NOW - timedelta(seconds=31))
    assert state.accept_page(page(wrong, old), now=NOW)
    assert not state.candidates
    valid = signed("caller-12", "emergency_call", value)
    conflict = signed("caller-13", "emergency_call", value, zone="zone-05")
    assert state.accept_page(page(valid, conflict, cursor=4), now=NOW)
    assert not state.report()["incidents"][0]["responses"]
    assert state.accept_page(page(cursor=4), now=NOW + timedelta(seconds=31))
    assert not state.candidates


def test_telemetry_retains_native_units_and_does_not_create_action(tmp_path):
    state = runtime(tmp_path)
    rows = [signed("traffic-01", "traffic_camera", {"congestion_score": 0.85}),
            signed("water-01", "water_level", {"level_m": 0.6}),
            signed("air-01", "air_quality", {"pm25_ugm3": 12.0})]
    assert state.accept_page(page(*rows), now=NOW)
    report = state.report()
    assert {(r["metric"], r["unit"]) for r in report["telemetry"]} == {
        ("congestion_score", "ratio"), ("level_m", "m"), ("pm25_ugm3", "ug/m3"),
    }
    assert not report["incidents"]


def test_native_run_changes_and_mixed_collision_witnesses(tmp_path):
    state = runtime(tmp_path)
    incident = {"incident_id": "inc-1", "run_id": 2}
    medical = signed("caller-a", "emergency_call", {**incident, "category": "medical"})
    police = signed("caller-b", "emergency_call", {**incident, "category": "police"})
    camera = signed("cam-1", "cctv_anomaly", {**incident, "anomaly_type": "collision"})
    assert state.accept_page(page(medical, police, camera), now=NOW)
    report = state.report()
    assert report["run_id"] == "twin-first-r2"
    candidate, = report["incidents"]
    assert {r["params"].get("unit_type") for r in candidate["responses"]} == {"ambulance", "police", None}
    fire = signed("caller-a", "emergency_call", {**incident, "category": "fire", "run_id": 3}, 2)
    late = signed("caller-b", "emergency_call", {**incident, "category": "police"}, 2)
    assert state.accept_page(page(fire, late, cursor=5), now=NOW)
    report = state.report()
    assert report["run_id"] == "twin-first-r3"
    next_candidate, = report["incidents"]
    assert next_candidate["decision_id"] != candidate["decision_id"]
    assert [r["category"] for r in next_candidate["reports"]] == ["fire"]
