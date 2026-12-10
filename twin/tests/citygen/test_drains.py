"""Storm drains of a generated city: one per zone, its dip clear of the crosswalks; and the four steps make a world
that runs."""
import pytest
from shapely.geometry import Point, Polygon

from places_graphs import irregular, raw_buildings, rotated, two_blocks, window_of
from twin.city.engine_city import EngineCity
from twin.citygen import buildings, drains, facilities, zones
from twin.engine.walk_network import build_walk_network
from twin.world.map import FLOOD_DIP
from twin.world.scenario import DT
from twin.world.spec import WorldSpec, ZoneArea


def one_zone(graph, margin=30.0):
    return zones.grid(window_of(graph, margin), graph, cell_m=10_000.0)


def test_on_two_blocks_the_rule_gives_the_maps_own_dip():
    g = two_blocks()
    (drain,) = drains.place(g, one_zone(g))
    assert drain.street == (1, 2)                       # every street is 80 m: the first in node order
    assert drain.half_length_m == FLOOD_DIP["half_length_m"]
    assert drain.dip_depth_m == FLOOD_DIP["dip_depth_m"]
    # node 2 has a crosswalk: a dip may start 14 m from it, where the map's dip-2-3 starts
    walk = build_walk_network(g, set())
    assert drains.end_clearance(g, walk, 2, 1) == pytest.approx(FLOOD_DIP["centre_s"] - FLOOD_DIP["half_length_m"])
    assert 80.0 - (drain.centre_s + drain.half_length_m) >= drains.end_clearance(g, walk, 2, 1)
    assert (drain.id, drain.pump_id) == ("dip-1-2", "pump-1-2")


@pytest.mark.parametrize("make", [two_blocks, rotated, irregular])
def test_every_dip_is_clear_of_the_crosswalks_and_stop_lines(make):
    g = make()
    areas = zones.grid(window_of(g), g, cell_m=60.0)
    placed = drains.place(g, areas)
    walk = build_walk_network(g, set())
    assert placed
    for d in placed:
        u, v = d.street
        length = g.edges[u, v, 0]["length"] if g.has_edge(u, v) else g.edges[v, u, 0]["length"]
        start, end = d.centre_s - d.half_length_m, d.centre_s + d.half_length_m
        for node, other, at in ((u, v, start), (v, u, length - end)):
            stop = walk.stop_setback(other, node)
            if stop is not None:
                assert at >= stop + drains.DIP_CLEARANCE_M - 1e-6, d.id
        assert drains.MIN_HALF_LENGTH_M <= d.half_length_m <= drains.MAX_HALF_LENGTH_M


def test_one_drain_per_zone_on_its_longest_street_with_the_zones_area():
    g = irregular()
    areas = zones.grid(window_of(g), g, cell_m=60.0)
    placed = drains.place(g, areas)
    homes = []
    for d in placed:
        a, b = (g.nodes[n] for n in d.street)
        mid = Point((a["x"] + b["x"]) / 2, (a["y"] + b["y"]) / 2)
        home = next(z for z in areas if Polygon(z.outline).covers(mid))
        homes.append(home.id)
        assert d.catchment_m2 == pytest.approx(Polygon(home.outline).area, abs=0.1)
    assert len(homes) == len(set(homes))
    assert len({d.street for d in placed}) == len(placed)


def test_a_short_street_gets_a_shorter_dip_or_none():
    g = irregular()
    walk = build_walk_network(g, set())
    assert drains.drain_on(g, walk, 5, 9, 1.0) is None              # 25 m: no room between its two ends
    short = drains.drain_on(g, walk, 2, 8, 1.0)                     # 76 m with a wide arterial at node 2
    assert short is not None and short.half_length_m < drains.MAX_HALF_LENGTH_M


def test_a_zone_without_a_street_gets_no_drain():
    g = two_blocks()
    empty = ZoneArea(id="zone-r09-c09", name="grid J10", outline=((500.0, 500.0), (600.0, 500.0), (600.0, 600.0), (500.0, 600.0)),
                     exit=False, adjacent=())
    assert drains.place(g, (empty,)) == ()


# ---- the four steps together ---------------------------------------------------------------------------

def world_of(graph, cell_m):
    window = window_of(graph, 20.0)
    built = buildings.fit(raw_buildings(graph), graph, window)
    stations, _ = facilities.place(graph, built, [], window)
    areas = zones.grid(window, graph, cell_m)
    return WorldSpec(name="test-city", graph=graph, buildings=tuple(built), stations=tuple(stations),
                     drains=drains.place(graph, areas), zones=areas)


@pytest.mark.parametrize("make", [rotated, lambda: irregular(oneway=False)])
def test_a_world_from_the_four_steps_runs_and_is_served(make):
    world = world_of(make(), 60.0)
    city = EngineCity("city", seed=1, world=world)
    for _ in range(round(30 / DT)):
        city.step(DT)
    assert city.sim_time == pytest.approx(30.0, abs=DT)
    zone_ids = {z["zone_id"] for z in city.zones()}
    assert {z.id for z in world.zones} <= zone_ids
    assert {s["station_id"] for s in city.stations()} == {"hospital-1", "police-station-1", "fire-station-1"}
    readings = city.sensor_readings()
    assert readings and all(r["zone_id"] in zone_ids for r in readings)
