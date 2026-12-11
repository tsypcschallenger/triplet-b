"""Forecast and risk: transparent rule-based estimates, computed in the Twin and always labelled as such.

Forecast of the city's congestion (GET /estimates/forecast)
  The history (congestion_history.py) has one point per simulated minute, which is one hour of the city clock
  (engine/decision/situation.py: the clock runs 60 times faster). For a horizon of h city hours:
    trend    a least-squares line through the last TREND_POINTS points, carried h hours on
    profile  this city's mean congestion at the target hour of day, learned over all its runs (CongestionProfile)
    blend    w * trend + (1 - w) * profile, w = exp(-h / TREND_HALF_H): the trend counts near, the profile far;
             the trend alone when the profile has no data for that hour
    band     1.96 * the trend's residual spread, widened with the horizon, plus (1 - w) * the profile's spread
  Nothing with fewer than MIN_POINTS points: there is no trend to speak of.

Risk by place (GET /estimates/risk)
  Per area zone, a weighted sum of four parts, each 0 to 1 (RISK_WEIGHTS):
    incidents  open incidents in the zone, INCIDENTS_FULL of them or more counting fully
    flood      the deepest water at a drain the zone hosts, FLOOD_FULL_M or more counting fully
    congestion the mean congestion of the zone's road cameras (none: 0)
    distrust   the share of the zone's sensors whose last Guardian verdict was not "trusted"
"""
from __future__ import annotations

import json
import logging
import math
import os
from pathlib import Path
from typing import Any

log = logging.getLogger("twin.estimates")

LABEL = "Estimate (rule-based)"
TREND_POINTS = 12
MIN_POINTS = 5
TREND_HALF_H = 3.0
HORIZONS_H = (1, 3, 6)
RISK_WEIGHTS = {"incidents": 0.4, "flood": 0.25, "congestion": 0.2, "distrust": 0.15}
INCIDENTS_FULL = 2
FLOOD_FULL_M = 0.3
PROFILE_FILE = "congestion-profile.json"


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _line(ys: list[float]) -> tuple[float, float, float]:
    """Least squares through (0, y0), (1, y1)...: (value at the last x, slope per step, residual std)."""
    n = len(ys)
    mx, my = (n - 1) / 2, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in range(n))
    slope = sum((x - mx) * (y - my) for x, y in enumerate(ys)) / sxx if sxx else 0.0
    last = my + slope * (n - 1 - mx)
    residuals = [y - (my + slope * (x - mx)) for x, y in enumerate(ys)]
    spread = math.sqrt(sum(r * r for r in residuals) / max(1, n - 2))
    return last, slope, spread


class CongestionProfile:
    """Per city and hour of day: the count, sum and sum of squares of the congestion points seen, over all runs."""

    def __init__(self, folder: str = "") -> None:
        self.path = Path(folder) / PROFILE_FILE if folder else None
        self._cities: dict[str, dict[str, list[float]]] = {}
        if self.path and self.path.exists():
            try:
                self._cities = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                log.warning("ignoring an unreadable congestion profile: %s", exc)

    def add(self, city: str, hour: int, score: float) -> None:
        n, total, squares = self._cities.setdefault(city, {}).get(str(hour), [0, 0.0, 0.0])
        self._cities[city][str(hour)] = [n + 1, total + score, squares + score * score]
        self._save()

    def at(self, city: str, hour: int) -> dict[str, float] | None:
        """The mean and spread at that hour, or None when that hour was never seen."""
        n, total, squares = self._cities.get(city, {}).get(str(hour % 24), [0, 0.0, 0.0])
        if not n:
            return None
        mean = total / n
        return {"mean": mean, "std": math.sqrt(max(0.0, squares / n - mean * mean)), "points": int(n)}

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._cities), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as exc:
            log.warning("could not save the congestion profile: %s", exc)


def forecast(points: list[dict[str, Any]], profile: CongestionProfile, city: str,
             horizons_h: tuple[int, ...] = HORIZONS_H) -> dict[str, Any]:
    method = {"trend_points": TREND_POINTS, "min_points": MIN_POINTS, "trend_weight": f"exp(-h / {TREND_HALF_H})",
              "band": "1.96 x trend residual spread x sqrt(1 + h / n), plus (1 - w) x profile spread"}
    head = {"estimate": True, "label": LABEL, "method": method, "city": city}
    recent = [p for p in points if p.get("congestion_score") is not None][-TREND_POINTS:]
    if len(recent) < MIN_POINTS:
        return {**head, "available": False, "reason": f"needs {MIN_POINTS} points of history, has {len(recent)}",
                "forecast": []}
    last, slope, spread = _line([p["congestion_score"] for p in recent])
    hour = recent[-1].get("city_hour")
    out = []
    for h in horizons_h:
        trend = _clamp(last + slope * h)
        w = math.exp(-h / TREND_HALF_H)
        usual = profile.at(city, hour + h) if hour is not None else None
        value = w * trend + (1 - w) * usual["mean"] if usual else trend
        band = 1.96 * spread * math.sqrt(1 + h / len(recent)) + ((1 - w) * usual["std"] if usual else 0.0)
        out.append({"horizon_h": h, "city_hour": (hour + h) % 24 if hour is not None else None,
                    "congestion_score": round(_clamp(value), 3), "low": round(_clamp(value - band), 3),
                    "high": round(_clamp(value + band), 3), "trend": round(trend, 3), "trend_weight": round(w, 3),
                    "profile": {"mean": round(usual["mean"], 3), "points": usual["points"]} if usual else None})
    return {**head, "available": True, "from_city_hour": hour, "trend_per_h": round(slope, 4), "forecast": out}


def risk(zones: list[dict[str, Any]]) -> dict[str, Any]:
    """`zones`: per area zone its zone_id, open_incidents, flood_depth_m, congestion (or None), sensors and distrusted."""
    out = []
    for z in zones:
        parts = {"incidents": _clamp(z["open_incidents"] / INCIDENTS_FULL),
                 "flood": _clamp(z["flood_depth_m"] / FLOOD_FULL_M),
                 "congestion": _clamp(z["congestion"] or 0.0),
                 "distrust": z["distrusted"] / z["sensors"] if z["sensors"] else 0.0}
        score = sum(RISK_WEIGHTS[k] * v for k, v in parts.items())
        out.append({"zone_id": z["zone_id"], "risk": round(score, 3), "parts": {k: round(v, 3) for k, v in parts.items()},
                    "inputs": {k: z[k] for k in ("open_incidents", "flood_depth_m", "congestion", "sensors", "distrusted")}})
    out.sort(key=lambda r: -r["risk"])
    return {"estimate": True, "label": LABEL, "weights": RISK_WEIGHTS,
            "method": {"incidents_full": INCIDENTS_FULL, "flood_full_m": FLOOD_FULL_M,
                       "distrust": "share of the zone's sensors whose last Guardian verdict was not trusted"},
            "zones": out}
