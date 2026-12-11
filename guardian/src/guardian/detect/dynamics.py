"""Stage 5, rate of change, per sensor, against its last trusted reading. Twin sensors are windowed means
(sensor_model.py: 60 s camera and air means, 90 s rain mean, a stilling well damped to 0.008 m/s), so an honest
value cannot jump; thresholds keep a 3-4x margin over those limits. A first anomaly is soft; the same anomaly on
the next reading of the sensor too is hard (persistence of 2); a change over dynamics_hard_factor x the limit is hard at once. History is forgotten on a sequence reset, since
the Twin's means restart from the truth after a restart.
"""
from __future__ import annotations

from typing import Any

from guardian.detect import Context, Finding, rule

# type -> [(field, code, absolute jump rule key or None, within-s key or None, rate rule key, only rises)]
CHECKS: dict[str, list[tuple[str, str, str | None, str | None, str, bool]]] = {
    "traffic_camera": [("congestion_score", "congestion_jump", "congestion_jump", "congestion_jump_within_s",
                        "congestion_rate_per_s", False)],
    "water_level": [("level_m", "water_jump", "water_rise_m", "water_rise_within_s", "water_rate_m_s", True)],
    "air_quality": [("aqi", "aqi_spike", None, None, "aqi_rate_per_s", True)],
    "rain_gauge": [("rainfall_mm_h", "rain_jump", None, None, "rain_rate_per_s", True)],
}


def check(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    rec = ctx.sensor
    if not ctx.schema_ok or ctx.stype is None or rec is None or rec.last_value is None or ctx.ts is None:
        return []
    if reading.get("sequence_reset") is True:
        return []
    out: list[Finding] = []
    dt = max(ctx.ts - rec.last_value_ts, 0.5)   # readings within a tick still have a floor of half a second
    for field, code, jump_key, within_key, rate_key, rises_only in CHECKS.get(ctx.stype.name, []):
        new, old = reading["value"].get(field), rec.last_value.get(field)
        if not isinstance(new, (int, float)) or not isinstance(old, (int, float)):
            continue
        delta = new - old if rises_only else abs(new - old)
        jumped = jump_key is not None and dt <= rule(ctx, within_key) and delta > rule(ctx, jump_key)
        too_fast = delta / dt > rule(ctx, rate_key)
        if not (jumped or too_fast):
            continue
        message = f"{field} moved {new - old:+.3g} in {dt:.1f}s (a real {ctx.stype.name} cannot change that fast)"
        factor = rule(ctx, "dynamics_hard_factor")
        gross = (jump_key is not None and dt <= rule(ctx, within_key) and delta > factor * rule(ctx, jump_key)) or delta / dt > factor * rule(ctx, rate_key)
        if gross:
            out.append(Finding(code, message + f", over {factor:g}x the limit", hard=True))
        elif code in rec.prev_anomalies:
            out.append(Finding(code, message + ", twice in a row", hard=True))
        else:
            out.append(Finding(code, message, penalty=rule(ctx, "dynamics_penalty")))
    return out
