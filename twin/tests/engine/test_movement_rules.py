"""The movement rules on full simulation runs (see tools/check_rules.py)."""
import pytest

from twin.engine.street_profile import (
    CROSSWALK_WIDTH_M,
    SIDEWALK_WIDTH_M,
    building_line_offset,
    kerb_offset,
    sidewalk_width,
)
from twin.engine.traffic_lights import build_traffic_lights
from twin.engine.walk_network import build_walk_network
from tools import check_rules
from tools.check_rules import (
    CONFIGS,
    SEEDS,
    rule_violations,
    run_forced_collision,
    run_movement_checks,
    two_blocks_geometry,
)
from twin.world.map import STREETS, build_two_blocks_graph


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("scenario", [kw for _, kw in CONFIGS], ids=["spike-5-cars-5-peds", "dense-15-cars-25-peds"])
def test_no_rule_violations(scenario, seed):
    result = run_movement_checks(120.0, seed=seed, **scenario)
    assert result["walking_ticks"] > 0
    assert rule_violations(result) == {}


def test_car_hitting_pedestrian_is_flagged_and_cleared():
    outcome = run_forced_collision()
    assert outcome.startswith("PASS"), outcome


def test_check_geometry_is_the_engines_cross_section():
    """check_rules reads each street's kerb and building line from the engine's street profile;
    on the two-block map that must be the cross-section the rules were written for: kerb 8 m,
    sidewalk 4 m, crosswalks 3 m wide centred 10 m out, junctions at nodes 2 and 5."""
    road = build_two_blocks_graph()
    geo = two_blocks_geometry()
    assert {(s.a, s.b) for s in geo.streets} == set(STREETS)
    for s in geo.streets:
        assert s.kerb == (kerb_offset(road, s.a, s.b), kerb_offset(road, s.b, s.a)) == (8.0, 8.0)
        assert s.line == (building_line_offset(road, s.a, s.b), building_line_offset(road, s.b, s.a)) == (12.0, 12.0)
        assert sidewalk_width(road, s.a, s.b) == SIDEWALK_WIDTH_M == 4.0
    assert CROSSWALK_WIDTH_M == check_rules.CROSSWALK_W
    walk = build_walk_network(road, set(build_traffic_lights(road)))
    assert geo.crosswalk_along == {(cw.node, cw.arm): cw.along_m for cw in walk.crosswalks.values()}
    assert set(geo.crosswalk_along.values()) == {10.0}
    assert {a.node for a in geo.node_areas if a.junction} == {2, 5}


def test_rule_geometry_flags_obvious_violations():
    assert check_rules.on_asphalt_outside_crosswalk(40.0, -2.5)        # middle of a lane
    assert not check_rules.on_asphalt_outside_crosswalk(70.0, -2.5)    # on crosswalk cw_2_1
    assert check_rules.past_building_line(40.0, 40.0)                  # inside block A
    assert not check_rules.past_building_line(40.0, -10.0)             # on the sidewalk
    assert check_rules.path_crosses_road(40.0, -10.0, 40.0, 10.0)      # straight across the street
    assert not check_rules.path_crosses_road(70.0, -10.0, 70.0, 10.0)  # over the crosswalk
    assert check_rules.in_junction_box(85.0, -6.0)                     # node 2's box, south of its centre
    assert check_rules.in_junction_box(75.0, 7.0)
    assert not check_rules.in_junction_box(89.0, 0.0)                  # past the crossing street's kerb
    assert not check_rules.in_junction_box(40.0, 0.0)                  # mid-street
    assert not check_rules.in_junction_box(5.0, 5.0)                   # a corner bend is no junction
