"""The spatial indexes give exactly what the full scans they replace gave."""
import math
import random

import pytest

from twin.engine.point_index import PointIndex
from twin.engine.witnesses import Corridors
from twin.world.map import build_two_blocks_graph


@pytest.mark.parametrize("cell_m", [5.0, 25.0, 100.0])
def test_nearest_point_matches_a_full_scan_ties_included(cell_m):
    rng = random.Random(1)
    for _ in range(60):
        # whole-metre coordinates make equally near points common: the first given must win, as with min()
        points = [(k, round(rng.uniform(-500, 500)), round(rng.uniform(-300, 300))) for k in range(rng.randint(1, 150))]
        index = PointIndex(points, cell_m=cell_m)
        for _ in range(40):
            x, y = rng.uniform(-700, 700), rng.uniform(-500, 500)   # on and around the map
            expected = min(points, key=lambda p: (p[1] - x) ** 2 + (p[2] - y) ** 2)[0]
            assert index.nearest(x, y) == expected


def test_a_query_far_off_the_map_still_finds_the_nearest_point():
    points = [("a", 0.0, 0.0), ("b", 100.0, 0.0), ("c", 100.0, 80.0)]
    index = PointIndex(points)
    assert index.nearest(5000.0, 60.0) == "c"
    assert index.nearest(-3000.0, -3000.0) == "a"


def test_an_empty_index_has_no_nearest_point():
    with pytest.raises(ValueError):
        PointIndex([]).nearest(0.0, 0.0)


def _open_by_scan(corridors: Corridors, x: float, y: float) -> bool:
    for ax, ay, bx, by, half in corridors.segments:
        dx, dy = bx - ax, by - ay
        t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1.0)))
        if math.hypot(x - (ax + t * dx), y - (ay + t * dy)) <= half:
            return True
    return False


def test_street_corridors_are_open_exactly_where_a_full_scan_says():
    corridors = Corridors.of(build_two_blocks_graph())
    rng = random.Random(2)
    for _ in range(5000):
        x, y = rng.uniform(-40, 200), rng.uniform(-40, 120)
        assert corridors.open_at(x, y) == _open_by_scan(corridors, x, y)
