"""citygen.roads: a raw street graph fitted to what the engine can drive and walk on (synthetic graphs, no network)."""
import math
import os
import time

import networkx as nx
import pytest
from shapely.geometry import LineString

from twin.citygen import roads
from twin.citygen.roads import Junction, Net, Profile, Street
from twin.citygen.types import RawStreets
from twin.engine.street_profile import building_line_offset
from twin.engine.traffic_lights import build_traffic_lights
from twin.engine.walk_network import build_walk_network

CRS = "EPSG:32632"
WINDOW = ((-500.0, -500.0), (500.0, -500.0), (500.0, 500.0), (-500.0, 500.0))


# ---- synthetic raw graphs (the shape OSMnx gives, in local metres) ----------------------------------

def _raw(nodes: dict[int, tuple[float, float]], streets: list[dict]) -> nx.MultiDiGraph:
    """streets: a, b, and optional coords (a curve), oneway, highway, lanes, maxspeed, osmid."""
    g = nx.MultiDiGraph(crs=CRS)
    for n, (x, y) in nodes.items():
        g.add_node(n, x=x, y=y)
    for i, s in enumerate(streets):
        a, b = s["a"], s["b"]
        coords = s.get("coords") or [nodes[a], nodes[b]]
        attrs = {"osmid": s.get("osmid", 1000 + i), "highway": s.get("highway", "residential"),
                 "oneway": s.get("oneway", False), "length": LineString(coords).length}
        for tag in ("lanes", "maxspeed", "width", "sidewalk", "parking:both"):
            if tag in s:
                attrs[tag] = s[tag]
        geom = {"geometry": LineString(coords)} if "coords" in s else {}
        g.add_edge(a, b, reversed=False, **attrs, **geom)
        if not attrs["oneway"]:
            back = {"geometry": LineString(coords[::-1])} if "coords" in s else {}
            g.add_edge(b, a, reversed=True, **attrs, **back)
    return g


def _grid(n: int = 3, block: float = 100.0) -> tuple[dict, list[dict]]:
    nodes, streets = {}, []
    for i in range(n):
        for j in range(n):
            nodes[i * n + j + 1] = (i * block - block, j * block - block)
    for i in range(n):
        for j in range(n):
            here = i * n + j + 1
            if i + 1 < n:
                streets.append({"a": here, "b": here + n})
            if j + 1 < n:
                streets.append({"a": here, "b": here + 1})
    return nodes, streets


def _fit(nodes, streets, signals=(), buildings=None):
    raw = RawStreets(graph=_raw(nodes, streets), signals=set(signals))
    return roads.fit_with_report(raw, WINDOW, buildings)


def _arms(g, n):
    return (set(g.successors(n)) | set(g.predecessors(n))) - {n}


def _assert_engine_ready(g):
    """What the engine relies on: straight edges with the straight length, one edge per node pair, the same
    cross-section both ways, strongly connected."""
    assert nx.is_strongly_connected(g)
    for u, v, k, d in g.edges(keys=True, data=True):
        assert k == 0 and u != v
        a, b = g.nodes[u], g.nodes[v]
        assert d["length"] == pytest.approx(math.hypot(b["x"] - a["x"], b["y"] - a["y"]))
        assert d["travel_time"] == pytest.approx(d["length"] / (d["speed_kph"] / 3.6))
        assert isinstance(d["highway"], str)
        for key in ("lanes", "lane_width_m", "parking_lane_m", "sidewalk_m"):
            assert key in d
        if g.has_edge(v, u):
            back = g.edges[v, u, 0]
            assert not d["oneway"] and not back["oneway"]
            for key in ("length", "highway", "speed_kph", "lane_width_m", "parking_lane_m", "sidewalk_m"):
                assert back[key] == pytest.approx(d[key]) if isinstance(d[key], float) else back[key] == d[key]
        else:
            assert d["oneway"]


# ---- whole fit ----------------------------------------------------------------------------------

def test_grid_comes_out_unchanged_in_shape_and_numbered_from_one():
    g, signals, report = _fit(*_grid(), signals=[5])
    _assert_engine_ready(g)
    assert sorted(g.nodes) == list(range(1, 10))
    assert g.number_of_edges() == 24
    assert signals == frozenset({5})   # the centre junction, renumbered: west to east, then south to north
    assert g.nodes[5]["x"] == pytest.approx(0.0) and g.nodes[5]["y"] == pytest.approx(0.0)
    assert g.nodes[5]["osm_ids"] == (5,)
    assert report.too_short_left == []


def test_fit_is_deterministic():
    a, sa, _ = _fit(*_grid(), signals=[5])
    b, sb, _ = _fit(*_grid(), signals=[5])
    assert sa == sb
    assert list(a.nodes(data=True)) == list(b.nodes(data=True))
    assert list(a.edges(data=True)) == list(b.edges(data=True))


def test_curved_street_is_cut_into_straight_pieces_at_its_bends():
    nodes, streets = _grid()
    # a quarter circle of radius 100 from node 3 (-100, 100) round to node 9 (100, 100), bulging north
    arc = [(100 * math.cos(math.pi - t * math.pi / 40), 100 + 60 * math.sin(t * math.pi / 40)) for t in range(41)]
    streets = [s for s in streets if {s["a"], s["b"]} != {3, 6}] + [{"a": 3, "b": 6, "coords": arc[:21]},
                                                                    {"a": 6, "b": 9, "coords": arc[20:]}]
    nodes[6] = arc[20]
    g, _, report = _fit(nodes, streets)
    _assert_engine_ready(g)
    assert report.bends_added > 0
    curved = [n for n in g if g.nodes[n]["y"] > 101 and len(_arms(g, n)) == 2]
    assert curved, "bend nodes on the arc"
    for n in curved:   # each bend node lies on the real curve
        x, y = g.nodes[n]["x"], g.nodes[n]["y"]
        assert LineString(arc).distance(LineString([(x, y), (x, y + 1e-9)])) < 0.5
    for u, v, d in g.edges(data=True):
        if u in curved or v in curved:
            assert d["length"] >= roads.MIN_PIECE_M - 1e-6


def test_split_dual_carriageway_junction_becomes_one_junction():
    # a divided avenue (two one-way carriageways 8 m apart at the crossing, fanning out to 60 m at its ends)
    # crossed by a two-way street: OSM has four nodes where one junction is
    nodes = {1: (-200, 30), 2: (-4, 4), 3: (4, 4), 4: (200, 30), 5: (200, -30), 6: (4, -4), 7: (-4, -4),
             8: (-200, -30), 9: (0, 200), 10: (0, -200)}
    avenue = {"oneway": True, "highway": "primary", "lanes": "2"}
    streets = [
        {"a": 1, "b": 2, **avenue}, {"a": 2, "b": 3, **avenue}, {"a": 3, "b": 4, **avenue},
        {"a": 5, "b": 6, **avenue}, {"a": 6, "b": 7, **avenue}, {"a": 7, "b": 8, **avenue},
        {"a": 9, "b": 2}, {"a": 2, "b": 7}, {"a": 7, "b": 10},
        {"a": 4, "b": 5}, {"a": 8, "b": 1}, {"a": 4, "b": 9}, {"a": 10, "b": 5},
    ]
    g, _, report = _fit(nodes, streets)
    _assert_engine_ready(g)
    centre = [n for n in g if abs(g.nodes[n]["x"]) < 10 and abs(g.nodes[n]["y"]) < 10]
    assert len(centre) == 1
    assert set(g.nodes[centre[0]]["osm_ids"]) == {2, 3, 6, 7}
    assert len(_arms(g, centre[0])) == 6
    assert report.consolidated_nodes == report.raw_nodes - 3


def test_very_short_street_between_junctions_is_merged_away():
    # two parallel north-south streets 22 m apart joined by a short link: too short for two crosswalks and a car
    nodes, streets = _grid()
    nodes[10] = (-100, 22)       # a T on the west street, 22 m north of node 2 (-100, 0)
    nodes[11] = (0, 22)          # and one on the middle street
    streets = [s for s in streets if {s["a"], s["b"]} not in ({1, 2}, {2, 3}, {4, 5}, {5, 6})]
    streets += [{"a": 1, "b": 2}, {"a": 2, "b": 10}, {"a": 10, "b": 3}, {"a": 4, "b": 5}, {"a": 5, "b": 11},
                {"a": 11, "b": 6}, {"a": 10, "b": 11}]
    nodes[10] = (-100, 12)
    nodes[11] = (0, 12)
    g, _, report = _fit(nodes, streets)
    _assert_engine_ready(g)
    assert report.junctions_merged >= 1
    assert report.too_short_left == []
    _assert_long_enough(g)


def _assert_long_enough(g):
    """Every edge leaves room between the crosswalks at its ends, measured on the engine's walk network."""
    walk = build_walk_network(g, set(build_traffic_lights(g, set())))
    for u, v, d in g.edges(data=True):
        ends = [cw.along_m + 1.5 for cw in (walk.crosswalk_at(u, v), walk.crosswalk_at(v, u)) if cw is not None]
        if ends:
            assert d["length"] >= sum(ends) + roads.ROOM_AT_JUNCTION_M - 1e-6, (u, v, d["length"], ends)


def test_one_way_pair_between_the_same_nodes_becomes_a_two_way_street():
    nodes, streets = _grid()
    streets = [s for s in streets if {s["a"], s["b"]} != {4, 5}]
    streets += [{"a": 4, "b": 5, "oneway": True, "lanes": "1"},
                {"a": 5, "b": 4, "oneway": True, "lanes": "2", "coords": [(0, 0), (12, -50), (0, -100)]}]
    g, _, report = _fit(nodes, streets)
    _assert_engine_ready(g)
    assert report.dual_carriageways_joined == 1
    four = [n for n in g if g.nodes[n]["x"] == pytest.approx(0) and g.nodes[n]["y"] == pytest.approx(-100)][0]
    five = [n for n in g if g.nodes[n]["x"] == pytest.approx(0) and g.nodes[n]["y"] == pytest.approx(0)][0]
    path = nx.shortest_path(g, four, five)
    back = nx.shortest_path(g, five, four)
    assert path == back[::-1]                       # one street, both ways, along the line between the two
    assert g.edges[path[0], path[1], 0]["lanes"] == 1 and g.edges[back[0], back[1], 0]["lanes"] == 2


def test_one_way_streets_stay_one_way():
    nodes, streets = _grid()
    for s in streets:   # a one-way ring round the outside, two-way spokes in the middle
        if s["a"] != 5 and s["b"] != 5:
            s["oneway"] = True
    ring = [(1, 2), (2, 3), (3, 6), (6, 9), (9, 8), (8, 7), (7, 4), (4, 1)]
    streets = [s for s in streets if not s.get("oneway")] + [{"a": a, "b": b, "oneway": True} for a, b in ring]
    g, _, _ = _fit(nodes, streets)
    _assert_engine_ready(g)
    one_way = [(u, v) for u, v, d in g.edges(data=True) if d["oneway"]]
    assert len(one_way) == 8


def test_dead_ends_are_dropped():
    nodes, streets = _grid()
    nodes[20] = (0, 160)
    streets.append({"a": 6, "b": 20})
    g, _, report = _fit(nodes, streets)
    assert report.dead_ends_dropped == 1
    assert g.number_of_nodes() == 9


def test_streets_outside_the_window_are_kept_only_where_they_connect_it():
    nodes, streets = _grid()
    window = ((-150.0, -150.0), (50.0, -150.0), (50.0, 150.0), (-150.0, 150.0))   # leaves out the east column
    raw = RawStreets(graph=_raw(nodes, streets))
    g, _, report = roads.fit_with_report(raw, window)
    assert g.number_of_nodes() == 6
    assert report.connector_nodes == 0
    # node 6 (0, 100) is entered one-way from the west and left one-way eastward, out of the window: the way
    # back through the margin (9, 8) is kept, the rest of the margin is not
    streets = [s for s in streets if {s["a"], s["b"]} not in ({3, 6}, {5, 6}, {6, 9})]
    streets += [{"a": 3, "b": 6, "oneway": True}, {"a": 6, "b": 9, "oneway": True}]
    g, _, report = roads.fit_with_report(RawStreets(graph=_raw(nodes, streets)), window)
    assert nx.is_strongly_connected(g)
    assert report.connector_nodes == 2
    assert g.number_of_nodes() == 8


def test_signal_beside_a_junction_moves_onto_it():
    nodes, streets = _grid()
    g, signals, _ = _fit(nodes, streets, signals=[2])   # node 2 is a T junction: keeps its own signal
    assert len(signals) == 1
    nodes[30] = (0, -20)   # a node on the middle street 20 m south of the centre junction, with the signal
    streets = [s for s in streets if {s["a"], s["b"]} != {4, 5}] + [{"a": 4, "b": 30}, {"a": 30, "b": 5}]
    g, signals, _ = _fit(nodes, streets, signals=[30])
    centre = [n for n in g if g.nodes[n]["x"] == pytest.approx(0) and g.nodes[n]["y"] == pytest.approx(0)][0]
    assert signals == frozenset({centre})


# ---- attributes ---------------------------------------------------------------------------------

def test_lanes_follow_the_engines_rule():
    assert roads.lanes_per_direction(4, oneway=False, highway="primary") == 2
    assert roads.lanes_per_direction(3, oneway=False, highway="primary") == 1
    assert roads.lanes_per_direction(1, oneway=False, highway="residential") == 1
    assert roads.lanes_per_direction(3, oneway=True, highway="primary") == 3
    assert roads.lanes_per_direction(None, oneway=False, highway="primary") == 1      # fallback 2, both ways
    assert roads.lanes_per_direction(None, oneway=True, highway="primary_link") == 2
    assert roads.parse_lanes("2;3") == 2 and roads.parse_lanes(["3", "2"]) == 3 and roads.parse_lanes("x") is None


@pytest.mark.parametrize("tag, kph", [("50", 50), ("30 mph", 48.28), ("FR:urban", 50), ("DE:zone30", 30),
                                      ("zone:20", 20), (["50", "30"], 30), ("none", None), (None, None)])
def test_maxspeed_parsing(tag, kph):
    got = roads.parse_speed_kph(tag)
    assert (got is None) if kph is None else got == pytest.approx(kph, abs=0.01)


def test_untagged_speed_falls_back_by_class():
    assert roads.speed_kph(None, "residential") == 30
    assert roads.speed_kph(None, "secondary_link") == 50
    assert roads.speed_kph(None, "busway") == 30


def _street(**kw) -> Street:
    base = dict(a=1, b=2, coords=((0.0, 0.0), (100.0, 0.0)), lanes_ab=1, lanes_ba=1, highway="residential",
                speed_kph=30.0)
    return Street(**{**base, **kw})


def test_profile_by_class_and_tags():
    assert roads.base_profile(_street()) == Profile(3.0, 2.0, 2.0)
    assert roads.base_profile(_street(highway="primary")) == Profile(3.5, 0.0, 3.0)
    assert roads.base_profile(_street(tags=(("parking:both", "no"),))).parking_lane_m == 0.0
    assert roads.base_profile(_street(highway="primary", tags=(("parking:lane:both", "parallel"),))).parking_lane_m == 2.25
    assert roads.base_profile(_street(tags=(("sidewalk", "no"),))).sidewalk_m == roads.SIDEWALK_FLOOR_M
    assert roads.base_profile(_street(tags=(("width", "6.5"),))).lane_width_m == pytest.approx(3.25)
    assert roads.base_profile(_street(tags=(("width", "12"),))).lane_width_m == 3.0   # includes parking: ignored


def test_profile_shrinks_sidewalk_then_parking_then_lanes():
    base = Profile(3.0, 2.0, 2.0)      # building line 7 m on a two-way street with one lane each way
    assert roads.fit_profile(base, 1, None) == (base, True)
    assert roads.fit_profile(base, 1, 9.0) == (base, True)
    p, ok = roads.fit_profile(base, 1, 6.25)
    assert ok and p == Profile(3.0, 2.0, 1.5)
    p, ok = roads.fit_profile(base, 1, 5.5)
    assert ok and p.parking_lane_m == 0.0 and p.sidewalk_m == 1.5 and p.lane_width_m == 3.0
    p, ok = roads.fit_profile(base, 1, 4.25)
    assert ok and p.lane_width_m == pytest.approx(3.0) or p.lane_width_m == pytest.approx(2.75)
    p, ok = roads.fit_profile(base, 1, 3.0)
    assert not ok and p == Profile(2.75, 0.0, 1.5)


def test_buildings_narrow_the_street_to_its_building_line():
    nodes, streets = _grid()
    # walls 5.5 m either side of the street from node 4 (0, -100) to node 5 (0, 0)
    walls = [((-30, -90), (-5.5, -90), (-5.5, -10), (-30, -10)), ((5.5, -90), (30, -90), (30, -10), (5.5, -10))]
    g, _, report = _fit(nodes, streets, buildings=walls)
    _assert_engine_ready(g)
    u = [n for n in g if g.nodes[n]["x"] == pytest.approx(0) and g.nodes[n]["y"] == pytest.approx(-100)][0]
    v = [n for n in g if g.nodes[n]["x"] == pytest.approx(0) and g.nodes[n]["y"] == pytest.approx(0)][0]
    assert building_line_offset(g, u, v) <= 5.5 + roads.FIT_SLACK_M
    assert g.edges[u, v, 0]["parking_lane_m"] == 0.0
    assert report.profile_shrunk >= 1 and report.profile_not_fitting == 0
    other = [n for n in g if g.nodes[n]["x"] == pytest.approx(-100) and g.nodes[n]["y"] == pytest.approx(0)][0]
    assert g.edges[other, v, 0]["parking_lane_m"] == 2.0    # untouched street keeps its parking


def test_free_width_ignores_one_porch_and_open_sides():
    index = roads.BuildingIndex.of([((-30, 4), (30, 4), (30, 20), (-30, 20)), ((-2, 1.5), (2, 1.5), (2, 4), (-2, 4))])
    left = index.side_distance((-50.0, 0.0), (50.0, 0.0), -1.0)    # left of eastward travel is north
    assert left == pytest.approx(4.0, abs=0.01)
    assert index.side_distance((-50.0, 0.0), (50.0, 0.0), 1.0) is None
    assert index.free_half_width((-50.0, 0.0), (50.0, 0.0)) == pytest.approx(4.0, abs=0.01)


# ---- pieces -------------------------------------------------------------------------------------

def test_bend_points_keep_real_corners_and_drop_tiny_pieces():
    corner = ((0, 0), (50, 0), (50, 50))
    assert roads.bend_points(corner) == [(0, 0), (50, 0), (50, 50)]
    jitter = ((0, 0), (20, 0.5), (40, -0.5), (60, 0))
    assert roads.bend_points(jitter) == [(0, 0), (60, 0)]
    zigzag = ((0, 0), (40, 0), (45, 6), (90, 6))   # a 5 m kink: its two corners would leave a 7.8 m piece
    pts = roads.bend_points(zigzag)
    pieces = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    assert min(pieces) >= roads.MIN_PIECE_M


def test_straighten_bend_only_where_traffic_flows_through():
    nodes = {1: Junction(0, 0), 2: Junction(50, 5), 3: Junction(100, 0)}
    two = Net(dict(nodes), [_street(a=1, b=2, coords=((0, 0), (50, 5))), _street(a=3, b=2, coords=((100, 0), (50, 5)))])
    out = roads.straighten_bend(two, 2)
    assert out is not None and len(out.streets) == 1 and {out.streets[0].a, out.streets[0].b} == {1, 3}
    one_way_on = Net(dict(nodes), [_street(a=1, b=2, lanes_ba=0, coords=((0, 0), (50, 5))),
                                   _street(a=2, b=3, lanes_ba=0, coords=((50, 5), (100, 0)))])
    out = roads.straighten_bend(one_way_on, 2)
    assert out is not None and (out.streets[0].a, out.streets[0].b) == (1, 3) and not out.streets[0].two_way
    head_on = Net(dict(nodes), [_street(a=1, b=2, lanes_ba=0, coords=((0, 0), (50, 5))),
                                _street(a=3, b=2, lanes_ba=0, coords=((100, 0), (50, 5)))])
    assert roads.straighten_bend(head_on, 2) is None
    mixed = Net(dict(nodes), [_street(a=1, b=2, coords=((0, 0), (50, 5))),
                              _street(a=2, b=3, lanes_ba=0, coords=((50, 5), (100, 0)))])
    assert roads.straighten_bend(mixed, 2) is None


def test_arm_reach_matches_the_engines_crosswalks():
    g, signals, _ = _fit(*_grid())
    walk = build_walk_network(g, set(build_traffic_lights(g, set(signals))))
    for n in g:
        for m, reach in roads.arm_reach(g, n).items():
            cw = walk.crosswalk_at(n, m)
            if cw is not None:
                assert reach == pytest.approx(cw.along_m + 1.5)


# ---- the engine runs on it ----------------------------------------------------------------------

def test_engine_runs_on_a_fitted_grid():
    from twin.world.scenario import build_simulation, step
    from twin.world.spec import WorldSpec

    nodes, streets = _grid(4, 90.0)
    g, signals, _ = _fit(nodes, streets, signals=[6, 11])
    sim = build_simulation(cars=6, pedestrians=10, seed=2, world=WorldSpec(name="grid", graph=g, signalised_nodes=signals))
    assert nx.is_connected(sim.walk.graph)
    moved = set()
    for _ in range(300):
        step(sim)
        moved |= {c.id for c in sim.cars.values() if c.status == "driving"}
    assert moved


# ---- real streets (network) ---------------------------------------------------------------------

@pytest.mark.skipif(not os.environ.get("TWIN_NETWORK_TESTS"), reason="needs the network")
def test_real_city_centre_fits_and_runs():
    import osmnx as ox
    from shapely import affinity
    from shapely.geometry import Point as ShapelyPoint

    from twin.world.scenario import build_simulation, step
    from twin.world.spec import WorldSpec

    ox.settings.http_user_agent = "triplet-b-twin-citygen/0.1"
    lat, lon = 36.8008, 10.1800
    g = ox.project_graph(ox.graph_from_point((lat, lon), dist=450, network_type="drive"))
    centre, _ = ox.projection.project_geometry(ShapelyPoint(lon, lat), to_crs=g.graph["crs"])
    for _, d in g.nodes(data=True):
        d["x"] -= centre.x
        d["y"] -= centre.y
    for _, _, d in g.edges(data=True):
        if "geometry" in d:
            d["geometry"] = affinity.translate(d["geometry"], -centre.x, -centre.y)
    signals = {n for n, d in g.nodes(data=True) if d.get("highway") == "traffic_signals"}
    window = ((-300.0, -300.0), (300.0, -300.0), (300.0, 300.0), (-300.0, 300.0))
    fitted, sig, report = roads.fit_with_report(RawStreets(graph=g, signals=signals), window)
    _assert_engine_ready(fitted)
    sim = build_simulation(cars=20, pedestrians=40, seed=1, world=WorldSpec(name="tunis", graph=fitted, signalised_nodes=sig))
    start = time.perf_counter()
    for _ in range(600):
        step(sim)
    assert time.perf_counter() - start < 600


def test_pieces_of_one_street_share_one_cross_section():
    nodes = {1: Junction(0, 0), 2: Junction(50, 5), 3: Junction(100, 0), 4: Junction(100, 60)}
    net = Net(nodes, [_street(a=1, b=2, profile=Profile(3.0, 2.0, 2.0)), _street(a=2, b=3, profile=Profile(2.75, 2.0, 1.5)),
                      _street(a=3, b=4, profile=Profile(3.5, 0.0, 3.0)), _street(a=4, b=1, profile=Profile(3.0, 2.0, 2.0)),
                      _street(a=3, b=1, profile=Profile(3.0, 2.0, 2.0))])
    out = roads.even_out_chains(net)
    assert out.streets[0].profile == out.streets[1].profile == Profile(2.75, 2.0, 1.5)
    assert out.streets[2].profile == Profile(3.0, 0.0, 2.0)      # 3-4-1 runs on through node 4 only
    assert out.streets[4].profile == Profile(3.0, 2.0, 2.0)


def test_turn_curve_through_a_slight_bend_with_a_lane_shift_stays_at_the_node():
    from twin.engine.turn_paths import TurnCurve

    # lane lines 0.4 m apart sideways, bending by a quarter of a degree: they meet some 90 m away
    d2 = (math.cos(0.0044), math.sin(0.0044))
    curve = TurnCurve.build((-8.0, -1.6), (1.0, 0.0), (8.0, -2.0 + 0.035), d2)
    assert curve.length < 17.0
    for i in range(11):
        x, _, _ = curve.at(i / 10)
        assert -8.01 <= x <= 8.01


def test_a_node_left_only_by_turning_round_gets_a_one_way_exit():
    # node 3 is entered one-way from 2 and two-way from 4, and left only toward 4: a car from 4 would turn round
    nodes = {1: Junction(0, 0), 2: Junction(100, 0), 3: Junction(100, 100), 4: Junction(0, 100)}
    net = Net(nodes, [_street(a=1, b=2, coords=((0, 0), (100, 0))), _street(a=2, b=3, lanes_ba=0, coords=((100, 0), (100, 100))),
                      _street(a=3, b=4, coords=((100, 100), (0, 100))), _street(a=4, b=1, coords=((0, 100), (0, 0)))])
    out, changed = roads.open_u_turn_traps(net)
    assert changed >= 1
    g = roads.to_graph(out)
    assert set(g.successors(3)) == {4} and set(g.predecessors(3)) == {2}
    assert nx.is_strongly_connected(g)
    for n in g:   # no node left whose only exit is back where a car came from
        assert not any(set(g.successors(n)) == {u} for u in g.predecessors(n) if len(set(g.predecessors(n))) > 1)


def test_both_directions_of_a_slightly_tilted_street_share_a_light_phase():
    from twin.engine.traffic_lights import build_traffic_lights

    # a crossroads whose east-west street tilts by under a degree: bearings near 0 and near 180
    nodes = {1: (-80.0, 1.0), 2: (0.0, 0.0), 3: (80.0, 0.5), 4: (0.5, 80.0), 5: (-0.5, -80.0)}
    g = nx.MultiDiGraph()
    for n, (x, y) in nodes.items():
        g.add_node(n, x=x, y=y)
    for m in (1, 3, 4, 5):
        g.add_edge(m, 2)
        g.add_edge(2, m)
    phase = build_traffic_lights(g, {2})[2].approach_phase
    assert phase[1] == phase[3] and phase[4] == phase[5] and phase[1] != phase[4]
