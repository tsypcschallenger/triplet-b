"""The staged scenarios find their place by query: on two blocks, exactly where they were tuned."""
import math

import pytest

from twin.world import anchors, scenarios
from twin.world.anchors import CarCrashAnchor, FloodAnchor, NoAnchor, PedHitAnchor
from twin.world.map import build_two_blocks_graph, two_blocks_world
from twin.world.scenario import DT, build_simulation
from twin.world.spec import WorldSpec


@pytest.fixture(scope="module")
def sim():
    return build_simulation(cars=0, pedestrians=0)


def test_on_two_blocks_the_queries_find_the_places_the_scenarios_were_tuned_on(sim):
    assert anchors.ped_hit(sim) == PedHitAnchor(node=2, arm=1, exit=3)              # crosswalk cw_2_1, eastbound
    assert anchors.car_crash(sim) == CarCrashAnchor(node=2, victim_from=3, victim_to=1, runner_from=5)
    assert anchors.building_fire(sim) == "bld-01-03"
    assert anchors.flood(sim) == FloodAnchor(zone_index=0, start=(6, 3), through=(3, 2), end=(2, 1))
    assert sim.flood_zones[0].id == "dip-2-3"


def test_the_runner_turns_left_across_the_victims_lane_on_the_other_phase(sim):
    spot = anchors.car_crash(sim)
    light = sim.traffic_lights[spot.node]
    assert light.approach_phase[spot.runner_from] != light.approach_phase[spot.victim_from]
    (ax, ay), (bx, by) = anchors.direction(sim, spot.runner_from, spot.node), anchors.direction(sim, spot.node, spot.victim_from)
    assert ax * by - ay * bx > 0   # left


def test_the_fire_building_is_out_of_every_cameras_direct_view(sim):
    from twin.engine import cameras as cams
    b = sim.buildings[anchors.building_fire(sim)]
    fx, fy = b.front
    assert all(math.hypot(c.x - fx, c.y - fy) > cams.CAMERA_RANGE_M or not sim.corridors.line_of_sight(c.x, c.y, fx, fy)
               for c in sim.cameras)


def test_a_mirrored_city_stages_the_same_events_in_its_mirrored_places():
    # flip the two-block map east-west: every place has a mirror image, so every query still finds one
    graph = build_two_blocks_graph()
    for _, d in graph.nodes(data=True):
        d["x"] = 160.0 - d["x"]
    world = WorldSpec(name="mirrored", graph=graph, stations=two_blocks_world().stations, drains=two_blocks_world().drains)
    for name in ("ped-hit", "car-crash"):
        assert scenarios.build(name, world=world).actors
    flood = scenarios.build("flood", world=world)
    for _ in range(int(150 / DT)):
        flood.step()
    caught = [a for a in flood.sim.accidents if a.get("flood_zone_id")]
    assert caught or flood.sim._trapped_peds    # the driver stalls or the walker is trapped, in the mirrored dip


def test_a_city_without_signals_or_buildings_has_no_place_for_the_staged_events():
    world = WorldSpec(name="bare", graph=build_two_blocks_graph(), signalised_nodes=frozenset())
    bare = build_simulation(cars=0, pedestrians=0, world=world)
    with pytest.raises(NoAnchor):
        anchors.ped_hit(bare)
    with pytest.raises(NoAnchor):
        anchors.car_crash(bare)
    with pytest.raises(NoAnchor):
        anchors.building_fire(bare)
