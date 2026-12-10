"""Buildings with a real outline: any polygon, not only an axis-aligned box."""
import math

import pytest

from twin.engine.buildings import Building, adjacency

L_SHAPE = [(0, 0), (20, 0), (20, 8), (8, 8), (8, 20), (0, 20)]


def _rotated_square(cx: float, cy: float, side: float, angle: float) -> list[tuple[float, float]]:
    h = side / 2
    c, s = math.cos(angle), math.sin(angle)
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in ((-h, -h), (h, -h), (h, h), (-h, h))]


def test_an_outline_gives_its_centroid_and_bounding_box():
    b = Building.of_outline("L", L_SHAPE, height=12.0, street=(1, 2), front=(10.0, -1.0))
    area = 20 * 8 + 8 * 12
    assert b.x == pytest.approx((20 * 8 * 10 + 8 * 12 * 4) / area)
    assert b.y == pytest.approx((20 * 8 * 4 + 8 * 12 * 14) / area)
    assert (b.width, b.depth) == (20.0, 20.0)
    assert b.as_dict()["footprint"] == [[float(x), float(y)] for x, y in L_SHAPE]


def test_a_box_without_an_outline_gets_its_four_corners():
    b = Building(id="box", x=10.0, y=5.0, width=4.0, depth=2.0, height=9.0, street=(1, 2), front=(10.0, 0.0))
    assert b.footprint == ((8.0, 4.0), (12.0, 4.0), (12.0, 6.0), (8.0, 6.0))


def test_gaps_are_measured_wall_to_wall_on_the_outlines():
    # the L's inner corner is empty: a square standing in it is 2 m from both arms, not inside the bounding box's reach
    l_shape = Building.of_outline("L", L_SHAPE, 10.0, (1, 2), (0.0, 0.0))
    in_the_corner = Building.of_outline("sq", [(10, 10), (18, 10), (18, 18), (10, 18)], 10.0, (1, 2), (0.0, 0.0))
    assert l_shape.gap_to(in_the_corner) == pytest.approx(2.0)
    assert adjacency([l_shape, in_the_corner]) == {"L": ("sq",), "sq": ("L",)}


def test_rotated_neighbours_touch_only_when_their_walls_are_close():
    a = Building.of_outline("a", _rotated_square(0, 0, 10, math.radians(30)), 10.0, (1, 2), (0.0, 0.0))
    near = Building.of_outline("near", _rotated_square(12, 0, 10, math.radians(30)), 10.0, (1, 2), (0.0, 0.0))
    far = Building.of_outline("far", _rotated_square(40, 0, 10, math.radians(30)), 10.0, (1, 2), (0.0, 0.0))
    assert adjacency([a, near, far]) == {"a": ("near",), "near": ("a",), "far": ()}


def test_a_named_street_sends_its_name_and_the_two_block_map_sends_none():
    from twin.world.scenario import build_simulation
    sim = build_simulation(cars=0, pedestrians=0)
    assert all("name" not in e for e in sim.road_geometry()["edges"])
    u, v = next(iter(sim.graph.edges()))
    sim.graph[u][v][0]["name"] = ["Rue de Marseille", "Other"]
    named = [e for e in sim.road_geometry()["edges"] if (e["u"], e["v"]) == (u, v)]
    assert named[0]["name"] == "Rue de Marseille"
