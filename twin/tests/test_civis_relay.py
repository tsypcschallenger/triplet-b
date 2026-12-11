"""twin/tools/integration/civis_relay.py: CIVIS's chosen responses reach the Guardian's audit, nothing else does."""
import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("civis_relay", Path(__file__).resolve().parents[1] / "tools" / "integration" / "civis_relay.py")
relay_mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(relay_mod)


def decision(status="candidate_only"):
    return {"decision_id": "p2-abc", "incident_id": "inc-0001", "reports": [],
            "assessment": {"findings": [{"code": "CASUALTY_REPORTED"}], "evidence": [
                {"reading_id": "r1", "sensor_id": "caller-ped3", "sequence_no": 1, "zone_id": "zone-03", "timestamp": "2026-12-11T16:19:00Z"},
                {"reading_id": "r2", "sensor_id": "cam-n2-cctv", "sequence_no": 4, "zone_id": "zone-03", "timestamp": "2026-12-11T16:19:02Z"},
                {"reading_id": "rX", "sensor_id": "other", "sequence_no": 9, "zone_id": "zone-03", "timestamp": "2026-12-11T16:19:09Z"}]},
            "responses": [{"action": "dispatch_unit", "actuator_id": "dispatch-hospital", "objective": "casualty_response",
                           "params": {"incident_id": "inc-0001", "unit_type": "ambulance", "zone_id": "zone-03"},
                           "status": status, "resource_id": "amb1", "reading_ids": ["r1", "r2"]}]}


class FakeHttp:
    def __init__(self, verdicts, answer):
        self.verdicts, self.answer, self.calls = verdicts, answer, []

    def __call__(self, method, url, body, headers):
        self.calls.append((method, url, body, headers))
        if url.endswith("/phase2/status"):
            return {"incidents": self.status}
        if url.endswith("/v1/verdicts/request"):
            return self.verdicts.get((body["sensor_id"], body["sequence_no"]), {"status": "unknown"})
        if url.endswith("/v1/actuator-calls"):
            return self.answer


def relay(status, verdicts, answer):
    http = FakeHttp(verdicts, answer)
    http.status = status
    return relay_mod.Relay("http://brain", "bkey", "http://guardian", "gkey", http=http, log=lambda m: None), http


def posted(http):
    return [c[2] for c in http.calls if c[1].endswith("/v1/actuator-calls")]


def test_a_chosen_response_goes_to_the_guardian_with_a_trusted_verdict_on_its_evidence():
    r, http = relay([decision()], {("cam-n2-cctv", 4): {"status": "trusted", "verdict_id": "verdict-00042"}},
                    {"status": "ok", "unit_id": "amb1", "audit": {"decision": "allowed"}})
    assert r.once() == 1
    [call] = posted(http)
    assert call["trust_ref"] == "verdict-00042" and call["requesting_layer"] == "brain"
    assert call["action"] == "dispatch_unit" and call["actuator_id"] == "dispatch-hospital" and call["incident_id"] == "inc-0001"
    assert call["params"] == {"incident_id": "inc-0001", "unit_type": "ambulance", "zone_id": "zone-03"}
    assert call["call_id"].startswith("civis-") and "CIVIS decision p2-abc" in call["justification"]
    assert all(c[3].get("X-API-Key") == "gkey" for c in http.calls if "guardian" in c[1])
    assert r.once() == 0   # done: never sent twice


def test_evidence_outside_the_response_is_not_used():
    r, http = relay([decision()], {("other", 9): {"status": "trusted", "verdict_id": "verdict-9"}}, {"status": "ok"})
    assert r.once() == 0 and posted(http) == []


def test_deferred_responses_are_never_sent():
    r, http = relay([decision("deferred")], {("caller-ped3", 1): {"status": "trusted", "verdict_id": "v"}}, {"status": "ok"})
    assert r.once() == 0 and posted(http) == []


def test_no_trusted_verdict_no_call():
    r, http = relay([decision()], {("caller-ped3", 1): {"status": "untrusted", "verdict_id": "v1"}}, {"status": "ok"})
    assert r.once() == 0 and posted(http) == []


def test_a_refusal_on_the_merits_is_final():
    r, http = relay([decision()], {("caller-ped3", 1): {"status": "trusted", "verdict_id": "v1"}},
                    {"status": "rejected", "reason": "no_open_accident_at_incident", "audit": {"decision": "allowed"}})
    for _ in range(3):
        r.once()
    assert len(posted(http)) == 1


def test_an_unreachable_twin_is_tried_again_with_a_new_id_then_given_up():
    r, http = relay([decision()], {("caller-ped3", 1): {"status": "trusted", "verdict_id": "v1"}},
                    {"status": "rejected", "reason": "twin_unreachable"})
    for _ in range(5):
        r.once()
    ids = [c["call_id"] for c in posted(http)]
    assert len(ids) == relay_mod.MAX_ATTEMPTS and len(set(ids)) == relay_mod.MAX_ATTEMPTS


def test_the_call_id_is_stable_per_decision_and_target():
    d = decision()
    assert relay_mod.call_key("p2-abc", d["responses"][0]) == relay_mod.call_key("p2-abc", d["responses"][0])
    other = {**d["responses"][0], "params": {**d["responses"][0]["params"], "unit_type": "police"}}
    assert relay_mod.call_key("p2-abc", other) != relay_mod.call_key("p2-abc", d["responses"][0])
