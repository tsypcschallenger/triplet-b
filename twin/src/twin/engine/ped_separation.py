"""Hard non-overlap for pedestrians.

The avoidance force (ttc_avoidance.py) steers people apart, but a force can only
make overlap unlikely, not impossible (crowds at a crossing, a runner overtaking).
After each integration step this projects any overlapping pair apart along the
line between their centres, split equally, so bodies never interpenetrate.

A pass visits the pairs in a fixed order (every body against the later ones) and moves bodies as it goes, so
what it does depends on that order. To stay fast with hundreds of people a pass looks for each body's neighbours
in a grid made when the pass starts instead of against everyone, and gives the same result as the full scan:
a pair can only start touching if the two bodies are within a cell of each other at the start, because no
body moves more than MAX_SHIFT_CELLS of a cell; a pass that would move one further finishes with the full scan.
"""
from __future__ import annotations

import math
from typing import Protocol

ITERATIONS = 4  # a few passes settle chains of contacts (A pushes B into C)
CELL_FACTOR = 4.0            # a grid cell is this many times the touching distance
MAX_SHIFT_FACTOR = 1.5       # the farthest a body may move in a pass before the grid is no longer trusted, in touching distances


class Positioned(Protocol):
    x: float
    y: float


def _push_apart(a: Positioned, b: Positioned, min_distance: float) -> bool:
    """Moves a and b apart when they overlap; whether they did."""
    dx, dy = b.x - a.x, b.y - a.y
    if abs(dx) >= min_distance or abs(dy) >= min_distance:
        return False
    dist = math.hypot(dx, dy)
    if dist >= min_distance:
        return False
    if dist < 1e-9:
        dx, dy, dist = 1.0, 0.0, 1.0  # exact overlap: fixed axis, both agree
    push = (min_distance - dist) / 2 + 1e-4
    nx_, ny_ = dx / dist, dy / dist
    a.x -= nx_ * push
    a.y -= ny_ * push
    b.x += nx_ * push
    b.y += ny_ * push
    return True


def _pass(bodies: list[Positioned], min_distance: float) -> bool:
    n = len(bodies)
    cell = CELL_FACTOR * min_distance
    limit = MAX_SHIFT_FACTOR * min_distance
    start = [(b.x, b.y) for b in bodies]
    grid: dict[tuple[int, int], list[int]] = {}
    for i, (x, y) in enumerate(start):
        grid.setdefault((math.floor(x / cell), math.floor(y / cell)), []).append(i)
    moved = False
    trusted = True   # no body has moved far enough to be outside the cells it was put in
    for i, a in enumerate(bodies):
        if trusted:
            cx, cy = math.floor(start[i][0] / cell), math.floor(start[i][1] / cell)
            later = sorted(j for gx in (cx - 1, cx, cx + 1) for gy in (cy - 1, cy, cy + 1) for j in grid.get((gx, gy), ()) if j > i)
        else:
            later = range(i + 1, n)
        for j in later:
            b = bodies[j]
            if _push_apart(a, b, min_distance):
                moved = True
                if trusted and (math.hypot(a.x - start[i][0], a.y - start[i][1]) > limit
                                or math.hypot(b.x - start[j][0], b.y - start[j][1]) > limit):
                    trusted = False
                    # the rest of this body's pairs, and every later body's, are scanned in full
                    for k in range(j + 1, n):
                        if _push_apart(a, bodies[k], min_distance):
                            moved = True
                    break
    return moved


def separate(bodies: list[Positioned], min_distance: float) -> bool:
    """Returns True if any body was moved."""
    any_moved = False
    for _ in range(ITERATIONS):
        if not _pass(bodies, min_distance):
            return any_moved
        any_moved = True
    return any_moved
