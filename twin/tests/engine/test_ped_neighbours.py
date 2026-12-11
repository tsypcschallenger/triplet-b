import random
from dataclasses import dataclass, field

import pytest

from twin.engine.ped_neighbours import MAX_SHIFT_M, NearbyIndex, RADIUS_M


@dataclass
class Force:
    x: float
    y: float


@dataclass
class Ped:
    force: Force
    id: str = field(default="")


def brute(peds, i):
    me = peds[i].force
    return [o.force for j, o in enumerate(peds) if j != i and abs(o.force.x - me.x) < RADIUS_M and abs(o.force.y - me.y) < RADIUS_M]


@pytest.mark.parametrize("seed,count,spread,step", [(1, 80, 30.0, 0.3), (2, 300, 200.0, 0.3), (3, 150, 15.0, 1.0), (4, 150, 60.0, 5.0)])
def test_the_grid_finds_what_the_full_scan_finds_as_people_move_one_after_another(seed, count, spread, step):
    rng = random.Random(seed)
    peds = [Ped(Force(rng.uniform(0, spread), rng.uniform(0, spread))) for _ in range(count)]
    index = NearbyIndex(peds)
    for i in range(count):
        assert index.near(i) == brute(peds, i)       # in the same order, as people stand when their turn comes
        peds[i].force.x += rng.uniform(-step, step)  # then this person moves (a big step leaves the grid untrusted)
        peds[i].force.y += rng.uniform(-step, step)
        index.moved(i)


def test_a_person_pushed_far_makes_the_index_look_at_everyone():
    peds = [Ped(Force(0.0, 0.0)), Ped(Force(100.0, 0.0))]
    index = NearbyIndex(peds)
    peds[1].force.x = 3.0
    index.moved(1)
    assert peds[1].force.x > 0 and 3.0 > MAX_SHIFT_M - 1
    assert index.near(0) == [peds[1].force]
