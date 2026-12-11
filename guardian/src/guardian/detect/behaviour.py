"""Stage 7, behaviour and volume. Emergency calls are the main denial-of-service surface against dispatch:
the Twin forwards at most 2 calls per incident and 5 per zone per minute, so an honest feed stays under
GUARDIAN_CALLS_PER_ZONE_MIN. A reused call_id is hard; one caller flooding is hard; a burst of calls with no
camera, CCTV, fire or water evidence in the zone is soft. Any sensor reporting much faster than its cadence
(flooding) is soft, then hard after GUARDIAN_FLOODING_STRIKES in a row.
"""
from __future__ import annotations

from typing import Any

from guardian.detect import Context, Finding, rule


def check(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    if not ctx.schema_ok or ctx.stype is None or ctx.ts is None:
        return []
    out = _flooding(reading, ctx)
    if ctx.stype.name == "emergency_call":
        out += _calls(reading, ctx)
    return out


def _flooding(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    rec, stype = ctx.sensor, ctx.stype
    interval = stype.cadence_s or stype.min_interval_s
    if rec is None or interval is None or rec.last_signed_ts is None or reading.get("sequence_reset") is True:
        return []
    if stype.cadence_exempt and all(reading["value"].get(k) == v for k, v in stype.cadence_exempt.items()):
        return []
    gap = ctx.ts - rec.last_signed_ts
    if gap >= rule(ctx, "flooding_factor") * interval:
        return []
    strikes = rec.fast_strikes + 1
    message = f"reports every {gap:.1f}s, its cadence is {interval:.0f}s"
    if strikes >= rule(ctx, "flooding_strikes"):
        return [Finding("sensor_flooding", message + f" ({strikes} times in a row)", hard=True)]
    return [Finding("sensor_flooding", message, penalty=rule(ctx, "flooding_penalty"))]


def _calls(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    v, mem, zone, out = reading["value"], ctx.memory, reading.get("zone_id"), []
    if mem.call_id_seen(v["call_id"]):
        out.append(Finding("call_id_reused", f"call_id {v['call_id'][:40]} was already used", hard=True))
    in_zone = mem.calls_in_zone(zone, ctx.ts, 60.0) + 1
    by_caller = mem.calls_by_caller(v["caller_id"], ctx.ts, 60.0) + 1
    corroborated = mem.evidence_within(zone, ctx.ts, rule(ctx, "call_corroboration_s"))
    if in_zone > rule(ctx, "calls_per_zone_min"):
        message = f"{in_zone} calls from {zone} in the last minute (limit {rule(ctx, 'calls_per_zone_min')})"
        if corroborated and by_caller == 1:   # a first-time caller about a corroborated incident: let it through, flagged
            out.append(Finding("call_flood", message + ", this caller is new and the zone has evidence", penalty=rule(ctx, "call_burst_penalty")))
        else:
            out.append(Finding("call_flood", message, hard=True))
    if by_caller > rule(ctx, "calls_per_caller_min"):
        out.append(Finding("caller_flood", f"caller {v['caller_id'][:40]} called {by_caller} times in a minute", hard=True))
    if in_zone >= rule(ctx, "call_burst") and not corroborated:
        out.append(Finding("call_uncorroborated", f"{in_zone} calls from {zone} with no camera, CCTV, fire or water evidence",
                           penalty=rule(ctx, "call_burst_penalty")))
    return out
