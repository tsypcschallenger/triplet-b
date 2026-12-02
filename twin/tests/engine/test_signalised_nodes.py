"""Traffic lights where the map says, not on every junction."""
from twin.engine.sim import Simulation
from twin.engine.traffic_lights import build_traffic_lights
from twin.world.map import build_two_blocks_graph


def test_by_default_every_junction_three_streets_drive_into_has_a_light():
    assert set(build_traffic_lights(build_two_blocks_graph())) == {2, 5}


def test_a_map_names_its_signalised_junctions():
    graph = build_two_blocks_graph()
    assert set(build_traffic_lights(graph, {2})) == {2}
    assert build_traffic_lights(graph, set()) == {}


def test_a_signal_on_a_node_that_is_no_junction_is_ignored():
    # corner node 1 joins two streets only: a mapped signal there (a pedestrian light) gets no phases
    assert set(build_traffic_lights(build_two_blocks_graph(), {1, 5})) == {5}


def test_only_the_named_junctions_get_signalised_crosswalks():
    sim = Simulation(graph=build_two_blocks_graph(), stations=[], signalised_nodes={5})
    assert set(sim.traffic_lights) == {5}
    by_node = {}
    for cw in sim.walk.crosswalks.values():
        by_node.setdefault(cw.node, set()).add(cw.signalised)
    assert by_node == {2: {False}, 5: {True}}
