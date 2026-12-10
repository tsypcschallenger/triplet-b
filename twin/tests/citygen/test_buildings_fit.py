"""Real outlines fitted to the street graph: clear of the corridors, facing a street, numbered in a fixed order."""
import math
import random

import pytest
import shapely
from shapely.geometry import Point, Polygon

from places_graphs import irregular, raw_buildings, rotated, two_blocks, window_of
from twin.citygen import buildings as fitting
from twin.citygen.types import RawBuilding
from twin.engine.street_profile import building_line_offset

GRAPHS = {"two_blocks": two_blocks, "rotated": rotated, "irregular": irregular}


def corridor_union(graph):
    streets = fitting.street_segments(graph)
    return shapely.union_all(list(fitting.corridor_pieces(graph, streets).geometries))


@pytest.fixture(scope="module", params=sorted(GRAPHS))
def fitted(request):
    graph = GRAPHS[request.param]()
    window = window_of(graph)
    raw = raw_buildings(graph)
    return request.param, graph, window, raw, fitting.fit(raw, graph, window)


def test_every_building_stands_clear_of_the_streets_inside_the_window(fitted):
    _, graph, window, _, built = fitted
    corridors, area = corridor_union(graph), Polygon(window)
    assert built
    for b in built:
        poly = b.polygon
        assert poly.is_valid and poly.area >= fitting.MIN_AREA_M2
        assert poly.intersection(corridors).area < 0.01, b.id
        assert area.covers(Point(b.x, b.y))


def test_the_fit_reports_how_many_were_cut_and_dropped(fitted):
    name, graph, window, raw, built = fitted
    stats = fitting.fit_stats(raw, graph, window)
    assert stats["combined"] == len(raw) - 1         # the OSM copy of an Overture outline is left out
    assert stats["inside"] == stats["combined"] - 1  # the self-crossing outline is outside the window
    assert stats["cut"] > 0 and stats["dropped"] >= 1    # the outline standing in the street is dropped
    assert stats["kept"] == len(built)


def test_a_rotated_city_keeps_the_same_buildings():
    a, b = two_blocks(), rotated()
    assert len(fitting.fit(raw_buildings(a), a, window_of(a))) == len(fitting.fit(raw_buildings(b), b, window_of(b)))


def test_ids_run_in_a_fixed_order_whatever_order_the_data_came_in():
    graph = irregular()
    raw = raw_buildings(graph)
    shuffled = list(raw)
    random.Random(5).shuffle(shuffled)
    first, second = fitting.fit(raw, graph, window_of(graph)), fitting.fit(shuffled, graph, window_of(graph))
    assert first == second
    assert [b.id for b in first] == [f"bld-{i:04d}" for i in range(1, len(first) + 1)]
    rows = [(round(b.y, 1), round(b.x, 1)) for b in first]
    assert rows == sorted(rows)


def test_each_faces_a_street_from_just_inside_its_corridor(fitted):
    _, graph, _, _, built = fitted
    for b in built:
        u, v = b.street
        assert u < v and (graph.has_edge(u, v) or graph.has_edge(v, u))
        a, c = graph.nodes[u], graph.nodes[v]
        line = shapely.LineString([(a["x"], a["y"]), (c["x"], c["y"])])
        side = Point(b.front)
        right = (b.x - a["x"]) * (c["y"] - a["y"]) - (b.y - a["y"]) * (c["x"] - a["x"]) > 0
        offset = fitting._side_offset(graph, u, v) if right else fitting._side_offset(graph, v, u)
        assert line.distance(side) == pytest.approx(offset - fitting.FACE_INSET_M, abs=1e-6), b.id
        assert b.polygon.distance(side) < 15.0, b.id   # the front is in front of the building, not down the street


def test_a_building_between_a_short_and_a_long_street_faces_the_long_one():
    graph = irregular()
    # street 5-9 is 25 m long; 4-5 is 125 m; a building in the corner between them is a little nearer 5-9
    line_59, line_45 = building_line_offset(graph, 5, 9), building_line_offset(graph, 4, 5)
    x = 125.0 - line_59 - 6.0
    y = 105.0 + line_45 + 3.0
    raw = [RawBuilding(outline=((x - 5, y), (x + 5.5, y), (x + 5.5, y + 8), (x - 5, y + 8)), source="overture", source_id="a")]
    (b,) = fitting.fit(raw, graph, window_of(graph))
    assert b.street == (4, 5)


def test_heights_come_from_the_data_else_floors_else_a_stable_guess():
    outline = ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0))
    poly = Polygon(outline)
    assert fitting.height_of(RawBuilding(outline, "overture", height_m=17.5, floors=9), poly) == 17.5
    assert fitting.height_of(RawBuilding(outline, "overture", floors=5), poly) == pytest.approx(16.0)
    guess = fitting.height_of(RawBuilding(outline, "overture", kind="apartments", source_id="x1"), poly)
    assert 4 * 3.2 <= guess <= 8 * 3.2
    assert guess == fitting.height_of(RawBuilding(outline, "overture", kind="apartments", source_id="x1"), poly)
    heights = {fitting.height_of(RawBuilding(outline, "osm", source_id=f"way/{i}"), poly) for i in range(40)}
    assert len(heights) > 1 and all(2 * 3.2 <= h <= 4 * 3.2 for h in heights)   # 100 m2: two to four floors


def test_an_outline_is_repaired_and_reduced_to_its_shell():
    bowtie = ((0.0, 0.0), (20.0, 20.0), (20.0, 0.0), (0.0, 20.0))
    poly = fitting.clean_outline(bowtie)
    assert poly is not None and poly.is_valid and poly.area == pytest.approx(100.0, abs=0.5)
    holed = Polygon([(0, 0), (30, 0), (30, 30), (0, 30)], [[(10, 10), (20, 10), (20, 20), (10, 20)]])
    shell = fitting.clean_outline(tuple(holed.exterior.coords[:-1]))
    assert len(shell.interiors) == 0
    assert fitting.clean_outline(((0.0, 0.0), (4.0, 0.0), (4.0, 4.0))) is None   # 8 m2: a shed


def test_an_osm_outline_overture_lacks_is_added():
    graph = two_blocks()
    raw = raw_buildings(graph)
    x, y = 40.0, 40.0   # the middle of block A, where the synthetic rows leave a yard
    extra = RawBuilding(outline=((x - 4, y - 4), (x + 4, y - 4), (x + 4, y + 4), (x - 4, y + 4)), source="osm", source_id="way/9")
    built = fitting.fit(raw + [extra], graph, window_of(graph))
    assert len(built) == len(fitting.fit(raw, graph, window_of(graph))) + 1
    assert any(math.hypot(b.x - x, b.y - y) < 0.01 for b in built)


def test_corners_are_rounded_outside_and_square_inside():
    graph = two_blocks()
    corridors = corridor_union(graph)
    line = building_line_offset(graph, 1, 2)
    assert not corridors.covers(Point(-line + 0.5, -line + 0.5))     # outside node 1: beyond the disc
    assert corridors.covers(Point(-line * 0.6, -line * 0.6))          # but the corner is rounded off
    assert not corridors.covers(Point(line + 0.1, line + 0.1))        # block A's corner stays square
