import math
import random
from dataclasses import dataclass

import pytest

from twin.engine.ped_separation import ITERATIONS, separate


@dataclass
class Body:
    x: float
    y: float


def full_scan(bodies, min_distance):
    """The original: every body against every later one, in order."""
    any_moved = False
    for _ in range(ITERATIONS):
        moved = False
        for i, a in enumerate(bodies):
            for b in bodies[i + 1:]:
                dx, dy = b.x - a.x, b.y - a.y
                if abs(dx) >= min_distance or abs(dy) >= min_distance:
                    continue
                dist = math.hypot(dx, dy)
                if dist >= min_distance:
                    continue
                if dist < 1e-9:
                    dx, dy, dist = 1.0, 0.0, 1.0
                push = (min_distance - dist) / 2 + 1e-4
                nx_, ny_ = dx / dist, dy / dist
                a.x -= nx_ * push
                a.y -= ny_ * push
                b.x += nx_ * push
                b.y += ny_ * push
                moved = True
        if not moved:
            return any_moved
        any_moved = True
    return any_moved


@pytest.mark.parametrize("seed,count,spread", [(1, 60, 6.0), (2, 200, 12.0), (3, 400, 40.0), (4, 300, 8.0), (5, 120, 3.0)])
def test_the_grid_gives_exactly_the_full_scans_result(seed, count, spread):
    rng = random.Random(seed)
    points = [(rng.uniform(0, spread), rng.uniform(0, spread)) for _ in range(count)]
    points += [points[0], points[1]]   # two bodies exactly on others
    a = [Body(x, y) for x, y in points]
    b = [Body(x, y) for x, y in points]
    assert separate(a, 0.6) == full_scan(b, 0.6)
    assert [(p.x, p.y) for p in a] == [(p.x, p.y) for p in b]


def test_no_bodies_and_one_body_are_fine():
    assert separate([], 0.6) is False
    assert separate([Body(0, 0)], 0.6) is False
