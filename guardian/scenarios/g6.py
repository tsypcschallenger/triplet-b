"""G6 Fake smoke: an AQI spike with smoke=false and no fire anywhere; a building fire with no heat and no CO2."""
from __future__ import annotations

from scenarios.common import wait_until
from tools.attack_injector import ATTACK_SEQ_OFFSET, Attacker

ID, NAME = "G6", "fake smoke / AQI spike"
AQ, AQ_ZONE = "aq-zone-02", "zone-02"
FIRE, FIRE_ZONE = "fire-bld-02-05", "zone-02"


def run(t, check) -> None:
    atk = Attacker(t.key, t.now)
    check.note("precondition: no building fire within fire_memory_s (smoke drifts: a real fire would explain the spike)")
    last = (t.sensors().get(AQ) or {}).get("sequence_no") or 0
    verdicts = []
    for i, aqi in enumerate([260.0, 280.0, 300.0]):
        (r,) = t.post(atk.aqi_spike(AQ, AQ_ZONE, last + i, [aqi]))
        verdicts.append(r["verdict"])
        t.sleep(0.3)
    check(all(v["status"] == "untrusted" for v in verdicts), "AQI spikes with smoke=false untrusted", [v["reasons"][:2] for v in verdicts])
    check(any(r.startswith("physics_aqi_no_smoke") for v in verdicts for r in v["reasons"]), "reason physics_aqi_no_smoke")
    check(any(("again" in r or "twice" in r or "x the limit" in r) for v in verdicts[1:] for r in v["reasons"]),
          "hard once the spike persists (or is grossly impossible)", [v["reasons"] for v in verdicts[1:]])
    ok = wait_until(t, lambda: AQ in t.twin_quarantine(), timeout=10)
    check(ok, f"{AQ} contained after the hysteresis (3 in 10 s)", t.twin_quarantine())
    (f,) = t.post([atk.cold_fire(FIRE, FIRE_ZONE, ATTACK_SEQ_OFFSET + int(t.now()) % 1000)])
    fv = f["verdict"]
    check(fv["status"] == "untrusted" and any(r.startswith("physics_fire_incoherent") for r in fv["reasons"]),
          "building fire with smoke at 20 C and 421 ppm CO2 untrusted", fv["reasons"])
    ok = wait_until(t, lambda: FIRE in t.twin_quarantine(), timeout=10)
    check(ok, f"{FIRE} isolated at once (signed but physically impossible)")
    answer = t.brain(Attacker.brain_call(f"g6-dispatch-{int(t.now())}", "dispatch_unit", fv["verdict_id"], zone_id=FIRE_ZONE,
                                         unit_type="fire", station_id="fire_station", incident_id="g6-fake"))
    check(answer.get("audit", {}).get("decision") == "denied" and "trust_ref_untrusted" in answer.get("reason", ""),
          "fire dispatch based on it denied", answer.get("reason"))
    t.op_action(AQ, "clear_quarantine", "scenario G6 cleanup")
    t.op_action(FIRE, "clear_quarantine", "scenario G6 cleanup")
