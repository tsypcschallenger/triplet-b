"""Sensor trust state machine, containment hysteresis and release, persistence across a Guardian restart, the Twin
being down, and reconciliation with the Twin's GET /quarantine."""
from __future__ import annotations

import asyncio

from dialect import HONEST, Dialect


def cam(dialect, clock, **value):
    sid, zone, base = HONEST["traffic_camera"]
    return dialect.envelope(sid, "traffic_camera", zone, {**base, **value}, clock.t)


def test_healthy_suspect_contained_probation_healthy(guardian, dialect, clock, twin):
    assert guardian.judge(cam(dialect, clock))["status"] == "trusted"
    rec = guardian.records["cam-n2"]
    assert rec.state == "HEALTHY"
    first = cam(dialect, clock)
    replayed = dict(first)
    guardian.judge(first)
    for _ in range(2):
        clock.t += 1
        guardian.judge(replayed)                    # replay: signed, untrusted
    assert rec.state == "SUSPECT"
    clock.t += 1
    guardian.judge(replayed)
    assert rec.state == "CONTAINED" and guardian.containment.is_contained("cam-n2-cctv")
    asyncio.run(guardian.containment.flush())
    assert twin.blocked == {"cam-n2": "isolate"}
    clock.t += guardian.rules["quarantine_hold_s"] + 1
    guardian.liveness_tick()
    assert rec.state == "PROBATION"
    for _ in range(guardian.rules["probation_readings"]):
        clock.t += 10
        assert guardian.judge(cam(dialect, clock))["status"] == "trusted"
    assert rec.state == "HEALTHY"
    asyncio.run(guardian.containment.flush())
    assert twin.blocked == {}


def test_relapse_on_probation_doubles_the_hold(guardian, dialect, clock):
    guardian.containment.contain("cam-n2", "isolate_sensor", "test")
    clock.t += guardian.rules["quarantine_hold_s"] + 1
    guardian.liveness_tick()
    bad = cam(dialect, clock)
    bad["value"]["congestion_score"] = 7.0          # out of range, re-signed below
    from dialect import sign
    bad["hmac"] = sign(bad)
    guardian.judge(bad)
    info = guardian.containment.contained["cam-n2"]
    assert info["hold_s"] == 2 * guardian.rules["quarantine_hold_s"]


def test_unsigned_junk_never_contains_an_honest_sensor(guardian, dialect, clock):
    for _ in range(10):
        bad = cam(dialect, clock)
        bad["hmac"] = "0" * 64
        guardian.judge(bad)
        clock.t += 0.5
    assert not guardian.containment.contained


def test_stale_is_reported_not_contained_and_never_for_events_or_contained(guardian, dialect, clock):
    guardian.judge(cam(dialect, clock))
    sid, zone, value = HONEST["emergency_call"]
    guardian.judge(dialect.envelope(sid, "emergency_call", zone, value, clock.t))
    guardian.containment.contain("wl-dip-2-3", "isolate_sensor", "test")
    clock.t += 26
    guardian.liveness_tick()
    assert guardian.records["cam-n2"].state == "STALE"
    assert guardian.records[sid].state == "HEALTHY"
    assert guardian.records["wl-dip-2-3"].state == "CONTAINED"
    assert not guardian.containment.is_contained("cam-n2")


def test_guardian_restart_keeps_sequence_numbers_and_containment(make_guardian, dialect, clock):
    g1 = make_guardian()
    first = cam(dialect, clock)
    g1.judge(first)
    g1.containment.contain("aq-zone-01", "isolate_sensor", "test")
    g1.save_state()
    g2 = make_guardian()
    clock.t += 1
    replay = g2.judge(dict(first, sequence_reset=False) | {"hmac": __import__("dialect").sign(dict(first, sequence_reset=False))})
    assert replay["status"] == "untrusted" and any("sequence_no" in r for r in replay["reasons"])
    assert g2.containment.is_contained("aq-zone-01") and g2.records["aq-zone-01"].state == "CONTAINED"
    next_id = g2.judge(cam(dialect, clock))["verdict_id"]
    assert int(next_id.split("-")[1]) > 2                 # verdict ids keep counting: old trust_refs stay unique


def test_twin_restart_sequence_reset_is_accepted(guardian, dialect, clock):
    for _ in range(3):
        assert guardian.judge(cam(dialect, clock))["status"] == "trusted"
        clock.t += 10
    restarted = Dialect()                             # a new Twin process: numbers start again, reset flag on
    v = guardian.judge(restarted.envelope("cam-n2", "traffic_camera", "zone-03", dict(HONEST["traffic_camera"][2]), clock.t))
    assert v["status"] == "trusted"
    clock.t += 10
    assert guardian.judge(restarted.envelope("cam-n2", "traffic_camera", "zone-03", dict(HONEST["traffic_camera"][2]), clock.t))["status"] == "trusted"


def test_twin_down_containment_is_queued_then_delivered(guardian, twin):
    twin.down = True
    guardian.containment.contain("cam-n5", "isolate_sensor", "test")
    assert asyncio.run(guardian.containment.flush()) == 0 and len(guardian.containment.queue) == 1
    assert guardian.containment.twin_up is False
    assert any(m["type"] == "error" and "unreachable" in m["summary"] for m in guardian.bus.ring)
    twin.down = False
    assert asyncio.run(guardian.containment.flush()) == 1 and twin.blocked == {"cam-n5": "isolate"}
    assert any(m["type"] == "system" and "reachable" in m["summary"] for m in guardian.bus.ring)


def test_reconcile_adopts_and_releases(guardian, twin):
    twin.blocked = {"cam-n5": "quarantined"}
    asyncio.run(guardian.containment.reconcile())
    assert guardian.containment.is_contained("cam-n5")
    twin.blocked = {}
    asyncio.run(guardian.containment.reconcile())
    assert not guardian.containment.is_contained("cam-n5") and guardian.records["cam-n5"].state == "PROBATION"


def test_flow_meter_is_contained_by_its_water_level_id(guardian, twin):
    guardian.containment.contain("flow-dip-2-3", "isolate_sensor", "test")
    asyncio.run(guardian.containment.flush())
    assert twin.blocked == {"wl-dip-2-3": "isolate"} and guardian.containment.is_contained("flow-dip-2-3")


def test_brain_down_does_not_affect_the_guardian(make_guardian, dialect, clock):
    g = make_guardian(brain_events_url="http://brain.invalid:1/api/events")
    assert g.judge(cam(dialect, clock))["status"] == "trusted"


def test_threat_levels(guardian, clock):
    assert guardian.threat.evaluate(clock.t, 0) == "GREEN"
    assert guardian.threat.evaluate(clock.t, 1) == "AMBER"
    assert guardian.threat.evaluate(clock.t, 3) == "RED"
    assert any(m["type"] == "system" and "threat level" in m["summary"] for m in guardian.bus.ring)


def test_a_device_the_twin_does_not_know_stays_contained_here(guardian, twin):
    guardian.containment.contain("caller-nobody", "isolate_sensor", "test")
    asyncio.run(guardian.containment.flush())
    assert twin.blocked == {} and guardian.containment.contained["caller-nobody"]["twin_refused"]
    asyncio.run(guardian.containment.reconcile())
    assert guardian.containment.is_contained("caller-nobody")
    assert any(m["type"] == "error" and "unknown_device" in m["summary"] for m in guardian.bus.ring)


def test_operator_trust_rebaselines_a_desynchronised_sequence(guardian, dialect, clock):
    guardian.judge(cam(dialect, clock))
    guardian.records["cam-n2"].last_seq = 10**6          # e.g. a forged number accepted by an older build
    clock.t += 10
    assert guardian.judge(cam(dialect, clock))["status"] == "untrusted"
    guardian.overrule("cam-n2", True, "re-baseline")
    clock.t += 10
    assert guardian.judge(cam(dialect, clock))["status"] == "trusted"
