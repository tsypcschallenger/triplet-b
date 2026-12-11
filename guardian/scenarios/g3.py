"""G3 Tampered payload: a validly signed reading with one value changed in flight."""
from __future__ import annotations

from scenarios.common import wait_for_reading
from tools.attack_injector import Attacker

ID, NAME = "G3", "tampered payload"


def run(t, check) -> None:
    reading = wait_for_reading(t, "traffic_camera")
    check(reading is not None, "a trusted camera reading to tamper with", reading and reading["sensor_id"])
    if reading is None:
        return
    tampered = Attacker(t.key, t.now).tamper(reading, "vehicle_count", 99)
    (result,) = t.post([tampered])
    v = result["verdict"]
    check(v["status"] == "untrusted" and any("HMAC" in r for r in v["reasons"]), "untrusted with an HMAC mismatch", v["reasons"])
    t.sleep(1)
    sid = reading["sensor_id"]
    check(sid not in t.twin_quarantine(), "no containment: an unsigned forgery cannot get an honest sensor cut off")
    asked = t.verdict(sid, tampered["sequence_no"])
    check(asked["status"] == "untrusted", "the Brain asking for that reading gets untrusted")
