"""Detection quality, measured live: false positive rate, detection rate, time to detect, time to contain.

Ground truth comes from the sender, never from the Guardian's own judgement. A test tool that sends an attack (the
G1 to G7 scenarios, tools/attack_injector.py) names it in the `X-Guardian-Eval: attack:<id>` header. A reading
without that label is counted as honest. The label is read for these figures only: it never reaches the detection
pipeline, so it cannot change a verdict, and a forged label can only skew these figures, never the city.

  false positive rate  honest readings judged untrusted / honest readings
  detection rate       labelled attacks with at least one untrusted verdict / labelled attacks
  time to detect       first untrusted verdict of an attack - arrival of the request with the attack's first reading
  time to contain      the Twin confirming an automatic isolation - the first untrusted verdict of that sensor's
                       episode (an episode ends after EPISODE_QUIET_S without an untrusted verdict); split into the
                       Guardian's decision and the delivery to the Twin
"""
from __future__ import annotations

import re
from collections import OrderedDict, deque
from statistics import median
from typing import Any, Callable, Iterable

from guardian.audit.log import iso

EPISODE_QUIET_S = 60.0
BY_DECISION = {"contained_sensor_reporting", "overruled"}
LABEL = re.compile(r"^attack:[A-Za-z0-9._:-]{1,64}$")


def parse_label(raw: str | None) -> str | None:
    """`attack:<id>` (what the header carries) or None. Anything else is ignored, not an error."""
    raw = (raw or "").strip()
    return raw if LABEL.match(raw) else None


def _stats(values: Iterable[float]) -> dict[str, Any]:
    vals = sorted(values)
    if not vals:
        return {"n": 0, "median_ms": None, "p95_ms": None, "max_ms": None}
    p95 = vals[min(len(vals) - 1, max(0, round(0.95 * len(vals)) - 1))]
    return {"n": len(vals), "median_ms": round(median(vals), 1), "p95_ms": round(p95, 1), "max_ms": round(vals[-1], 1)}


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 6) if whole else None


class Metrics:
    def __init__(self, clock: Callable[[], float]) -> None:
        self.clock = clock
        self.reset()

    def reset(self) -> None:
        self.since = self.clock()
        self.honest = {"readings": 0, "flagged": 0}
        self.attack_readings = {"readings": 0, "flagged": 0}
        self.attacks: OrderedDict[str, dict[str, Any]] = OrderedDict()   # label -> one attack
        self.episodes: dict[str, list[float]] = {}                       # sensor id -> [first untrusted, last untrusted]
        self.pending: dict[str, dict[str, float]] = {}                   # device id -> {detected, decided}
        self.ttc: deque[dict[str, Any]] = deque(maxlen=500)
        self.refused = 0
        self.held_back = 0
        self.false_alarms: deque[dict[str, Any]] = deque(maxlen=50)

    # ---- readings ----
    def note(self, sensor_id: str | None, label: str | None, trusted: bool, verdict: dict[str, Any], trackable: bool,
             arrived: float | None = None) -> None:
        """`arrived`: when the HTTP request carrying the reading came in, so time to detect includes judging the batch."""
        now = self.clock()
        if label:
            self.attack_readings["readings"] += 1
            a = self.attacks.get(label)
            if a is None:
                a = self.attacks[label] = {"attack": label.removeprefix("attack:"), "first": min(now, arrived) if arrived is not None else now, "readings": 0, "flagged": 0,
                                           "detected_at": None, "sensors": set()}
                while len(self.attacks) > 500:
                    self.attacks.popitem(last=False)
            a["readings"] += 1
            if sensor_id and len(a["sensors"]) < 20:
                a["sensors"].add(sensor_id)
            if not trusted:
                self.attack_readings["flagged"] += 1
                a["flagged"] += 1
                if a["detected_at"] is None:
                    a["detected_at"] = now
        elif not trusted and all(str(r).split(":")[0] in BY_DECISION for r in verdict.get("reasons") or ["?"]):
            self.held_back += 1      # an honest reading of a device already cut off or overruled: a decision, not a mistake
        else:
            self.honest["readings"] += 1
            if not trusted:
                self.honest["flagged"] += 1
                self.false_alarms.append({"ts": iso(now), "sensor_id": sensor_id, "verdict_id": verdict.get("verdict_id"),
                                          "reasons": list(verdict.get("reasons") or [])[:3]})
        if not trusted and trackable and sensor_id:
            ep = self.episodes.get(sensor_id)
            if ep is None or now - ep[1] > EPISODE_QUIET_S:
                self.episodes[sensor_id] = [now, now]
                if len(self.episodes) > 5000:
                    self.episodes = {k: v for k, v in self.episodes.items() if now - v[1] <= EPISODE_QUIET_S}
            else:
                ep[1] = now

    # ---- containment ----
    def contain_decided(self, device: str, sensor_ids: Iterable[str]) -> None:
        now = self.clock()
        firsts = [self.episodes[s][0] for s in sensor_ids if s in self.episodes and now - self.episodes[s][1] <= EPISODE_QUIET_S]
        self.pending[device] = {"detected": min(firsts) if firsts else now, "decided": now}

    def contain_confirmed(self, device: str) -> None:
        p = self.pending.pop(device, None)
        if p is None:
            return
        now = self.clock()
        self.ttc.append({"ts": iso(now), "device_id": device, "total_ms": round((now - p["detected"]) * 1000, 1),
                         "decide_ms": round((p["decided"] - p["detected"]) * 1000, 1),
                         "deliver_ms": round((now - p["decided"]) * 1000, 1)})

    def contain_refused(self, device: str) -> None:
        if self.pending.pop(device, None) is not None:
            self.refused += 1

    # ---- the answer ----
    def summary(self) -> dict[str, Any]:
        attacks = list(self.attacks.values())
        detected = [a for a in attacks if a["detected_at"] is not None]
        ttd = [(a["detected_at"] - a["first"]) * 1000 for a in detected]
        recent = [{"attack": a["attack"], "started": iso(a["first"]), "readings": a["readings"], "flagged": a["flagged"],
                   "detected": a["detected_at"] is not None, "sensors": sorted(a["sensors"]),
                   "ttd_ms": round((a["detected_at"] - a["first"]) * 1000, 1) if a["detected_at"] is not None else None}
                  for a in attacks[-20:][::-1]]
        ttc = list(self.ttc)
        return {
            "since": iso(self.since),
            "false_positive": {"honest_readings": self.honest["readings"], "flagged": self.honest["flagged"],
                               "rate": _rate(self.honest["flagged"], self.honest["readings"]),
                               "held_back_by_containment": self.held_back, "recent": list(self.false_alarms)[-10:][::-1]},
            "detection": {"attacks": len(attacks), "detected": len(detected), "rate": _rate(len(detected), len(attacks)),
                          "attack_readings": self.attack_readings["readings"], "flagged_readings": self.attack_readings["flagged"],
                          "reading_rate": _rate(self.attack_readings["flagged"], self.attack_readings["readings"]), "recent": recent},
            "time_to_detect": {**_stats(ttd), "last_ms": round(ttd[-1], 1) if ttd else None},
            "time_to_contain": {**_stats(t["total_ms"] for t in ttc), "last_ms": ttc[-1]["total_ms"] if ttc else None,
                                "decide_median_ms": round(median(t["decide_ms"] for t in ttc), 1) if ttc else None,
                                "deliver_median_ms": round(median(t["deliver_ms"] for t in ttc), 1) if ttc else None,
                                "awaiting_twin": len(self.pending), "refused_by_twin": self.refused, "recent": ttc[-10:][::-1]},
        }
