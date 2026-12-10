"""A one-way street (no reverse edge) has the same cross-section seen from either end, and a city with one runs."""
from twin.engine import street_profile as sp
from twin.world.map import build_two_blocks_graph, two_blocks_world
from twin.world.scenario import DT, build_simulation, step
from twin.world.spec import WorldSpec


def _one_way_graph():
    graph = build_two_blocks_graph()
    graph.remove_edge(5, 2)      # street 2-5 is now one-way, 2 -> 5 (no station bay on 5 -> 2)
    graph.edges[2, 5, 0]["oneway"] = True
    return graph


def test_a_one_way_street_seen_against_its_direction_has_its_own_widths():
    graph = _one_way_graph()
    assert sp.is_oneway(graph, 5, 2) and sp.is_oneway(graph, 2, 5)
    assert sp.kerb_offset(graph, 5, 2) == sp.kerb_offset(graph, 2, 5)
    assert sp.building_line_offset(graph, 5, 2) == sp.building_line_offset(graph, 2, 5)


def test_a_city_with_a_one_way_street_runs():
    base = two_blocks_world()
    world = WorldSpec(name="one-way", graph=_one_way_graph(), stations=base.stations, drains=base.drains)
    sim = build_simulation(cars=10, pedestrians=10, seed=1, world=world)
    for _ in range(int(30 / DT)):
        step(sim)
