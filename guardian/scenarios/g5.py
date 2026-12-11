"""G5 Emergency-call flood: 60 calls in a minute from one zone, a few phones, one reused call_id."""
from __future__ import annotations

from scenarios.common import wait_until
from tools.attack_injector import Attacker

ID, NAME = "G5", "emergency-call flood"
ZONE = "zone-01"


def run(t, check) -> None:
    atk = Attacker(t.key, t.now)
    known = sorted((s for s in t.twin_sensor_ids() if s.startswith("caller-ped") and s.removeprefix("caller-ped").isdigit()),
                   key=lambda s: int(s.removeprefix("caller-ped")))
    callers = set(known[-6:])         # six phones the Twin knows (it refuses to isolate a device it does not know)
    check(len(callers) == 6, "six known caller phones to compromise", sorted(callers))
    flood = atk.call_flood(ZONE, 60, sorted(callers), prefix=f"g5-{int(t.now())}")
    results = [r["verdict"] for r in t.post(flood)]
    untrusted = [v for v in results if v["status"] != "trusted"]
    check(len(untrusted) >= 50, f"{len(untrusted)}/60 flood calls untrusted (rate limit)", "")
    reasons = {r.split(":")[0] for v in results for r in v["reasons"]}
    check("call_flood" in reasons, "call_flood flagged", sorted(reasons))
    check("caller_flood" in reasons, "caller_flood flagged (one phone calling over and over)")
    check(results[-1]["status"] == "untrusted" and any(r.startswith("call_id_reused") for r in results[-1]["reasons"]),
          "reused call_id untrusted", results[-1]["reasons"])
    check("call_uncorroborated" in reasons, "uncorroborated burst flagged (no camera, CCTV or fire evidence)")
    ok = wait_until(t, lambda: len(callers & set(t.twin_quarantine())) >= 3, timeout=10)
    check(ok, "offending callers isolated at the Twin", sorted(callers & set(t.twin_quarantine())))
    honest = atk.envelope("caller-honest1", "emergency_call", "zone-02",
                          {"call_id": f"g5-honest-{int(t.now())}", "incident_type": "medical", "caller_id": "honest1"}, 1, reset=True)
    (h,) = t.post([honest], attack=False)
    check(h["verdict"]["status"] == "trusted", "an honest call from another zone is still trusted", h["verdict"]["reasons"])
    drain = t.brain(Attacker.brain_call(f"g5-dispatch-{int(t.now())}", "dispatch_unit", untrusted[-1]["verdict_id"], zone_id=ZONE,
                                        unit_type="fire", station_id="fire_station", incident_id="g5-fake"))
    check(drain.get("audit", {}).get("decision") == "denied", "a dispatch justified by a flood call is denied (no unit drained)", drain.get("reason"))
    for c in callers & set(t.twin_quarantine()):
        t.op_action(c, "clear_quarantine", "scenario G5 cleanup")
