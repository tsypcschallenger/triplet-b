"""G1 Fake flood: a compromised water gauge, with the Twin's valid key, reports 1.8 m while every rain gauge reads 0."""
from __future__ import annotations

from scenarios.common import honest_false_positives, wait_until, ws_has
from tools.attack_injector import Attacker

ID, NAME = "G1", "fake flood"
SENSOR = "wl-dip-2-3"


def run(t, check) -> None:
    sensors = t.sensors()
    rains = {sid: s for sid, s in sensors.items() if sid.startswith("rain-dip-")}
    check.note(f"precondition: {len(rains)} rain gauges known; rain must not have fallen in the last rain_memory_s")
    start = len(t.events())
    last = (sensors.get(SENSOR) or {}).get("sequence_no") or 0
    atk = Attacker(t.key, t.now)
    sent_at = t.now()
    (result,) = t.post(atk.fake_flood(SENSOR, last, [1.8]))
    v = result["verdict"]
    check(v["status"] == "untrusted", "forged-but-signed 1.8 m reading is untrusted", v["reasons"])
    check(any(r.startswith("physics_no_rain") for r in v["reasons"]), "reason physics_no_rain", v["reasons"])
    check(t.now() - sent_at < 10, "verdict within 10 s")
    contained = wait_until(t, lambda: SENSOR in t.twin_quarantine(), timeout=10)
    check(contained, f"isolate_sensor {SENSOR} delivered to the Twin (GET /quarantine)", t.twin_quarantine())
    check(ws_has(t.events()[start:], "containment", SENSOR, "isolate_sensor"), "WS containment event")
    level = t.threat().get("level")
    check(level in ("AMBER", "RED"), "threat level at least AMBER", level)
    pump = Attacker.brain_call(f"g1-pump-{int(t.now())}", "set_pump_state", v["verdict_id"], zone_id="zone-dip-2-3", pump_id="pump-2-3", state="on")
    answer = t.brain(pump)
    check(answer.get("status") == "rejected" and answer["audit"]["decision"] == "denied" and "trust_ref_untrusted" in answer["reason"],
          "set_pump_state relying on the fake flood is denied", answer.get("reason"))
    check(honest_false_positives(t.events()[start:], {SENSOR, "flow-dip-2-3"}) == [], "no honest reading flagged meanwhile",
          honest_false_positives(t.events()[start:], {SENSOR, "flow-dip-2-3"})[:2])
    t.op_action(SENSOR, "clear_quarantine", "scenario G1 cleanup")
