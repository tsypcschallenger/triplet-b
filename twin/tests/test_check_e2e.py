"""twin/tools/integration/check_e2e.py: each hop passes only on its own layer's record."""
import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("check_e2e", Path(__file__).resolve().parents[1] / "tools" / "integration" / "check_e2e.py")
e2e = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(e2e)

EVENTS = [{"layer": "twin", "kind": k} for k in ("sim_incident", "emergency_call_reading", "unit_dispatched", "sim_unit_arrived")] \
    + [{"layer": "guardian", "kind": "verdict_issued"}]
LINK = {"links": {"guardian": {"reachable": True, "last_error": None}}}


def snap(trusted, calls, events=(), link=LINK):
    return {"events": list(events), "calls": calls, "connection": link,
            "gstats": {"by_type": {"emergency_call": {"trusted": trusted}}}}


CALL = {"call_id": "civis-1", "action": "dispatch_unit", "actuator_id": "dispatch-hospital", "decision": "allowed", "twin_status": "ok"}
SEEN = {"incidents": {"inc-0001"}, "chosen": {"inc-0001 ambulance"}, "feedback": {"inc-0001 returning"}}


def results(start, end, seen=SEEN):
    return {h.split(" ")[0]: ok for h, ok, _ in e2e.judge(start, end, seen)}


def test_every_hop_passes_on_a_full_chain():
    assert all(results(snap(3, []), snap(5, [CALL], EVENTS)).values())


def test_a_call_from_before_the_run_does_not_count():
    r = results(snap(3, [CALL]), snap(5, [CALL], EVENTS))
    assert not r["6"] and not r["7"]


def test_a_denied_call_fails_the_audit_hop():
    r = results(snap(3, []), snap(5, [{**CALL, "decision": "denied", "twin_status": None}], EVENTS))
    assert not r["6"] and not r["7"]


def test_a_twin_refusal_fails_the_execution_hop():
    r = results(snap(3, []), snap(5, [{**CALL, "twin_status": "rejected"}], EVENTS))
    assert r["6"] and not r["7"]


def test_a_broken_guardian_link_or_no_new_verdict_fails():
    r = results(snap(5, []), snap(5, [CALL], EVENTS, {"links": {"guardian": {"reachable": False, "last_error": "x"}}}))
    assert not r["2"] and not r["3"]


def test_the_brain_hops_need_the_brain_own_report():
    r = results(snap(3, []), snap(5, [CALL], EVENTS), seen={})
    assert not r["4"] and not r["5"] and not r["9"]


def test_brain_progress_keeps_only_runs_after_the_start():
    """The Brain numbers Twin runs its own way (a live reset counts too): only "newer than before the start" is known."""
    seen = {}
    status = {"twin_run_id": 3, "incidents": [{"incident_id": "inc-0001", "assessment": {"lifecycle": "returning"},
                                               "responses": [{"action": "dispatch_unit", "status": "candidate_only", "params": {"unit_type": "ambulance"}}]}]}
    e2e.brain_progress({**status, "twin_run_id": 1}, 1, seen)
    assert seen == {}
    e2e.brain_progress(status, 1, seen)
    assert seen == SEEN


def test_a_fire_reported_by_its_smoke_sensor_passes_the_first_hops():
    fire = [{"layer": "twin", "kind": k} for k in ("sim_fire_started", "building_fire_reading", "unit_dispatched", "sim_unit_arrived")] \
        + [{"layer": "guardian", "kind": "verdict_issued"}]
    start = {**snap(0, []), "gstats": {"by_type": {"building_fire": {"trusted": 3}}}}
    end = {**snap(0, [CALL], fire), "gstats": {"by_type": {"building_fire": {"trusted": 5}}}}
    assert all(results(start, end).values())
