"""Each detection stage alone, with honest and attack inputs."""
from __future__ import annotations

from pathlib import Path

import pytest

from dialect import HONEST, Dialect
from guardian.config import DEFAULT_CONFIG_DIR, load_rules
from guardian.detect import Context, Finding, authenticity, behaviour, dynamics, freshness, physics, ranges, schema, scoring
from guardian.registry import Registry
from guardian.trust.state import CityMemory, SensorRecord

RULES = load_rules(DEFAULT_CONFIG_DIR, env={})
REGISTRY = Registry.load(Path(DEFAULT_CONFIG_DIR) / "registry.json")
NOW = 1_800_000_000.0


def ctx(sensor=None, memory=None, **kw):
    from guardian.topology import Topology
    return Context(now=NOW, rules=RULES, registry=REGISTRY, topology=Topology(), memory=memory or CityMemory(RULES), sensor=sensor, **kw)


def env(kind, ts=NOW, **value):
    sid, zone, base = HONEST[kind]
    return Dialect().envelope(sid, kind, zone, {**base, **value}, ts, reset=False)


def prepared(reading, c):
    """Runs schema + authenticity as the service does before the later stages."""
    schema.check(reading, c)
    authenticity.check(reading, c, "dev-only-hmac-key")
    return c


@pytest.mark.parametrize("kind", sorted(HONEST))
def test_every_registered_type_passes_schema_when_honest(kind):
    c = ctx()
    assert schema.check(env(kind), c) == [] and c.schema_ok


def test_schema_rejects_extra_missing_and_wrong_fields():
    e = env("water_level")
    assert any(f.code == "schema_invalid" and f.hard for f in schema.check({**e, "extra": 1}, ctx()))
    assert any(f.code == "schema_invalid" for f in schema.check({k: v for k, v in e.items() if k != "zone_id"}, ctx()))
    assert any(f.code == "schema_mismatch" for f in schema.check({**e, "value": {"level_m": 0.1, "x": 1}}, ctx()))
    assert any(f.code == "schema_mismatch" for f in schema.check({**e, "value": {"level_m": "high"}}, ctx()))
    assert any(f.code == "contract_version" for f in schema.check({**e, "contract_version": "2.0"}, ctx()))
    assert any(f.code == "unknown_type" for f in schema.check({**e, "sensor_type": "power_meter"}, ctx()))
    assert any(f.code == "unknown_sensor" for f in schema.check({**e, "sensor_id": "zz-9"}, ctx()))
    assert any(f.code == "type_mismatch" for f in schema.check({**e, "sensor_id": "cam-n2"}, ctx()))
    call = env("emergency_call", incident_type="alien")
    assert any(f.code == "schema_mismatch" for f in schema.check(call, ctx()))


def test_a_real_citys_zone_ids_are_known_air_quality_sensors():
    """The Twin names a real city's air-quality sensors after its grid zones (aq-zone-r00-c01), not aq-zone-01."""
    e = env("air_quality")
    for sid in ("aq-zone-r00-c01", "aq-zone-r12-c03", "aq-zone-01"):
        assert not any(f.code in ("unknown_sensor", "type_mismatch") for f in schema.check({**e, "sensor_id": sid}, ctx())), sid
    for sid in ("aq-zone-", "aq-zone-R00 C01", "aq-zone-r00_c01", "aq-zone-r00-c01/../x"):
        assert any(f.code == "unknown_sensor" for f in schema.check({**e, "sensor_id": sid}, ctx())), sid


def test_schema_clock_skew():
    assert any(f.code == "clock_skew" for f in schema.check(env("water_level", ts=NOW - 600), ctx()))
    assert schema.check(env("water_level", ts=NOW - 60), ctx()) == []


def test_authenticity():
    e = env("traffic_camera")
    c = ctx()
    assert authenticity.check(e, c, "dev-only-hmac-key") == [] and c.hmac_ok
    e["value"]["vehicle_count"] = 99
    found = authenticity.check(e, c, "dev-only-hmac-key")
    assert found[0].hard and "HMAC" in found[0].message and not c.hmac_ok


def test_freshness_replay_reset_and_tamper():
    rec = SensorRecord("wl-dip-2-3", last_seq=5, last_ts=NOW - 5)
    e = Dialect().envelope("wl-dip-2-3", "water_level", "zone-dip-2-3", {"level_m": 0.0}, NOW, sequence_no=5, reset=False)
    c = prepared(e, ctx(rec))
    got = freshness.check(e, c)
    assert got and got[0].hard and "sequence_no" in got[0].message
    ok = Dialect().envelope("wl-dip-2-3", "water_level", "zone-dip-2-3", {"level_m": 0.0}, NOW, sequence_no=6, reset=False)
    assert freshness.check(ok, prepared(ok, ctx(rec))) == []
    reset = Dialect().envelope("wl-dip-2-3", "water_level", "zone-dip-2-3", {"level_m": 0.0}, NOW, sequence_no=1, reset=True)
    assert freshness.check(reset, prepared(reset, ctx(rec))) == []          # newer timestamp: a Twin restart
    old_reset = Dialect().envelope("wl-dip-2-3", "water_level", "zone-dip-2-3", {"level_m": 0.0}, NOW - 60, sequence_no=1, reset=True)
    assert freshness.check(old_reset, prepared(old_reset, ctx(rec)))[0].code == "replay"
    mem = CityMemory(RULES)
    mem.remember_signed({"sensor_id": "wl-dip-2-3", "sequence_no": 6}, 0, "other-digest")
    c = prepared(ok, ctx(rec, mem))
    c.extra["payload_hash"] = "this-digest"
    assert any(f.code == "tamper_duplicate" for f in freshness.check(ok, c))


def test_reset_rate_limit_is_soft():
    rec = SensorRecord("wl-dip-2-3", last_seq=5, last_ts=NOW - 1)
    rec.resets.extend([NOW - 100, NOW - 50, NOW - 20])
    e = Dialect().envelope("wl-dip-2-3", "water_level", "zone-dip-2-3", {"level_m": 0.0}, NOW, sequence_no=1, reset=True)
    got = freshness.check(e, prepared(e, ctx(rec)))
    assert got[0].code == "reset_flood" and not got[0].hard


def test_ranges():
    for kind, field, bad in (("traffic_camera", "congestion_score", 1.5), ("air_quality", "aqi", 900.0), ("water_level", "level_m", -0.1),
                             ("cctv_anomaly", "confidence", 1.2), ("traffic_camera", "vehicle_count", -1)):
        e = env(kind, **{field: bad})
        assert any(f.code == "out_of_range" and f.hard for f in ranges.check(e, prepared(e, ctx()))), (kind, field)
    near = env("water_level", level_m=1.6)
    got = ranges.check(near, prepared(near, ctx()))
    assert got[0].code == "near_limit" and not got[0].hard


def test_dynamics_soft_then_hard_and_honest_wobble_tolerated():
    rec = SensorRecord("cam-n2", last_value={"vehicle_count": 4, "avg_speed_kmh": 24.0, "congestion_score": 0.2}, last_value_ts=NOW - 3)
    jump = env("traffic_camera", congestion_score=0.9)
    first = dynamics.check(jump, prepared(jump, ctx(rec)))
    assert first[0].code == "congestion_jump" and not first[0].hard
    rec.prev_anomalies = frozenset({"congestion_jump"})
    assert dynamics.check(jump, prepared(jump, ctx(rec)))[0].hard
    rec2 = SensorRecord("cam-n2", last_value={"vehicle_count": 4, "avg_speed_kmh": 24.0, "congestion_score": 0.2}, last_value_ts=NOW - 10)
    wobble = env("traffic_camera", congestion_score=0.45)   # 0.025/s: inside the Twin's 0.03/s
    assert dynamics.check(wobble, prepared(wobble, ctx(rec2))) == []


def _memory_with_rain(rain: float, ts: float = NOW - 5) -> CityMemory:
    mem = CityMemory(RULES)
    mem.remember_trusted("rain_gauge", {"sensor_id": "rain-dip-2-3", "zone_id": "zone-03", "value": {"rainfall_mm_h": rain}}, ts, RULES)
    return mem


def test_physics_fake_flood_and_real_flood():
    rec = SensorRecord("wl-dip-2-3", last_value={"level_m": 0.0}, last_value_ts=NOW - 5)
    fake = env("water_level", level_m=1.8)
    c = prepared(fake, ctx(rec, _memory_with_rain(0.0)))
    c.extra["dynamics_codes"] = {"water_jump"}
    got = physics.check(fake, c)
    assert got[0].code == "physics_no_rain" and got[0].hard
    real = env("water_level", level_m=0.3)
    assert physics.check(real, prepared(real, ctx(rec, _memory_with_rain(42.0)))) == []
    slow = env("water_level", level_m=0.06)       # slow rise, no rain: soft first
    assert not physics.check(slow, prepared(slow, ctx(rec, _memory_with_rain(0.0))))[0].hard


def test_physics_flow_vs_level():
    mem = CityMemory(RULES)
    mem.remember_trusted("water_level", {"sensor_id": "wl-dip-2-3", "zone_id": "zone-dip-2-3", "value": {"level_m": 0.0}}, NOW, RULES)
    e = env("flow_meter", flow_rate_m3s=2.0)
    assert physics.check(e, prepared(e, ctx(SensorRecord("flow-dip-2-3"), mem)))[0].code == "physics_flow_dry"


def test_physics_air_smoke_and_fire():
    spike = env("air_quality", aqi=260.0, smoke=False)
    assert physics.check(spike, prepared(spike, ctx(SensorRecord("aq-zone-01"))))[0].code == "physics_aqi_no_smoke"
    mem = CityMemory(RULES)
    mem.remember_trusted("building_fire", {"sensor_id": "fire-bld-01-03", "zone_id": "zone-01", "value": HONEST["building_fire"][2]}, NOW - 30, RULES)
    assert physics.check(spike, prepared(spike, ctx(SensorRecord("aq-zone-01"), mem))) == []   # smoke drifts: a fire explains it
    cold = env("building_fire", temp_c=20.0, co2_ppm=420.0)
    assert physics.check(cold, prepared(cold, ctx()))[0].code == "physics_fire_incoherent"
    assert physics.check(env("building_fire"), prepared(env("building_fire"), ctx())) == []


def test_physics_unit_status_is_warn_level_unless_strict():
    e = env("unit_status")
    got = physics.check(e, prepared(e, ctx()))
    assert got[0].code == "unit_unknown_incident" and not got[0].hard
    assert physics.check(e, prepared(e, ctx(strict_unit_check=True)))[0].hard


def test_behaviour_calls():
    mem = CityMemory(RULES)
    d = Dialect()
    for i in range(8):
        mem.remember_call({"zone_id": "zone-03", "value": {"call_id": f"c{i}", "caller_id": f"p{i}"}}, NOW - 10)
    e = d.envelope("caller-ped3", "emergency_call", "zone-03", {"call_id": "c-new", "incident_type": "crime", "caller_id": "p99"}, NOW)
    assert any(f.code == "call_flood" and f.hard for f in behaviour.check(e, prepared(e, ctx(memory=mem))))
    dup = d.envelope("caller-ped4", "emergency_call", "zone-01", {"call_id": "c1", "incident_type": "crime", "caller_id": "p50"}, NOW)
    assert any(f.code == "call_id_reused" for f in behaviour.check(dup, prepared(dup, ctx(memory=mem))))
    quiet = d.envelope("caller-ped5", "emergency_call", "zone-01", {"call_id": "c-ok", "incident_type": "medical", "caller_id": "p51"}, NOW)
    assert behaviour.check(quiet, prepared(quiet, ctx(memory=mem))) == []


def test_behaviour_flooding():
    rec = SensorRecord("wl-dip-2-3", last_signed_ts=NOW - 1)
    e = env("water_level")
    e["sequence_reset"] = False
    got = behaviour.check(e, prepared(e, ctx(rec)))
    assert got[0].code == "sensor_flooding" and not got[0].hard
    rec.fast_strikes = 2
    assert behaviour.check(e, prepared(e, ctx(rec)))[0].hard


def test_scoring():
    assert scoring.score([], 0.6) == ("trusted", 1.0, [])
    status, value, reasons = scoring.score([Finding("a", "x", penalty=0.3), Finding("b", "y", penalty=0.2)], 0.6)
    assert status == "untrusted" and value == 0.5 and reasons[-1].startswith("low_trust")
    status, value, _ = scoring.score([Finding("h", "z", hard=True)], 0.6)
    assert status == "untrusted" and value <= 0.2
    assert scoring.score([Finding("s", "w", penalty=0.1)], 0.6)[0] == "trusted"


def test_freshness_forged_sequence_jump():
    rec = SensorRecord("aq-zone-01", last_seq=120, last_ts=NOW - 10)
    d = Dialect()
    jump = d.envelope("aq-zone-01", "air_quality", "zone-01", {"aqi": 30.0, "smoke": False}, NOW, sequence_no=100_120, reset=False)
    assert freshness.check(jump, prepared(jump, ctx(rec)))[0].code == "sequence_gap"
    normal = d.envelope("aq-zone-01", "air_quality", "zone-01", {"aqi": 30.0, "smoke": False}, NOW, sequence_no=125, reset=False)
    assert freshness.check(normal, prepared(normal, ctx(rec))) == []
    big_reset = d.envelope("aq-zone-01", "air_quality", "zone-01", {"aqi": 30.0, "smoke": False}, NOW, sequence_no=50_000, reset=True)
    assert freshness.check(big_reset, prepared(big_reset, ctx(rec)))[0].code == "sequence_gap"
    after_downtime = SensorRecord("aq-zone-01", last_seq=120, last_ts=NOW - 86400)    # a Guardian down for a day
    late = d.envelope("aq-zone-01", "air_quality", "zone-01", {"aqi": 30.0, "smoke": False}, NOW, sequence_no=120 + 8640, reset=False)
    assert freshness.check(late, prepared(late, ctx(after_downtime))) == []
