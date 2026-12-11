"""Replays recorded readings through a fresh, in-process Guardian on a fake clock that follows the recording
(each reading is judged at the moment it was received). Used by the honest-baseline regression test and by
record_honest.py to check a fixture. Standard library + the guardian package; no network.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

from guardian.config import Settings
from guardian.service import Guardian


class FakeClock:
    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def replay(rows: Iterable[dict[str, Any]], key: str, topology: dict[str, Any] | None = None,
           **settings: Any) -> tuple[Guardian, list[dict[str, Any]]]:
    """(the Guardian, every verdict in order). rows: {"received_at": epoch, "reading": envelope}."""
    rows = list(rows)
    clock = FakeClock(rows[0]["received_at"] if rows else 0.0)
    g = Guardian(Settings.for_tests(twin_hmac_key=key, **settings), clock=clock)
    if topology:
        g.load_topology(topology, "fixture")
    verdicts = []
    last_batch = None
    for row in rows:
        clock.t = row["received_at"]
        if last_batch is not None and clock.t - last_batch >= 1.0:
            g.liveness_tick()
            g.after_batch()
            last_batch = clock.t
        last_batch = last_batch or clock.t
        verdicts.append(g.judge(row["reading"]))
    g.after_batch()
    return g, verdicts
