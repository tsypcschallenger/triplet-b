"""G4 Sensor silence: a periodic sensor reports at its cadence, then stops. Stale after 2x cadence, reported, never contained."""
from __future__ import annotations

from scenarios.common import wait_until, ws_has
from tools.attack_injector import Attacker

ID, NAME = "G4", "sensor silence"
SENSOR = "rain-dip-9-9"     # a gauge of the registry's pattern the scenario owns (the Twin cannot silence one of its own)


def run(t, check) -> None:
    atk = Attacker(t.key, t.now)
    start = len(t.events())
    base = 1    # numbered from 1 with sequence_reset, like a sensor just started
    for i in range(3):
        (r,) = t.post([atk.envelope(SENSOR, "rain_gauge", "zone-03", {"rainfall_mm_h": 0.0}, base + i, reset=(i == 0))], attack=False)
        check(r["verdict"]["status"] == "trusted", f"heartbeat {i + 1} trusted", r["verdict"]["reasons"])
        t.sleep(10)
    silent_from = t.now()
    stale = wait_until(t, lambda: t.sensors().get(SENSOR, {}).get("state") == "STALE", timeout=40)
    check(stale, f"stale after 2x10 s cadence + grace ({t.now() - silent_from:.0f}s of silence)")
    events = t.events()[start:]
    check(ws_has(events, "system", SENSOR, "stale"), "WS system event")
    check(ws_has(events, "alert", SENSOR, "degraded"), "WS alert event (the Brain is warned of degraded data)")
    check(SENSOR not in t.twin_quarantine() and t.sensors()[SENSOR]["contained"] is None, "not contained: silence is a fault, not an attack")
    (r,) = t.post([atk.envelope(SENSOR, "rain_gauge", "zone-03", {"rainfall_mm_h": 0.0}, base + 3)], attack=False)
    check(r["verdict"]["status"] == "trusted", "recovers: the next reading is trusted")
    check(t.sensors()[SENSOR]["state"] == "HEALTHY", "state back to HEALTHY")
    check(ws_has(t.events()[start:], "system", SENSOR, "reporting again"), "WS system event on recovery")
