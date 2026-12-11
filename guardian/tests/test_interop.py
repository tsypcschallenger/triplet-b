"""The Twin's interop assertions (twin/tests/test_interop_guardian_mock.py) against the REAL Guardian, speaking the
Twin's dialect through tests/dialect.py (an independent copy of its logic, not an import)."""
import copy

from conftest import OPS, TWIN_KEY_HEADER, post
from dialect import HONEST


def _all_types(dialect, clock):
    return [dialect.envelope(sid, kind, zone, dict(value), clock.t) for kind, (sid, zone, value) in sorted(HONEST.items())]


def test_twin_readings_are_trusted_and_a_verdict_can_be_asked_for_by_pair(client, dialect, clock):
    for env in _all_types(dialect, clock):
        (result,) = post(client, env)
        v = result["verdict"]
        assert v["status"] == "trusted", v
        asked = client.post("/v1/verdicts/request", json={"sensor_id": env["sensor_id"], "sequence_no": env["sequence_no"]}).json()
        assert asked["verdict_id"] == v["verdict_id"]
    assert client.post("/v1/verdicts/request", json={"sensor_id": "cam-n2", "sequence_no": 999}).json()["status"] == "unknown"


def test_a_batch_like_the_twin_sends_is_answered_in_order(client, dialect, clock):
    batch = _all_types(dialect, clock)
    results = post(client, batch)
    assert [r["verdict"]["reading_ref"]["sensor_id"] for r in results] == [e["sensor_id"] for e in batch]


def test_tampered_reading_is_untrusted(client, dialect, clock):
    env = copy.deepcopy(dialect.envelope("cam-n2", "traffic_camera", "zone-03", dict(HONEST["traffic_camera"][2]), clock.t))
    env["value"]["vehicle_count"] = 99
    v = post(client, env)[0]["verdict"]
    assert v["status"] == "untrusted" and any("HMAC" in x for x in v["reasons"])


def test_replay_is_untrusted(client, dialect, clock):
    env = dialect.envelope("cam-n2", "traffic_camera", "zone-03", dict(HONEST["traffic_camera"][2]), clock.t)
    assert post(client, env)[0]["verdict"]["status"] == "trusted"        # first of its sensor: sequence_reset
    again = dict(env, sequence_reset=False)
    again["hmac"] = __import__("dialect").sign(again)
    v = post(client, again)[0]["verdict"]
    assert v["status"] == "untrusted" and any("sequence_no" in x for x in v["reasons"])


def test_malformed_readings_are_answered_one_by_one(client):
    assert post(client, [1, 2])[0]["error"]["error"] == "schema_invalid"
    assert post(client, {"sensor_id": "x"})[0]["verdict"]["status"] == "untrusted"
    mixed = post(client, [{"sensor_id": "x"}, "junk", {}])
    assert "verdict" in mixed[0] and "error" in mixed[1] and "verdict" in mixed[2]


def test_the_twins_key_is_checked(client):
    assert client.post("/v1/readings", json=[]).status_code == 401
    assert client.post("/v1/readings", json=[], headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.post("/v1/readings", json=[], headers=TWIN_KEY_HEADER).status_code == 200


def test_an_operator_can_mark_a_sensor_untrusted_and_restore_it(client, dialect, clock):
    assert client.post("/api/sensors/cam-n2/trust", json={"trust": False, "reason": "looks stuck"}).status_code == 401
    assert client.post("/api/sensors/cam-n2/trust", json={"trust": False, "reason": "looks stuck"}, headers=OPS).json()["overruled"] == "looks stuck"
    cam2 = dialect.envelope("cam-n2", "traffic_camera", "zone-03", dict(HONEST["traffic_camera"][2]), clock.t)
    cam5 = dialect.envelope("cam-n5", "traffic_camera", "zone-03", dict(HONEST["traffic_camera"][2]), clock.t)
    v2, v5 = (r["verdict"] for r in post(client, [cam2, cam5]))
    assert v2["status"] == "untrusted" and "looks stuck" in v2["reasons"][-1]
    assert v5["status"] == "trusted"
    assert client.get("/api/readings", headers=OPS).json()["items"]
    client.post("/api/sensors/cam-n2/trust", json={"trust": True}, headers=OPS)
    clock.t += 10
    cam2 = dialect.envelope("cam-n2", "traffic_camera", "zone-03", dict(HONEST["traffic_camera"][2]), clock.t)
    assert post(client, cam2)[0]["verdict"]["status"] == "trusted"
