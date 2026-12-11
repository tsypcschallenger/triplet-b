"""Stage 1, envelope and schema (hard). The exact field set, field types, contract_version, a timestamp
that parses and sits within GUARDIAN_MAX_SKEW_S of now, a registered type, `value` with exactly the
registry's fields and types, and a sensor id that belongs to the type. A known pattern missing from the
Twin's topology is only soft (`unregistered_sensor`); an id matching nothing is `unknown_sensor` (hard).
Sets ctx.stype, ctx.ts and ctx.schema_ok for the later stages.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from guardian.detect import Context, Finding, rule
from guardian.models import ENVELOPE_FIELDS

_TYPES = {"int": (int,), "float": (int, float), "str": (str,), "bool": (bool,)}


def parse_ts(raw: Any) -> float | None:
    """ISO-8601 UTC with a `Z` (or +00:00) -> epoch seconds; None when it is not one."""
    if not isinstance(raw, str) or not (raw.endswith("Z") or raw.endswith("+00:00")) or len(raw) > 40:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _value_type_ok(kind: str, v: Any) -> bool:
    if kind in ("int", "float") and isinstance(v, bool):
        return False
    if kind == "float" and isinstance(v, float) and v != v:   # NaN never comes from an honest gauge
        return False
    return isinstance(v, _TYPES[kind])


def check(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    out: list[Finding] = []
    keys = set(reading)
    missing = [f for f in ENVELOPE_FIELDS if f not in keys]
    extra = sorted(keys - set(ENVELOPE_FIELDS))
    if missing:
        out.append(Finding("schema_invalid", f"missing field(s) {missing}", hard=True))
    if extra:
        out.append(Finding("schema_invalid", f"unexpected field(s) {extra[:5]}", hard=True))
    if "contract_version" in reading and reading["contract_version"] != ctx.registry.contract_version:
        out.append(Finding("contract_version", f"contract_version mismatch ({str(reading['contract_version'])[:20]} != "
                                               f"{ctx.registry.contract_version})", hard=True))
    sid, stype_name = reading.get("sensor_id"), reading.get("sensor_type")
    if "sensor_id" in reading and (not isinstance(sid, str) or not 0 < len(sid) <= 128):
        out.append(Finding("schema_invalid", "sensor_id must be a string of 1 to 128 characters", hard=True))
        sid = None
    if "zone_id" in reading and not isinstance(reading["zone_id"], str):
        out.append(Finding("schema_invalid", "zone_id must be a string", hard=True))
    seq = reading.get("sequence_no")
    if "sequence_no" in reading and (not isinstance(seq, int) or isinstance(seq, bool) or seq < 0):
        out.append(Finding("schema_invalid", "sequence_no must be a non-negative integer", hard=True))
    if "sequence_reset" in reading and not isinstance(reading["sequence_reset"], bool):
        out.append(Finding("schema_invalid", "sequence_reset must be a boolean", hard=True))
    if "hmac" in reading and not isinstance(reading["hmac"], str):
        out.append(Finding("schema_invalid", "hmac must be a hex string", hard=True))
    if "timestamp" in reading:
        ts = parse_ts(reading["timestamp"])
        if ts is None:
            out.append(Finding("schema_invalid", "timestamp must be ISO-8601 UTC ending in Z", hard=True))
        else:
            ctx.ts = ts
            skew = ts - ctx.now
            if abs(skew) > rule(ctx, "max_skew_s"):
                out.append(Finding("clock_skew", f"timestamp {skew:+.0f}s from the Guardian's clock "
                                                 f"(limit {rule(ctx, 'max_skew_s')}s)", hard=True))
    stype = ctx.registry.get(stype_name) if isinstance(stype_name, str) else None
    if "sensor_type" in reading and stype is None:
        out.append(Finding("unknown_type", f"sensor_type '{str(stype_name)[:40]}' is not in the registry", hard=True))
    ctx.stype = stype
    value = reading.get("value")
    if "value" in reading and not isinstance(value, dict):
        out.append(Finding("schema_invalid", "value must be an object", hard=True))
    elif stype is not None and isinstance(value, dict):
        out += _value(value, stype)
    if stype is not None and isinstance(sid, str):
        out += _identity(reading, sid, stype, ctx)
    ctx.schema_ok = not any(f.hard for f in out)
    return out


def _value(value: dict[str, Any], stype: Any) -> list[Finding]:
    out: list[Finding] = []
    expected = set(stype.fields)
    if set(value) != expected:
        out.append(Finding("schema_mismatch", f"value fields {sorted(value)[:8]} != registry {sorted(expected)} for "
                                              f"{stype.name}", hard=True))
    for name, spec in stype.fields.items():
        if name not in value:
            continue
        v = value[name]
        if not _value_type_ok(spec["type"], v):
            out.append(Finding("schema_mismatch", f"value.{name} must be {spec['type']}", hard=True))
        elif spec["type"] == "str":
            if "enum" in spec and v not in spec["enum"]:
                out.append(Finding("schema_mismatch", f"value.{name} '{v[:30]}' not one of {spec['enum']}", hard=True))
            if len(v) > spec.get("max_len", 256) or not v:
                out.append(Finding("schema_mismatch", f"value.{name} must be 1 to {spec.get('max_len', 256)} characters", hard=True))
    return out


def _identity(reading: dict[str, Any], sid: str, stype: Any, ctx: Context) -> list[Finding]:
    if not stype.matches(sid):
        other = ctx.registry.type_for_id(sid)
        if other is None:
            return [Finding("unknown_sensor", f"sensor id '{sid[:60]}' matches no registered sensor", hard=True)]
        return [Finding("type_mismatch", f"{sid} is a {other.name}, not a {stype.name}", hard=True)]
    topo = ctx.topology
    if not topo.loaded:
        return []
    known = topo.sensors.get(sid)
    if known is None:
        if stype.dynamic_ids:
            return []
        return [Finding("unregistered_sensor", f"{sid} is not in the Twin's topology", penalty=rule(ctx, "unregistered_penalty"))]
    out = []
    if known["type"] != stype.name:
        out.append(Finding("type_mismatch", f"the topology says {sid} is a {known['type']}", hard=True))
    if stype.fixed_zone and known.get("zone_id") and reading.get("zone_id") != known["zone_id"]:
        out.append(Finding("zone_mismatch", f"{sid} sits in {known['zone_id']}, the reading says "
                                            f"{str(reading.get('zone_id'))[:30]}", hard=True))
    return out
