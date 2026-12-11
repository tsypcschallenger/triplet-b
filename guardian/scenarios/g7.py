"""G7 Forged or abusive Brain action: missing, unknown, untrusted and expired trust_ref; a dispatch to a quarantined
station; an action flood. Each is denied with a precise reason and never reaches the Twin; a legitimate call passes."""
from __future__ import annotations

from scenarios.common import fresh_trusted_verdict, latest_trusted_reading
from tools.attack_injector import Attacker

ID, NAME = "G7", "forged or abusive Brain action"


def run(t, check) -> None:
    stamp = int(t.now())
    legit = fresh_trusted_verdict(t)
    check(legit is not None, "a fresh trusted verdict from the honest feed", legit and legit["verdict_id"])
    if legit is None:
        return
    issued = t.now()
    ok = t.brain(Attacker.brain_call(f"g7-{stamp}-legit", "dispatch_unit", legit["verdict_id"], unit_type="ambulance",
                                     station_id="hospital", incident_id=f"g7-{stamp}"))
    check(ok.get("audit", {}).get("decision") == "allowed" and ok.get("status") in ("ok", "rejected"),
          "a legitimate dispatch passes the audit and reaches the Twin", {k: ok.get(k) for k in ("status", "unit_id", "reason")})
    denied = {}

    def expect(call_id, call, code, label):
        answer = t.brain(call)
        denied[call_id] = answer
        check(answer.get("status") == "rejected" and answer.get("audit", {}).get("decision") == "denied" and code in answer.get("reason", ""),
              label, answer.get("reason"))

    expect("m", Attacker.brain_call(f"g7-{stamp}-missing", "dispatch_unit", None, unit_type="police", station_id="police_station"),
           "trust_ref_missing", "missing trust_ref denied")
    expect("u", Attacker.brain_call(f"g7-{stamp}-unknown", "dispatch_unit", "verdict-99999999", unit_type="police", station_id="police_station"),
           "trust_ref_unknown", "unknown trust_ref denied")
    reading = latest_trusted_reading(t, "traffic_camera")
    tampered = Attacker(t.key, t.now).tamper(reading, "vehicle_count", 77)
    bad = t.post([tampered])[0]["verdict"]
    expect("t", Attacker.brain_call(f"g7-{stamp}-untrusted", "dispatch_unit", bad["verdict_id"], unit_type="police", station_id="police_station"),
           "trust_ref_untrusted", "untrusted trust_ref denied")
    fresh = fresh_trusted_verdict(t)
    t.op_action("dispatch-police-station", "quarantine_device", "scenario G7: station under suspicion")
    expect("q", Attacker.brain_call(f"g7-{stamp}-quarantined", "dispatch_unit", fresh["verdict_id"], unit_type="police",
                                    station_id="police_station"), "station_quarantined", "dispatch to a quarantined station denied")
    t.op_action("dispatch-police-station", "clear_quarantine", "scenario G7 cleanup")
    flood = [t.brain(Attacker.brain_call(f"g7-{stamp}-flood-{i}", "broadcast_alert", fresh["verdict_id"], message="g7 flood"))
             for i in range(10)]
    limited = [a for a in flood if "rate_limited" in a.get("reason", "")]
    check(len(limited) >= 4, f"action flood: {len(limited)}/10 broadcast_alert calls rate-limited")
    again = t.brain(Attacker.brain_call(f"g7-{stamp}-legit", "dispatch_unit", legit["verdict_id"], unit_type="ambulance",
                                        station_id="hospital", incident_id=f"g7-{stamp}"))
    check(again.get("audit", {}).get("replayed") is True, "same call_id: the first answer comes back, nothing is sent twice")
    wait = max(0.0, 125.0 - (t.now() - issued))
    check.note(f"waiting {wait:.0f}s for the first verdict to pass the 120 s trust_ref grace")
    t.sleep(wait)
    expect("e", Attacker.brain_call(f"g7-{stamp}-expired", "dispatch_unit", legit["verdict_id"], unit_type="ambulance",
                                    station_id="hospital"), "trust_ref_expired", "expired trust_ref denied")
    check(all("twin_status" not in a and a.get("current_state") is None for a in denied.values()),
          "no denied call carries a Twin answer (nothing reached the Twin)")
