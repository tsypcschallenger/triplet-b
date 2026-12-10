"""Nearest point lookups on a grid, for maps with thousands of nodes.

`PointIndex.nearest(x, y)` returns what `min(points, key=squared distance)` would: the closest
point, and among equally close ones the first given. It searches rings of cells outwards from
the query's cell and stops once no unsearched cell can hold anything closer.
"""
from __future__ import annotations

import math
from collections.abc import Hashable, Iterable

DEFAULT_CELL_M = 25.0


class PointIndex:
    def __init__(self, points: Iterable[tuple[Hashable, float, float]], cell_m: float = DEFAULT_CELL_M) -> None:
        self._cell = cell_m
        self._cells: dict[tuple[int, int], list[tuple[int, Hashable, float, float]]] = {}
        count = 0
        for order, (key, x, y) in enumerate(points):
            self._cells.setdefault(self._key(x, y), []).append((order, key, x, y))
            count += 1
        self._size = count
        ci = [c[0] for c in self._cells] or [0]
        cj = [c[1] for c in self._cells] or [0]
        self._box = (min(ci), min(cj), max(ci), max(cj))   # the occupied cells

    def __len__(self) -> int:
        return self._size

    def _key(self, x: float, y: float) -> tuple[int, int]:
        return math.floor(x / self._cell), math.floor(y / self._cell)

    def nearest(self, x: float, y: float) -> Hashable:
        if not self._cells:
            raise ValueError("nearest() of an empty index")
        qi, qj = self._key(x, y)
        best: tuple[float, int, Hashable] | None = None
        i0, j0, i1, j1 = self._box
        ring = max(0, i0 - qi, qi - i1, j0 - qj, qj - j1)   # rings closer in hold no occupied cell
        while True:
            for ci, cj in _ring(qi, qj, ring):
                for order, key, px, py in self._cells.get((ci, cj), ()):
                    d2 = (px - x) ** 2 + (py - y) ** 2
                    if best is None or (d2, order) < best[:2]:
                        best = (d2, order, key)
            # every point in a ring further out is at least `ring` whole cells away
            if best is not None and (ring * self._cell) ** 2 > best[0]:
                return best[2]
            if ring >= max(qi - i0, i1 - qi, qj - j0, j1 - qj):   # every occupied cell searched
                return best[2]
            ring += 1


def _ring(ci: int, cj: int, r: int):
    if r == 0:
        yield ci, cj
        return
    for i in range(ci - r, ci + r + 1):
        yield i, cj - r
        yield i, cj + r
    for j in range(cj - r + 1, cj + r):
        yield ci - r, j
        yield ci + r, j
