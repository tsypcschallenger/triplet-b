"""The city's congestion over the current run, one point per simulated minute, for the UI's last-24-hours chart.

A ring buffer of CAPACITY points (24 hours of simulated time). Each point is the mean of the city congestion
score (EngineCity.traffic) over its minute, with the wall-clock time it was recorded, so the UI can say what
it shows ("since 10:12") and never draws what was not recorded. A new run (another run id, or another Twin
process) starts it again. Saved to a file after every point when a folder is given, and loaded at start, so
the last run's history can still be read after a restart until the new run records its first point.
"""
from __future__ import annotations

import json
import logging
import os
from collections import deque
from pathlib import Path
from typing import Any, Callable

from twin.contract import now_iso

log = logging.getLogger("twin.congestion_history")

CAPACITY = 1440          # one day of minutes
INTERVAL_S = 60.0
FILE_NAME = "congestion-history.json"


class CongestionHistory:
    def __init__(self, folder: str = "", capacity: int = CAPACITY, hour_of: Callable[[float], int] | None = None,
                 on_point: Callable[[dict[str, Any]], None] | None = None) -> None:
        """`hour_of(sim_time_s)`: the city clock's hour then (each point carries it). `on_point(point)`: told of each new point."""
        self.path = Path(folder) / FILE_NAME if folder else None
        self.capacity = capacity
        self.hour_of, self.on_point = hour_of, on_point
        self.run: tuple[str, int] | None = None     # (Twin instance, run id) the points belong to
        self.points: deque[dict[str, Any]] = deque(maxlen=capacity)
        self._minute: int | None = None             # the simulated minute being averaged
        self._sum, self._count = 0.0, 0
        self._load()

    def observe(self, instance: str, run_id: int, sim_time_s: float, score: float | None) -> None:
        """One engine tick's city score. Closes a minute into a point when the next one starts."""
        if (instance, run_id) != self.run:
            self._start(instance, run_id)
        minute = int(sim_time_s // INTERVAL_S)
        if self._minute is not None and minute != self._minute:
            self._close()
        if self._minute is None or minute != self._minute:
            self._minute, self._sum, self._count = minute, 0.0, 0
        if score is None:
            return
        self._sum += score
        self._count += 1

    def as_dict(self) -> dict[str, Any]:
        instance, run_id = self.run or (None, None)
        points = list(self.points)
        return {"instance": instance, "run_id": run_id, "interval_s": INTERVAL_S, "capacity": self.capacity,
                "since": points[0]["ts"] if points else None, "points": points}

    # ---- internals ----------------------------------------------------------------------

    def _start(self, instance: str, run_id: int) -> None:
        self.run = (instance, run_id)
        self.points.clear()
        self._minute, self._sum, self._count = None, 0.0, 0

    def _close(self) -> None:
        if not self._count:
            return
        sim_time_s = self._minute * INTERVAL_S
        point = {"minute": self._minute, "sim_time_s": sim_time_s, "congestion_score": round(self._sum / self._count, 3),
                 "ts": now_iso(), "city_hour": self.hour_of(sim_time_s) if self.hour_of else None}
        self.points.append(point)
        self._save()
        if self.on_point:
            self.on_point(point)

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.as_dict()), encoding="utf-8")
            os.replace(tmp, self.path)   # never a half-written file
        except OSError as exc:   # a full disk must not stop the city
            log.warning("could not save the congestion history: %s", exc)

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self.run = (saved["instance"], saved["run_id"])
            self.points.extend(saved["points"][-self.capacity:])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            log.warning("ignoring an unreadable congestion history: %s", exc)
