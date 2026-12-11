"""Stage 6, cross-sensor consistency: the physics of the Twin's city.

- water vs rain: a level rising above dry needs rain. One cloud covers the map, so every gauge reads the same
  rain; a flood happens only where a drain is blocked. A rising level while every gauge reads 0 and no rain was
  seen within GUARDIAN_RAIN_MEMORY_S is the fake flood (`physics_no_rain`).
- flow vs level: flow through a dry shaft is incoherent.
- air vs smoke: an AQI spike with smoke=false and no fire anywhere recently is suspect; smoke drifts over the whole
  map, so smoke in a zone without a fire is fine as long as a fire is burning somewhere.
- building fire: temperature and CO2 must agree with the smoke flag; a long fire with flat air nearby is odd.
- camera vs CCTV: a collision while the paired camera shows free flow and nobody called is soft-suspect.
- unit status vs dispatches: an incident no audited dispatch named is warn-level (hard with STRICT_UNIT_CHECK).
"""
from __future__ import annotations

from typing import Any

from guardian.detect import Context, Finding, rule


def suffix(sensor_id: str) -> str:
    """`wl-dip-2-3`, `rain-dip-2-3`, `flow-dip-2-3` -> `2-3` (gauges pair by street, not by zone)."""
    return sensor_id.rsplit("dip-", 1)[-1]


def check(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    if not ctx.schema_ok or ctx.stype is None or ctx.ts is None:
        return []
    fn = {"water_level": _water, "flow_meter": _flow, "air_quality": _air, "building_fire": _fire,
          "cctv_anomaly": _cctv, "unit_status": _unit}.get(ctx.stype.name)
    return fn(reading, ctx) if fn else []


def _persist(ctx: Context, code: str, message: str, penalty: float, escalate: bool = True) -> Finding:
    rec = ctx.sensor
    if escalate and rec is not None and code in rec.prev_anomalies:
        return Finding(code, message + ", again", hard=True)
    return Finding(code, message, penalty=penalty)


def _water(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    level, mem, rec = reading["value"]["level_m"], ctx.memory, ctx.sensor
    if level <= rule(ctx, "dry_level_m"):
        return []
    rain_recent = mem.rain_within(ctx.ts, rule(ctx, "rain_memory_s"))
    paired = mem.latest_value(f"rain-dip-{suffix(reading['sensor_id'])}")
    if rain_recent or (paired is not None and paired.get("rainfall_mm_h", 0) >= rule(ctx, "rain_min_mm_h")):
        return []
    if not mem.rain_observed:
        return []   # no gauge heard yet: nothing to compare against
    last = rec.last_value.get("level_m") if rec is not None and rec.last_value else None
    rising = last is None or level - last > rule(ctx, "rising_m")
    if not rising:
        return [Finding("standing_water_no_rain", f"level {level} m with no rain seen for "
                                                   f"{rule(ctx, 'rain_memory_s'):.0f}s", penalty=rule(ctx, "standing_water_no_rain_penalty"))]
    message = f"water rising to {level} m while every rain gauge reads 0 (no rain for {rule(ctx, 'rain_memory_s'):.0f}s)"
    impossible = bool(ctx.extra.get("dynamics_codes")) or level > ctx.stype.fields["level_m"].get("soft_max", 99)
    if impossible:
        return [Finding("physics_no_rain", message, hard=True)]
    return [_persist(ctx, "physics_no_rain", message, rule(ctx, "dynamics_penalty"))]


def _flow(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    flow = reading["value"]["flow_rate_m3s"]
    level = ctx.memory.latest_value(f"wl-dip-{suffix(reading['sensor_id'])}")
    if flow <= rule(ctx, "flow_min_m3s") or level is None or level.get("level_m", 0) > rule(ctx, "flow_level_max_m"):
        return []
    return [_persist(ctx, "physics_flow_dry", f"flow {flow} m3/s through a dry shaft (level {level.get('level_m')} m)",
                     rule(ctx, "flow_penalty"))]


def _air(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    aqi, smoke, mem = reading["value"]["aqi"], reading["value"]["smoke"], ctx.memory
    fire_recent = mem.fire_within(ctx.ts, rule(ctx, "fire_memory_s"))
    if smoke:
        if fire_recent:
            return []
        return [Finding("smoke_without_fire", "smoke reported with no building fire anywhere on the map",
                        penalty=rule(ctx, "smoke_without_fire_penalty"))]
    if fire_recent:
        return []
    baseline = mem.aqi_baseline.get(reading["sensor_id"])
    spike = aqi > rule(ctx, "aqi_smoke_threshold") or (baseline is not None and aqi - baseline > rule(ctx, "aqi_spike_over_baseline"))
    if not spike:
        return []
    return [_persist(ctx, "physics_aqi_no_smoke", f"AQI {aqi} (baseline {baseline if baseline is not None else 'n/a'}) "
                                                  f"with smoke=false and no fire anywhere", rule(ctx, "aqi_no_smoke_penalty"))]


def _fire(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    v, out = reading["value"], []
    if v["smoke_detected"] and v["temp_c"] < rule(ctx, "fire_min_temp_c") and v["co2_ppm"] < rule(ctx, "fire_min_co2_ppm"):
        out.append(Finding("physics_fire_incoherent", f"smoke detected at {v['temp_c']} C and {v['co2_ppm']} ppm CO2 "
                                                      f"(no heat, no combustion)", hard=True))
    elif not v["smoke_detected"] and v["temp_c"] > rule(ctx, "fire_hot_no_smoke_c"):
        out.append(Finding("fire_hot_no_smoke", f"{v['temp_c']} C with no smoke", penalty=rule(ctx, "fire_incoherent_penalty")))
    if v["smoke_detected"]:
        started = ctx.memory.fire_started.get(reading["sensor_id"])
        aq = ctx.memory.latest_value(f"aq-{reading.get('zone_id')}")
        base = ctx.memory.aqi_baseline.get(f"aq-{reading.get('zone_id')}")
        if (started is not None and ctx.ts - started > rule(ctx, "fire_flat_air_after_s") and aq is not None and base is not None
                and aq.get("aqi", 0) - base < rule(ctx, "fire_flat_air_delta") and not aq.get("smoke")):
            out.append(Finding("fire_air_flat", f"burning for {ctx.ts - started:.0f}s but the zone's air is unchanged",
                               penalty=rule(ctx, "fire_incoherent_penalty")))
    return out


def _cctv(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    if reading["value"]["anomaly_type"] != "collision":
        return []
    camera = ctx.memory.latest_value(reading["sensor_id"].removesuffix("-cctv"))
    if camera is None:
        return []
    free = camera.get("avg_speed_kmh", 0) > rule(ctx, "cctv_normal_speed_kmh") and camera.get("congestion_score", 1) < rule(ctx, "cctv_normal_congestion")
    called = ctx.memory.calls_in_zone(reading.get("zone_id"), ctx.ts, 60.0) > 0
    if free and not called:
        return [Finding("cctv_uncorroborated", "collision reported while the paired camera shows free-flowing traffic and nobody called",
                        penalty=rule(ctx, "cctv_uncorroborated_penalty"))]
    return []


def _unit(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    incident = reading["value"]["incident_id"]
    if ctx.memory.dispatch_known(incident):
        return []
    message = f"unit status for incident {incident[:40]} that no audited dispatch named"
    if ctx.strict_unit_check:
        return [Finding("unit_unknown_incident", message, hard=True)]
    return [Finding("unit_unknown_incident", message, penalty=rule(ctx, "unit_unknown_incident_penalty"))]
