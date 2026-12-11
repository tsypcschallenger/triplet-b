"""Stage 4, range and type sanity. Each registry field may carry hard_min/hard_max (physically impossible
beyond: hard) and soft_min/soft_max (possible but unusual: a small penalty). Runs only on a schema-valid value.
"""
from __future__ import annotations

from typing import Any

from guardian.detect import Context, Finding, rule


def check(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    if not ctx.schema_ok or ctx.stype is None:
        return []
    out: list[Finding] = []
    for name, spec in ctx.stype.fields.items():
        v = reading["value"].get(name)
        if spec["type"] not in ("int", "float") or not isinstance(v, (int, float)):
            continue
        if "hard_min" in spec and v < spec["hard_min"] or "hard_max" in spec and v > spec["hard_max"]:
            out.append(Finding("out_of_range", f"value.{name}={v} outside the physical range "
                                               f"[{spec.get('hard_min')}, {spec.get('hard_max')}]", hard=True))
        elif "soft_min" in spec and v < spec["soft_min"] or "soft_max" in spec and v > spec["soft_max"]:
            out.append(Finding("near_limit", f"value.{name}={v} beyond its usual range", penalty=rule(ctx, "near_limit_penalty")))
    return out
