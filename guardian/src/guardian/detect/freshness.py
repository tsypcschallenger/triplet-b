"""Stage 3, freshness and replay (hard). sequence_no strictly increases per sensor. `sequence_reset: true`
(the Twin's first reading after a restart) is accepted only with a timestamp strictly newer than the last
accepted one; resets that come too often or right after a healthy reading are soft-suspect. The same
(sensor, sequence_no) with a different payload is tamper evidence. Messages keep `sequence_no`.
"""
from __future__ import annotations

from typing import Any

from guardian.detect import Context, Finding, rule


def check(reading: dict[str, Any], ctx: Context) -> list[Finding]:
    rec, seq, ts = ctx.sensor, reading.get("sequence_no"), ctx.ts
    if rec is None or rec.last_seq is None or not isinstance(seq, int):
        return []
    out: list[Finding] = []
    if reading.get("sequence_reset") is not True:
        seen_hash = ctx.memory.payload_hash(reading.get("sensor_id"), rec.epoch, seq)
        if seen_hash is not None and seen_hash != ctx.extra.get("payload_hash"):
            out.append(Finding("tamper_duplicate", f"sequence_no {seq} already seen with a different payload", hard=True))
    if reading.get("sequence_reset") is True and seq > rule(ctx, "reset_max_seq"):
        out.append(Finding("sequence_gap", f"sequence_reset at sequence_no {seq}: a restarted Twin numbers from 1", hard=True))
        return out
    if reading.get("sequence_reset") is True:
        if ts is None or rec.last_ts is None or ts <= rec.last_ts:
            out.append(Finding("replay", f"sequence_reset with a timestamp not newer than the last accepted one "
                                         f"(sequence_no {seq}): replay", hard=True))
            return out
        recent = [t for t in rec.resets if ts - t <= rule(ctx, "reset_window_s")]
        if len(recent) >= rule(ctx, "reset_max_per_window"):
            out.append(Finding("reset_flood", f"{len(recent) + 1} sequence resets in {rule(ctx, 'reset_window_s'):.0f}s",
                               penalty=rule(ctx, "reset_penalty")))
        elif ts - rec.last_ts < rule(ctx, "reset_min_gap_s"):
            out.append(Finding("reset_suspicious", f"sequence reset {ts - rec.last_ts:.1f}s after a healthy reading",
                               penalty=rule(ctx, "reset_penalty")))
        return out
    if seq <= rec.last_seq:
        out.append(Finding("replay", f"sequence_no not increasing ({seq} <= {rec.last_seq}): replay or reorder", hard=True))
    elif ts is not None and rec.last_ts is not None and seq - rec.last_seq > _max_gap(ctx, ts - rec.last_ts):
        out.append(Finding("sequence_gap", f"sequence_no jumped from {rec.last_seq} to {seq} in {ts - rec.last_ts:.0f}s", hard=True))
    elif ts is not None and rec.last_ts is not None and ts < rec.last_ts - 1.0:
        out.append(Finding("replay", f"timestamp older than the last accepted reading (sequence_no {seq}): reorder", hard=True))
    return out


def _max_gap(ctx: Context, elapsed_s: float) -> float:
    interval = (ctx.stype.cadence_s or ctx.stype.min_interval_s or 1.0) if ctx.stype else 1.0
    return rule(ctx, "seq_gap_base") + rule(ctx, "seq_gap_per_s_factor") * max(0.0, elapsed_s) / interval
