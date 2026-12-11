"""The Guardian's verdicts on our readings, counted, so the UI asks for a summary instead of downloading the
timeline (GET /guardian/stats?window=3600).

Counted as the Guardian answers our pushes (partners/guardian_push.py): per minute of wall-clock time, per
sensor type (the Guardian's name for it, as in the envelope) and per verdict status. KEEP_S of minutes are
kept. A summary says from when it really counts (`since`), so a window longer than what was recorded is not
shown as quiet.
"""
from __future__ import annotations

import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any, Callable

BUCKET_S = 60
KEEP_S = 24 * 3600


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class VerdictStats:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._buckets: OrderedDict[int, dict[str, dict[str, int]]] = OrderedDict()   # minute start -> type -> status -> n
        self._started = clock()
        self._last: dict[tuple[str, str], str] = {}   # (zone_id, sensor_id) -> the status of its latest verdict

    def record(self, to: str, envelopes: list[dict[str, Any]], results: list[Any] | None = None,
               failure: str | None = None) -> None:
        """The same call as the outbox's: one batch and the Guardian's answer to it. Only verdicts count."""
        if results is None:
            return
        for envelope, result in zip(envelopes, results):
            verdict = result.get("verdict") if isinstance(result, dict) else None
            if isinstance(verdict, dict):
                status = str(verdict.get("status", "unknown"))
                self.add(envelope.get("sensor_type", "unknown"), status)
                if envelope.get("zone_id") and envelope.get("sensor_id"):
                    self._last[(envelope["zone_id"], envelope["sensor_id"])] = status

    def add(self, sensor_type: str, status: str) -> None:
        now = self._clock()
        start = int(now // BUCKET_S) * BUCKET_S
        bucket = self._buckets.get(start)
        if bucket is None:
            bucket = self._buckets[start] = {}
            while self._buckets and next(iter(self._buckets)) < start - KEEP_S:
                self._buckets.popitem(last=False)
        by_status = bucket.setdefault(sensor_type, {})
        by_status[status] = by_status.get(status, 0) + 1

    def trust_by_zone(self) -> dict[str, tuple[int, int]]:
        """Per zone: (sensors with a verdict, those whose latest verdict was not "trusted")."""
        out: dict[str, tuple[int, int]] = {}
        for (zone, _), status in self._last.items():
            seen, distrusted = out.get(zone, (0, 0))
            out[zone] = (seen + 1, distrusted + (status != "trusted"))
        return out

    def summary(self, window_s: int) -> dict[str, Any]:
        now = self._clock()
        window_s = max(BUCKET_S, min(int(window_s), KEEP_S))
        first = int((now - window_s) // BUCKET_S) * BUCKET_S + BUCKET_S   # the minutes wholly or partly inside it
        by_type: dict[str, dict[str, int]] = {}
        totals: dict[str, int] = {}
        over_time = []
        for start, bucket in self._buckets.items():
            if start < first:
                continue
            minute: dict[str, int] = {}
            for sensor_type, by_status in bucket.items():
                counts = by_type.setdefault(sensor_type, {})
                for status, n in by_status.items():
                    counts[status] = counts.get(status, 0) + n
                    totals[status] = totals.get(status, 0) + n
                    minute[status] = minute.get(status, 0) + n
            over_time.append({"t": _iso(start), **minute})
        for counts in by_type.values():
            counts["total"] = sum(counts.values())
        since = max(now - window_s, self._started)
        return {"window_s": window_s, "since": _iso(since), "covers_window": since <= now - window_s,
                "bucket_s": BUCKET_S, "totals": {**totals, "total": sum(totals.values())}, "by_type": by_type,
                "over_time": over_time}
