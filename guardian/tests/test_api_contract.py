"""Response shapes, error codes, limits, the WebSocket stream and the /v1/actuator-calls audit matrix."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from conftest import OPS, TWIN_KEY_HEADER, post, wait_for
from dialect import HONEST
from guardian.main import create_app
from guardian.signing import verdict_signature_ok


def honest(dialect, clock, kind="traffic_camera", **value):
    sid, zone, base = HONEST[kind]
    return dialect.envelope(sid, kind, zone, {**base, **value}, clock.t)


def test_verdict_shape_and_signature(client, guardian, dialect, clock):
    v = post(client, honest(dialect, clock))[0]["verdict"]
    assert set(v) == {"verdict_id", "reading_ref", "status", "trust_score", "reasons", "ts", "expires_at", "provenance"}
    assert v["status"] in ("trusted", "untrusted", "unknown") and 0 <= v["trust_score"] <= 1
    assert v["ts"].endswith("Z") and v["expires_at"] > v["ts"]
    assert verdict_signature_ok(v, guardian.settings.guardian_hmac_key)
    assert client.get(f"/v1/verdicts/{v['verdict_id']}").json() == v
    assert client.get("/v1/verdicts/verdict-424242").status_code == 404
    assert client.get("/verdicts?limit=5").json()["verdicts"][-1]["verdict_id"] == v["verdict_id"]


def test_verdict_request_latest_and_unknown(client, dialect, clock):
    v = post(client, honest(dialect, clock))[0]["verdict"]
    latest = client.post("/v1/verdicts/request", json={"sensor_id": "cam-n2", "sequence_no": None}).json()
    assert latest["verdict_id"] == v["verdict_id"]
    unknown = client.post("/v1/verdicts/request", json={"sensor_id": "cam-n9", "sequence_no": None}).json()
    assert unknown["status"] == "unknown" and unknown["reasons"] == ["no_verdict"] and unknown["trust_score"] == 0.0
    assert client.post("/v1/verdicts/request", json={"sequence_no": 1}).status_code == 422


def test_brain_key_enforced_only_when_configured(make_guardian):
    g = make_guardian(require_brain_key=True)
    with TestClient(create_app(g.settings, guardian=g)) as c:
        assert c.post("/v1/verdicts/request", json={"sensor_id": "cam-n2"}).status_code == 401
        assert c.post("/v1/verdicts/request", json={"sensor_id": "cam-n2"}, headers={"X-API-Key": "dev-only-brain-key"}).status_code == 200


def test_batch_limit_and_bad_body(client):
    assert client.post("/v1/readings", json=[{}] * 1001, headers=TWIN_KEY_HEADER).status_code == 413
    bad = client.post("/v1/readings", content=b"{not json", headers={**TWIN_KEY_HEADER, "Content-Type": "application/json"})
    assert bad.status_code == 400 and bad.json()["error"] == "schema_invalid"
    assert client.post("/v1/readings", json=[], headers=TWIN_KEY_HEADER).json() == {"results": []}
    unauthorized = client.post("/v1/readings", json=[])
    assert unauthorized.status_code == 401 and unauthorized.json()["detail"]["error"] == "auth_required"


def test_every_malformed_item_gets_an_untrusted_verdict(client, dialect, clock):
    good = honest(dialect, clock)
    cases = [{**good, "extra": 1}, {**good, "contract_version": "0.9"}, {**good, "sensor_type": "power_meter"},
             {**good, "sequence_no": "7"}, {**good, "timestamp": "yesterday"}, {**good, "value": [1]}, {**good, "sensor_id": 5}]
    for result in post(client, cases):
        assert result["verdict"]["status"] == "untrusted"


def test_websocket_auth_and_reading_before_verdict(client, dialect, clock):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/v1/ws/timeline") as ws:
            ws.receive_text()
    with client.websocket_connect("/v1/ws/timeline", headers=TWIN_KEY_HEADER) as ws:
        post(client, honest(dialect, clock))
        first, second = json.loads(ws.receive_text()), json.loads(ws.receive_text())
        assert first["type"] == "reading" and first["data"]["sensor_type"] == "traffic_camera"
        assert second["type"] == "verdict" and second["data"]["status"] == "trusted" and second["data"]["verdict_id"]
        for m in (first, second):
            assert set(m) == {"type", "ts", "sensor_id", "zone_id", "actuator_id", "summary", "data"}


def test_slow_websocket_client_is_dropped_not_waited_for(guardian, dialect, clock):
    queue = guardian.bus.subscribe()                 # a client that never reads
    guardian.bus.queue_size = 5
    for i in range(guardian.bus.queue_size * 2 + 2000):
        guardian.bus.publish("system", f"event {i}")
    assert queue not in guardian.bus._clients and guardian.bus.dropped_clients == 1


def test_operator_endpoints_need_the_key(client):
    for path in ("/api/identity", "/api/readings", "/api/sensors", "/api/threat", "/api/audit"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=OPS).status_code == 200
    assert client.get("/health").json()["status"] == "ok"
    assert "events" in client.get("/events").json()
    assert "<html" in client.get("/").text.lower()


def test_sensors_lists_the_whole_topology(client):
    rows = {r["sensor_id"]: r for r in client.get("/api/sensors", headers=OPS).json()["sensors"]}
    assert {"cam-n2", "aq-zone-01", "rain-dip-2-3", "wl-dip-2-3", "flow-dip-2-3", "fire-bld-01-01", "unit-amb1"} <= set(rows)
    assert {"type", "zone_id", "state", "sequence_no", "last_seen", "trust", "overruled", "cut_off"} <= set(rows["cam-n2"])


# ---- the /v1/actuator-calls audit matrix ----------------------------------------------------------

def _call(call_id, trust_ref, action="dispatch_unit", **params):
    params = params or {"unit_type": "ambulance", "station_id": "hospital", "incident_id": "inc-1"}
    return {"call_id": call_id, "actuator_id": "dispatch-hospital", "action": action, "params": params, "zone_id": "zone-03",
            "requesting_layer": "brain", "trust_ref": trust_ref, "justification": "test", "incident_id": "inc-1"}


@pytest.fixture
def trusted_ref(client, dialect, clock):
    return post(client, honest(dialect, clock))[0]["verdict"]["verdict_id"]


def test_audit_allows_and_forwards_unchanged(client, twin, trusted_ref):
    answer = client.post("/v1/actuator-calls", json=_call("b1", trusted_ref)).json()
    assert answer["status"] == "ok" and answer["unit_id"] == "amb1" and answer["eta_s"] == 13.8
    assert answer["audit"]["decision"] == "allowed" and answer["audit"]["call_id"] == "b1"
    (sent,) = twin.actions("dispatch_unit")
    assert sent["requesting_layer"] == "brain" and sent["params"]["station_id"] == "hospital" and sent["trust_ref"] == trusted_ref


@pytest.mark.parametrize("mutate,code", [
    (lambda c, r: {**c, "trust_ref": None}, "trust_ref_missing"),
    (lambda c, r: {**c, "trust_ref": "verdict-77777"}, "trust_ref_unknown"),
    (lambda c, r: {**c, "action": "open_valve"}, "unsupported_action"),
    (lambda c, r: {**c, "requesting_layer": "guardian"}, "schema_invalid"),
    (lambda c, r: {k: v for k, v in c.items() if k != "call_id"}, "schema_invalid"),
])
def test_audit_denials(client, twin, trusted_ref, mutate, code):
    answer = client.post("/v1/actuator-calls", json=mutate(_call("b2", trusted_ref), trusted_ref)).json()
    assert answer["status"] == "rejected" and answer["reason"].startswith(code) and answer["audit"]["decision"] == "denied"
    assert twin.actions("dispatch_unit") == []


def test_audit_untrusted_expired_contained_and_station(client, guardian, twin, dialect, clock, trusted_ref):
    bad = honest(dialect, clock)
    bad["value"]["vehicle_count"] = 50
    untrusted = post(client, bad)[0]["verdict"]["verdict_id"]
    assert "trust_ref_untrusted" in client.post("/v1/actuator-calls", json=_call("b3", untrusted)).json()["reason"]
    client.post("/api/sensors/dispatch-hospital/actions", json={"action": "quarantine_device", "reason": "test"}, headers=OPS)
    assert "station_quarantined" in client.post("/v1/actuator-calls", json=_call("b4", trusted_ref)).json()["reason"]
    client.post("/api/sensors/dispatch-hospital/actions", json={"action": "clear_quarantine", "reason": "test"}, headers=OPS)
    client.post("/api/sensors/cam-n2/actions", json={"action": "isolate_sensor", "reason": "test"}, headers=OPS)
    assert "trust_ref_sensor_contained" in client.post("/v1/actuator-calls", json=_call("b5", trusted_ref)).json()["reason"]
    client.post("/api/sensors/cam-n2/actions", json={"action": "clear_quarantine", "reason": "test"}, headers=OPS)
    clock.t += 121
    assert "trust_ref_expired" in client.post("/v1/actuator-calls", json=_call("b6", trusted_ref)).json()["reason"]
    assert twin.actions("dispatch_unit") == []


def test_audit_idempotency_and_conflict(client, twin, trusted_ref):
    first = client.post("/v1/actuator-calls", json=_call("b7", trusted_ref)).json()
    again = client.post("/v1/actuator-calls", json=_call("b7", trusted_ref)).json()
    assert again["audit"]["replayed"] is True and again["status"] == first["status"]
    assert len(twin.actions("dispatch_unit")) == 1
    other = _call("b7", trusted_ref, unit_type="police", station_id="police_station", incident_id="x")
    assert client.post("/v1/actuator-calls", json=other).json()["reason"].startswith("call_id_conflict")


def test_audit_rate_limit_and_abused_station(client, guardian, twin, trusted_ref):
    answers = [client.post("/v1/actuator-calls", json=_call(f"r{i}", trusted_ref)).json() for i in range(13)]
    assert sum(a["status"] == "ok" for a in answers) == guardian.rules["dispatch_per_min"]
    assert all(a["reason"].startswith(("rate_limited", "station_quarantined")) for a in answers[guardian.rules["dispatch_per_min"]:])
    assert wait_for(lambda: twin.blocked.get("dispatch-hospital") == "quarantine")


def test_pump_check_warns_by_default_and_denies_when_strict(make_guardian, dialect, clock):
    for strict in (False, True):
        g = make_guardian(strict_pump_check=strict)
        with TestClient(create_app(g.settings, guardian=g)) as c:
            ref = post(c, honest(dialect, clock, "water_level"))[0]["verdict"]["verdict_id"]
            a = c.post("/v1/actuator-calls", json=_call(f"p{strict}", ref, "set_pump_state", pump_id="pump-2-3", state="on")).json()
            assert (a["audit"]["decision"] == "denied") is strict, a
        dialect.sent.clear()
        dialect.seq.clear()
        clock.t += 1


def test_twin_unreachable_on_forward(client, twin, trusted_ref):
    twin.down = True
    answer = client.post("/v1/actuator-calls", json=_call("b9", trusted_ref)).json()
    assert answer["status"] == "rejected" and answer["reason"] == "twin_unreachable" and answer["audit"]["decision"] == "allowed"
