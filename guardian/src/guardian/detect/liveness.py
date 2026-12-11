"""Stage 8, liveness. Not a per-reading check: a periodic sensor (camera, air, rain, water, flow) that has
reported at least once and then says nothing for stale_factor x cadence + grace is `stale`. Silence is a fault,
not proof of an attack, so a stale sensor is reported (system + alert) but never contained. Event-driven types
and contained sensors (silent by design) are never stale.
"""
from __future__ import annotations

from typing import Any, Iterable

from guardian.registry import Registry


def stale_sensors(records: Iterable[Any], now: float, registry: Registry, rules: dict[str, Any]) -> list[tuple[Any, float]]:
    """(record, seconds silent) for each sensor that just went stale."""
    out = []
    for rec in records:
        stype = registry.get(rec.sensor_type or "")
        if stype is None or not stype.periodic or not stype.cadence_s or rec.last_seen is None:
            continue
        if rec.state in ("CONTAINED", "STALE") or rec.contained_mode:
            continue
        silent = now - rec.last_seen
        if silent > rules["stale_factor"] * stype.cadence_s + rules["stale_grace_s"]:
            out.append((rec, silent))
    return out
