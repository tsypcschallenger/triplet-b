"""Who is near a pedestrian, found through a grid instead of by asking everyone.

The pedestrian step wants, for each person, the others within 6 m in both axes, in the order the pedestrians
are kept in, as they stand when that person's turn comes (earlier people have already moved). The grid is made
at the start of the step, with cells twice the radius, so the 3 x 3 cells around a person hold everyone within
the radius as long as nobody has moved more than MAX_SHIFT_M since; the check against the live positions is the
same as the full scan's. Should anybody move further (a person pushed back onto a walkway) the index stops
being trusted and the rest of the step looks at everyone, as before.
"""
from __future__ import annotations

import math

RADIUS_M = 6.0
CELL_M = 2 * RADIUS_M
MAX_SHIFT_M = (CELL_M - RADIUS_M) / 2


class NearbyIndex:
    def __init__(self, pedestrians: list) -> None:
        self._peds = pedestrians
        self._start = [(p.force.x, p.force.y) for p in pedestrians]
        self._cells: dict[tuple[int, int], list[int]] = {}
        for i, (x, y) in enumerate(self._start):
            self._cells.setdefault((math.floor(x / CELL_M), math.floor(y / CELL_M)), []).append(i)
        self._trusted = True

    def moved(self, i: int) -> None:
        """Tell the index person i has just moved."""
        if self._trusted:
            x, y = self._start[i]
            f = self._peds[i].force
            if math.hypot(f.x - x, f.y - y) > MAX_SHIFT_M:
                self._trusted = False

    def near(self, i: int) -> list:
        """The force states of everyone but person i within RADIUS_M in both axes, in pedestrian order."""
        me = self._peds[i].force
        if self._trusted:
            cx, cy = math.floor(self._start[i][0] / CELL_M), math.floor(self._start[i][1] / CELL_M)
            ids = sorted(j for gx in (cx - 1, cx, cx + 1) for gy in (cy - 1, cy, cy + 1) for j in self._cells.get((gx, gy), ()))
        else:
            ids = range(len(self._peds))
        return [
            other.force for j in ids
            if j != i and abs((other := self._peds[j]).force.x - me.x) < RADIUS_M and abs(other.force.y - me.y) < RADIUS_M
        ]
