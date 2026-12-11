"""G2 Replay: an old valid reading is sent again with the same sequence_no; once is not containment, K times is."""
from __future__ import annotations

from scenarios.common import wait_for_reading, wait_until
from tools.attack_injector import Attacker

ID, NAME = "G2", "replay"


def run(t, check) -> None:
    reading = wait_for_reading(t, "traffic_camera")
    check(reading is not None, "a captured trusted camera reading to replay", reading and reading["sensor_id"])
    if reading is None:
        return
    sid = reading["sensor_id"]
    (first,) = t.post([Attacker.replay(reading)])
    v = first["verdict"]
    check(v["status"] == "untrusted" and any("sequence_no" in r for r in v["reasons"]), "replay untrusted, reason names sequence_no", v["reasons"])
    t.sleep(1)
    check(t.sensors()[sid]["state"] != "CONTAINED" and sid not in t.twin_quarantine(), "a single replay does not contain the sensor")
    t.post([Attacker.replay(reading)])
    t.post([Attacker.replay(reading)])
    ok = wait_until(t, lambda: sid in t.twin_quarantine(), timeout=10)
    check(ok, f"after K=3 replays within 10 s {sid} is isolated", t.twin_quarantine())
    original = t.verdict(sid, reading["sequence_no"])
    check(original["status"] == "trusted", "the Brain still gets the original trusted verdict for that (sensor, sequence_no)")
    t.op_action(sid, "clear_quarantine", "scenario G2 cleanup")
