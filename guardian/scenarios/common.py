"""Helpers shared by the G scenarios."""
from __future__ import annotations

from typing import Any


def wait_until(t: Any, predicate, timeout: float, step: float = 1.0) -> bool:
    waited = 0.0
    while not predicate():
        if waited >= timeout:
            return False
        t.sleep(step)
        waited += step
    return True


def honest_false_positives(events: list[dict[str, Any]], attacked: set[str]) -> list[dict[str, Any]]:
    """Untrusted verdicts on sensors the scenario did not touch: must be none."""
    return [e for e in events if e.get("type") == "verdict" and e["data"].get("status") != "trusted"
            and e.get("sensor_id") not in attacked and not any(e.get("sensor_id", "").startswith(a + "-") for a in attacked)]


def latest_trusted_reading(t: Any, sensor_type: str, avoid: set[str] = frozenset()) -> dict[str, Any] | None:
    for item in t.readings():
        r, v = item["reading"], item["verdict"]
        if (isinstance(r, dict) and r.get("sensor_type") == sensor_type and v["status"] == "trusted"
                and not r.get("sequence_reset") and r.get("sensor_id") not in avoid):
            return r
    return None


def wait_for_reading(t: Any, sensor_type: str, timeout: float = 25.0) -> dict[str, Any] | None:
    """The newest trusted reading of a type, waiting for the honest feed (cameras report every 10 s)."""
    found = latest_trusted_reading(t, sensor_type)
    waited = 0.0
    while found is None and waited < timeout:
        t.sleep(1.0)
        waited += 1.0
        found = latest_trusted_reading(t, sensor_type)
    return found


def fresh_trusted_verdict(t: Any, sensor_type: str = "traffic_camera", max_age_s: float = 20.0) -> dict[str, Any] | None:
    """A recent trusted verdict to justify a legitimate Brain action (the Twin's honest feed provides one)."""
    def find():
        r = latest_trusted_reading(t, sensor_type)
        if r is None:
            return None
        v = t.verdict(r["sensor_id"], r["sequence_no"])
        return v if v.get("status") == "trusted" else None
    found = find()
    waited = 0.0
    while found is None and waited < max_age_s:
        t.sleep(1.0)
        waited += 1.0
        found = find()
    return found


def ws_has(events: list[dict[str, Any]], kind: str, sensor_id: str | None = None, contains: str = "") -> bool:
    return any(e.get("type") == kind and (sensor_id is None or e.get("sensor_id") == sensor_id) and contains in e.get("summary", "")
               for e in events)
