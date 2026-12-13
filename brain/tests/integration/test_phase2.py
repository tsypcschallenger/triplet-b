from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import new

import pytest
from fastapi.testclient import TestClient

from civis_brain.integration.journal import Journal
from civis_brain.operations_brief import build_briefing
from civis_brain.phase2 import BLOCKER, CONTRACT, Phase2State, canonical
from civis_brain.phase2_app import create_app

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
        {"id": f"base-{unit}", "zone_id": "zone-03", "unit_type": unit, "actuator_id": f"station-{unit}"}
        for unit in ("ambulance", "police", "fire")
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
    if category == "fire":
        corroboration = signed("fire-3", "building_fire", {"smoke_detected": True, "incident_id": "inc-7"})
    elif category == "flood":
        corroboration = signed("caller-13", "emergency_call", {"category": category, "incident_id": "inc-7"})
    else:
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


def call(sensor, incident, category, **kwargs):
    return signed(sensor, "emergency_call", {"incident_id": incident, "category": category}, **kwargs)


def test_multi_incident_prioritizes_trapped_people_and_reallocates_when_withdrawn(tmp_path):
    state = runtime(tmp_path)
    state.units = [{"unit_id": "fire-1", "station_id": "base-fire", "unit_type": "fire", "status": "idle"}]
    state.snapshot_time = NOW
    state.action_schemas = {"dispatch_unit": {"type": "object", "required": ["incident_id", "unit_type", "zone_id"]}}
    fire = signed("smoke-1", "building_fire", {"incident_id": "fire-1", "smoke_detected": True})
    assert state.accept_page(page(fire, call("caller-b", "flood-1", "flood"),
                                  call("caller-c", "flood-1", "flood")), now=NOW)
    reports = {i["incident_id"]: i for i in state.report()["incidents"]}
    fire_choice, = reports["fire-1"]["responses"]
    rescue_choice = reports["flood-1"]["responses"][0]
    assert rescue_choice["resource_id"] == "fire-1" and rescue_choice["status"] == "candidate_only"
    assert fire_choice["reason_codes"] == ["RESOURCE_PRIORITIZED_ELSEWHERE"]
    assert fire_choice["competing_decision_id"] == reports["flood-1"]["decision_id"]
    removed = {r["reading_id"] for r in reports["flood-1"]["reports"]}
    alternative, = state.report(without=removed)["incidents"]
    assert alternative["responses"][0]["status"] == "candidate_only"
    assert state.report()["incidents"][0]["responses"][0]["status"] == "deferred"


def test_duplicate_caller_does_not_outweigh_smoke_sensor(tmp_path):
    state = runtime(tmp_path)
    state.units = [{"unit_id": "fire-1", "station_id": "base-fire", "unit_type": "fire", "status": "idle"}]
    state.snapshot_time = NOW
    state.action_schemas = {"dispatch_unit": {"type": "object"}}
    fire = signed("smoke-1", "building_fire", {"incident_id": "fire-1", "smoke_detected": True})
    value = {"incident_id": "flood-1", "category": "flood", "caller_id": "caller-a"}
    first = signed("phone-a", "emergency_call", value)
    again = signed("phone-b", "emergency_call", value)
    assert state.accept_page(page(fire, first, again), now=NOW)
    fire_decision, flood_decision = state.report()["incidents"]
    assert fire_decision["responses"][0]["resource_id"] == "fire-1"
    assert flood_decision["assessment"]["findings"][0]["code"] == "WITNESS_ONLY"
    assert flood_decision["responses"][0]["reason_codes"] == ["RESOURCE_PRIORITIZED_ELSEWHERE"]


def test_flood_uses_a_unique_rising_pump_with_its_own_evidence(tmp_path):
    state = runtime(tmp_path)
    state.topology["facilities"].append({"id": "pump-1", "type": "drainage_pump", "flood_zone_id": "zone-03",
                                         "actuator_id": "pump-station"})
    state.action_schemas["set_pump_state"] = {"type": "object", "required": ["pump_id", "state"]}
    rows = [call("caller-b", "flood-1", "flood")]
    for i in range(3):
        rows.append(signed("wl-1", "water_level", {"level_m": 0.1 + i * 0.03, "pump_id": "pump-1", "pump_on": False},
                           i + 1, NOW - timedelta(seconds=10 - 5*i)))
    rows.append(signed("rain-1", "rainfall", {"mm_per_hr": 22.0}))
    assert state.accept_page(page(*rows), now=NOW)
    report = state.report()
    area, = report["area_assessments"]
    assert area["condition"] == "water_rising" and area["rain_context"]["value"] == 22
    pump = next(r for r in report["incidents"][0]["responses"] if r["action"] == "set_pump_state")
    assert pump["status"] == "candidate_only"
    assert pump["params"] == {"pump_id": "pump-1", "state": "on"}
    assert set(area["reading_ids"]) <= set(pump["reading_ids"])


def test_broad_street_zone_resolves_only_one_advertised_drain(tmp_path):
    state = runtime(tmp_path)
    for number, x in ((1, 20), (2, 80)):
        state.topology["zones"].append({"id": f"zone-dip-{number}", "bounds_m": {
            "x_min": x - 10, "x_max": x + 10, "y_min": 0, "y_max": 10,
        }})
        state.topology["facilities"].append({"id": f"pump-{number}", "type": "drainage_pump",
                                            "zone_id": f"zone-dip-{number}", "flood_zone_id": f"dip-{number}",
                                            "actuator_id": "drainage-pumps-01"})
    state.action_schemas["set_pump_state"] = {"type": "object", "required": ["pump_id", "state"]}
    value = {"incident_id": "flood-1", "category": "flood", "location": {"x": 80, "y": 4}}
    rows = [signed("caller-b", "emergency_call", value)]
    rows.extend(signed(f"wl-dip-{i}", "water_level", {"road_depth_m": 0.1, "pump_id": f"pump-{i}",
                                                      "pump_on": False}, zone=f"zone-dip-{i}") for i in (1, 2))
    assert state.accept_page(page(*rows), now=NOW)
    pump = state.report()["incidents"][0]["responses"][-1]
    assert pump["params"]["pump_id"] == "pump-2"
    disagreement = signed("caller-c", "emergency_call", {**value, "location": {"x": 20, "y": 4}})
    assert state.accept_page(page(disagreement, cursor=4), now=NOW)
    pump = state.report()["incidents"][0]["responses"][-1]
    assert pump["reason_codes"][0] == "DRAINAGE_TARGET_UNCONFIRMED"


def test_stopped_vehicle_does_not_become_a_dispatch_and_conflicting_report_is_explained(tmp_path):
    state = runtime(tmp_path)
    assert state.accept_page(page(
        signed("camera-a", "cctv_anomaly", {"incident_id": "stopped-1", "anomaly_type": "stopped_vehicle"}),
        call("caller-a", "collision-1", "fire", zone="zone-06"),
        signed("camera-b", "cctv_anomaly", {"incident_id": "collision-1", "anomaly_type": "collision"}),
    ), now=NOW)
    stopped, crash = state.report()["incidents"]
    assert stopped["assessment"]["objectives"][0]["id"] == "road_obstruction"
    assert stopped["responses"] == []
    assert crash["assessment"]["location"] == "zone-03"
    assert crash["assessment"]["excluded"][0]["code"] == "DIVERGENT_ZONE"
    assert crash["assessment"]["excluded"][0]["reading_ids"][0] not in crash["responses"][0]["reading_ids"]


def test_unit_progress_survives_old_report_but_does_not_create_another_response(tmp_path):
    state = runtime(tmp_path)
    original = call("caller-a", "med-1", "medical", stamp=NOW - timedelta(seconds=29))
    assert state.accept_page(page(original), now=NOW)
    progress = signed("amb-1", "unit_status", {"incident_id": "med-1", "unit_id": "amb-1",
                                               "state": "on_scene", "unit_type": "ambulance"})
    assert state.accept_page(page(progress, cursor=2), now=NOW + timedelta(seconds=2))
    incident, = state.report()["incidents"]
    assert incident["assessment"]["lifecycle"] == "on_scene"
    assert incident["assessment"]["findings"][0]["code"] == "PROGRESS_ONLY"
    assert incident["responses"] == []


def test_saved_decision_survives_run_reset_as_inactive_history(tmp_path):
    state = runtime(tmp_path)
    assert state.accept_page(page(call("caller-a", "med-1", "medical")), now=NOW)
    incident, = state.report(journal=True)["incidents"]
    key = incident["decision_id"]
    assert not state.accept_page(page(stream="twin-after-reset"), now=NOW)
    assert not state.report()["incidents"]
    assert state.decision_history[key]["run_id"] == "twin-first"
    assert any(row["event"] == "response_plan_updated" for row in state.journal.events)


def test_bad_schema_parameters_and_stale_resources_are_both_explained(tmp_path):
    state = runtime(tmp_path)
    state.units = [{"unit_id": "ambulance-1", "station_id": "base-ambulance", "unit_type": "ambulance", "status": "idle"}]
    state.snapshot_time = NOW - timedelta(seconds=6)
    state.action_schemas["dispatch_unit"] = {"type": "object", "required": ["future_parameter"]}
    assert state.accept_page(page(call("caller-a", "med-1", "medical")), now=NOW)
    incident, = state.report()["incidents"]
    assert incident["responses"][0]["reason_codes"] == ["RESOURCE_STATUS_UNAVAILABLE", "TWIN_PARAMETER_MISMATCH"]


@pytest.mark.parametrize(("selection", "mode"), [
    ({"point_ids": ["p1"]}, "gemini_ranked"), ({"point_ids": ["p9"]}, "rules_fallback"),
    ({"point_ids": ["p1"], "command": "dispatch"}, "rules_fallback"),
])
async def test_explanation_model_can_only_rank_existing_points(tmp_path, selection, mode):
    state = runtime(tmp_path)
    assert state.accept_page(page(call("caller-a", "med-1", "medical")), now=NOW)
    incident, = state.report()["incidents"]

    async def select(_points):
        return selection

    result = await build_briefing(incident, select)
    assert result["mode"] == mode
    assert result["execution_status"] == "blocked"
    assert all(p["text"] for p in result["points"])


def test_incident_desk_and_api_compare_without_mutating_current_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("TWIN_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("TWIN_HMAC_SECRET", KEY)
    monkeypatch.setenv("BRAIN_SCENARIO_KEY", "local-scenario")
    monkeypatch.setenv("CIVIS_LOG_DIR", str(tmp_path))
    monkeypatch.setenv("CIVIS_GEMINI_BRIEFING", "0")
    monkeypatch.setattr("civis_brain.phase2_app.utc_now", lambda: NOW)
    app = create_app()
    state = app.state.phase2
    assert not state.accept_page(page())
    state.topology = {"zones": [{"id": "zone-03"}]}
    camera = signed("cam-1", "cctv_anomaly", {"incident_id": "inc-1", "anomaly_type": "collision"})
    assert state.accept_page(page(call("caller-a", "inc-1", "medical"), camera), now=NOW)
    client = TestClient(app)
    headers = {"Authorization": "Bearer local-scenario"}
    assert "CIVIS Incident Desk" in client.get("/phase2").text
    assert client.get("/phase2/status").status_code == 401
    payload = client.get("/phase2/status", headers=headers).json()
    initial, = payload["incidents"]
    trace = payload["debug"]
    assert [node["node"] for node in trace["nodes"]] == [
        "assess_evidence", "draft_responses", "resolve_resources_and_explain",
    ]
    assert all(node["duration_ms"] >= 0 for node in trace["nodes"])
    assert trace["feed_totals"]["accepted"] == 2
    assert trace["units"] == []  # No fresh resource snapshot in this fixture.
    path = f"/phase2/decisions/{initial['decision_id']}"
    witness, = [r["reading_id"] for r in initial["reports"] if r["category"] == "medical"]
    response = client.post(f"{path}/compare", headers=headers, json={"without_reading_ids": [witness]})
    assert response.status_code == 200
    after = response.json()["comparison"]
    assert [o["id"] for o in after["assessment"]["objectives"]] == ["collision_control"]
    assert client.get("/phase2/status", headers=headers).json()["incidents"] == [initial]
    briefing = client.post(f"{path}/briefing", headers=headers).json()
    assert briefing["mode"] == "rules" and briefing["execution_status"] == "blocked"


def test_debug_trace_empty_graph_uses_early_exit(tmp_path):
    state = runtime(tmp_path)
    result = state.report(NOW, debug=True)
    assert [node["node"] for node in result["debug"]["nodes"]] == ["assess_evidence"]
    assert result["debug"]["nodes"][0]["output_count"] == 0
    assert result["incidents"] == [] and not result["actuation_enabled"]
    assert "debug" not in state.report(NOW)
