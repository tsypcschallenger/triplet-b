"""The movement rules on a world that is not the two-block map: the same streets turned by
30 degrees and moved, with their own cross-sections on some streets. The checker reads every
street's geometry from the simulation, so the rules must hold there as on the two-block map."""
import math

import pytest

from tools.check_rules import RuleGeometry, check, rule_violations
from tools.liveness import measure
from twin.engine.parking import build_parking_spots, spot_world_xy
from twin.engine.street_profile import building_line_offset, kerb_offset
from twin.engine.walk_network import build_walk_network
from twin.world.map import two_blocks_world
from twin.world.spec import WorldSpec

TURN_DEG = 30.0
SHIFT = (500.0, -200.0)
# 2-5: narrower lanes, wider sidewalk; 3-6: lanes 4 m, sidewalk 3 m
CROSS_SECTIONS = {
    (2, 5): {"lane_width_m": 3.5, "sidewalk_m": 6.0},
    (3, 6): {"lane_width_m": 4.0, "sidewalk_m": 3.0},
}
NO_PARKING_ON_1_2 = {(1, 2): {"parking_lane_m": 0.0}}


def turned(x: float, y: float) -> tuple[float, float]:
    """A two-block map point, where it lies on the turned map."""
    c, s = math.cos(math.radians(TURN_DEG)), math.sin(math.radians(TURN_DEG))
    return c * x - s * y + SHIFT[0], s * x + c * y + SHIFT[1]


def turned_world(cross_sections: dict) -> WorldSpec:
    """The two-block streets, turned and moved (same node ids, so its stations and drains still fit),
    with `cross_sections` set on both directions of the streets named. No buildings: the two-block
    ring is laid out for the unturned map."""
    base = two_blocks_world()
    graph = base.graph.copy()
    for _, data in graph.nodes(data=True):
        data["x"], data["y"] = turned(data["x"], data["y"])
    for (a, b), attrs in cross_sections.items():
        for u, v in ((a, b), (b, a)):
            graph.edges[u, v, 0].update(attrs)
    return WorldSpec(name="turned", graph=graph, stations=base.stations, drains=base.drains)


def geometry(world: WorldSpec) -> RuleGeometry:
    return RuleGeometry(world.graph, build_walk_network(world.graph, set()))


def test_geometry_reads_each_streets_cross_section():
    world = turned_world(CROSS_SECTIONS)
    streets = {(s.a, s.b): s for s in geometry(world).streets}
    # one lane each way: kerb = lane + parking lane (3 m); building line = kerb + sidewalk
    expected = {(2, 5): (6.5, 12.5), (3, 6): (7.0, 10.0)}
    for (a, b), s in streets.items():
        kerb, line = expected.get((a, b), (8.0, 12.0))
        assert s.kerb == (kerb, kerb) and s.line == (line, line), (a, b)
        assert s.kerb == (kerb_offset(world.graph, a, b), kerb_offset(world.graph, b, a))
        assert s.line == (building_line_offset(world.graph, a, b), building_line_offset(world.graph, b, a))
        assert s.length == pytest.approx(80.0)


def test_point_checks_follow_the_turned_streets():
    geo = geometry(turned_world(CROSS_SECTIONS))
    assert geo.on_asphalt_outside_crosswalk(*turned(40.0, -2.5))        # middle of a lane of 1-2
    assert not geo.on_asphalt_outside_crosswalk(*turned(70.0, -2.5))    # on the crosswalk across 1-2 at node 2
    assert not geo.on_asphalt_outside_crosswalk(*turned(40.0, -10.0))   # sidewalk of 1-2
    assert not geo.past_building_line(*turned(40.0, -10.0))
    assert geo.past_building_line(*turned(40.0, 40.0))                  # inside block A
    assert geo.on_asphalt_outside_crosswalk(*turned(86.0, 40.0))        # lane of 2-5 is 1.5 m narrower...
    assert not geo.on_asphalt_outside_crosswalk(*turned(87.0, 40.0))    # ...so 7 m out is its sidewalk
    assert not geo.past_building_line(*turned(92.0, 40.0))              # which runs 12.5 m out
    assert geo.past_building_line(*turned(93.0, 40.0))
    assert geo.in_junction_box(*turned(85.0, -6.0))                     # node 2's box: 2-5 crosses 1-3
    assert not geo.in_junction_box(*turned(70.0, 0.0))
    assert geo.path_crosses_road(*turned(40.0, -10.0), *turned(40.0, 10.0))
    assert not geo.path_crosses_road(*turned(70.0, -10.0), *turned(70.0, 10.0))


def _walk_network_breaks(world: WorldSpec) -> list:
    """Walk network places that break a rule: nodes on the road or past the building line,
    sidewalks that cross the road, crosswalks that leave their band on the asphalt."""
    walk = build_walk_network(world.graph, set())
    geo = RuleGeometry(world.graph, walk)
    out = []
    for n, d in walk.graph.nodes(data=True):
        if geo.on_asphalt_outside_crosswalk(d["x"], d["y"]) or geo.past_building_line(d["x"], d["y"]):
            out.append(("node", d["kind"], d["x"], d["y"]))
    for a, b, e in walk.graph.edges(data=True):
        (ax, ay), (bx, by) = walk.xy(a), walk.xy(b)
        if e["kind"] != "crosswalk" and geo.path_crosses_road(ax, ay, bx, by):
            out.append(("sidewalk", (ax, ay), (bx, by)))
        if e["kind"] == "crosswalk":
            cw = walk.crosswalks[e["crosswalk"]]
            for i in range(1, 100):
                x, y = ax + (bx - ax) * i / 100, ay + (by - ay) * i / 100
                if geo.on_asphalt(x, y) and geo.crosswalk_band(x, y) != (cw.node, cw.arm):
                    out.append(("crosswalk off its band", cw.id, round(x, 1), round(y, 1)))
                    break
    return out


@pytest.mark.parametrize("cross_sections", [{}, CROSS_SECTIONS], ids=["turned", "turned-own-cross-sections"])
def test_walk_network_keeps_to_the_rules(cross_sections):
    assert _walk_network_breaks(turned_world(cross_sections)) == []


@pytest.mark.xfail(strict=True, reason=(
    "engine: where a narrower street joins a junction, the inner corner between it and a wider street "
    "is nearer the junction than Crosswalk.along_m, and walk_network puts the crosswalk's end on that "
    "corner, so the crosswalk across the wider street runs askew, on asphalt outside its band (R1, R1c, R1d)"))
def test_crosswalks_keep_their_band_where_a_narrower_street_joins():
    assert _walk_network_breaks(turned_world(NO_PARKING_ON_1_2)) == []


@pytest.mark.xfail(strict=True, reason=(
    "engine: parking.build_parking_spots makes spots on a street with parking_lane_m = 0, and a parked "
    "car's centre then sits on the kerb line, half on the sidewalk and in the way of the lane (R6 seen)"))
def test_no_parking_spot_without_a_parking_lane():
    world = turned_world(NO_PARKING_ON_1_2)
    geo = geometry(world)
    off_road = [s.id for s in build_parking_spots(world.graph).values()
                if not geo.on_asphalt(*spot_world_xy(world.graph, s, 0.0)[:2])]
    assert off_road == []


def test_rules_hold_on_the_turned_world():
    world = turned_world(CROSS_SECTIONS)
    runs = check(world=world, seeds=(7, 11, 23), seconds=60.0, cars=5, pedestrians=8, runners=2, distracted=1)
    runs += check(world=world, seeds=(7,), seconds=60.0, cars=15, pedestrians=25, runners=5)
    for label, seed, result in runs:
        assert result["walking_ticks"] > 0
        assert rule_violations(result) == {}, (label, seed)


def test_turned_world_stays_alive():
    r = measure(120.0, world=turned_world(CROSS_SECTIONS), cars=5, pedestrians=8)
    assert r["crossings"] > 0 and r["ped_trips"] > 0 and r["car_trips"] > 0
    assert r["accidents"] == 0
