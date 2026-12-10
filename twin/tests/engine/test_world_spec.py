"""A world is plain data the simulation is built from: the two-block map is one, any other city another."""
import pytest

from twin.world import scenarios
from twin.world.anchors import NoAnchor
from twin.world.map import STATIONS, build_two_blocks_graph, two_blocks_world
from twin.world.scenario import build_simulation
from twin.world.spec import Drain, WorldSpec


def test_the_default_world_is_the_two_block_map():
    world = two_blocks_world()
    assert world.name == "two-blocks"
    assert len(world.buildings) == 24 and world.stations == tuple(STATIONS)
    assert [d.id for d in world.drains][0] == "dip-2-3" and len(world.drains) == 7
    assert world.signalised_nodes is None


def test_a_simulation_runs_on_the_world_it_is_given():
    world = WorldSpec(name="test", graph=build_two_blocks_graph(), signalised_nodes=frozenset({5}),
                      drains=(Drain(id="dip-1-2", street=(1, 2), centre_s=40.0, half_length_m=20.0, dip_depth_m=0.4,
                                    catchment_m2=10_000.0, pump_id="pump-1-2"),))
    sim = build_simulation(cars=2, pedestrians=2, seed=3, world=world)
    assert set(sim.traffic_lights) == {5}
    assert [z.id for z in sim.flood_zones] == ["dip-1-2"]
    assert sim.buildings == {} and sim.stations == []


def test_each_simulation_gets_its_own_copy_of_the_streets():
    world = two_blocks_world()
    sim = build_simulation(cars=0, pedestrians=0, world=world)
    assert sim.graph is not world.graph
    sim.graph.remove_edge(1, 2)
    assert world.graph.has_edge(1, 2)


def test_every_scenario_runs_on_any_world_that_has_a_place_for_it():
    other = WorldSpec(name="elsewhere", graph=build_two_blocks_graph())
    assert scenarios.build("city", seed=3, world=other).world is other
    assert scenarios.build("ped-hit", world=other).world is other
    no_signals = WorldSpec(name="no signals", graph=build_two_blocks_graph(), signalised_nodes=frozenset())
    with pytest.raises(NoAnchor):
        scenarios.build("ped-hit", world=no_signals)
