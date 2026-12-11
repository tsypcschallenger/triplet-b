"""HMAC canonicalisation: we verify the parsed object exactly as the Twin's Python serialised it."""
import json

from dialect import sign
from guardian.signing import keys_equal, reading_hmac, reading_signature_ok, sign_verdict, verdict_signature_ok


def _env(value):
    env = {"contract_version": "1.0", "sensor_id": "wl-dip-2-3", "sensor_type": "water_level", "zone_id": "zone-dip-2-3",
           "timestamp": "2026-12-07T10:00:07.450Z", "sequence_no": 42, "value": value, "sequence_reset": False}
    env["hmac"] = sign(env, "k")
    return env


def test_float_edge_cases_survive_a_json_round_trip():
    for value in ({"level_m": 1.0}, {"level_m": 0.1}, {"level_m": 0.30000000000000004}, {"level_m": 1e-7},
                  {"level_m": 12345678901234567890}, {"level_m": -0.0}, {"level_m": "é ünïcode"}):
        env = json.loads(json.dumps(_env(value)))          # what arrives over HTTP, parsed
        assert reading_signature_ok(env, "k"), value
        assert reading_hmac(env, "k") == env["hmac"]


def test_int_and_float_are_different_payloads():
    env = _env({"level_m": 1.0})
    env["value"]["level_m"] = 1
    assert not reading_signature_ok(env, "k")


def test_wrong_key_missing_or_odd_hmac():
    env = _env({"level_m": 0.5})
    assert not reading_signature_ok(env, "other")
    assert not reading_signature_ok({**env, "hmac": 5}, "k")
    assert not reading_signature_ok({k: v for k, v in env.items() if k != "hmac"}, "k")


def test_verdict_provenance_round_trip():
    v = sign_verdict({"verdict_id": "verdict-00001", "status": "trusted", "trust_score": 0.97}, "g")
    assert v["provenance"]["signed_by"] == "guardian"
    assert verdict_signature_ok(json.loads(json.dumps(v)), "g")
    assert not verdict_signature_ok({**v, "status": "untrusted"}, "g")


def test_keys_equal_is_open_only_with_no_key():
    assert keys_equal(None, "") and keys_equal("x", "x")
    assert not keys_equal(None, "x") and not keys_equal("y", "x")
