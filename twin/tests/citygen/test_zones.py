"""Zones of a generated city: a grid over the window, slivers merged, adjacency and exits worked out."""
import networkx as nx
import pytest
from shapely.geometry import Polygon

from places_graphs import irregular, rotated, window_of
from twin.citygen import zones
from twin.city.zoning import PolygonZoning

BOX = ((0.0, 0.0), (520.0, 0.0), (520.0, 260.0), (0.0, 260.0))   # 3 x 2 cells of 250 m, the last column and row thin


def graph_with(*points):
    g = nx.MultiDiGraph()
    for i, (x, y) in enumerate(points):
        g.add_node(i, x=x, y=y)
    return g


def test_cells_are_named_from_the_south_west_and_slivers_join_a_neighbour():
    areas = zones.grid(BOX, graph_with())
    assert [z.id for z in areas] == ["zone-r00-c00", "zone-r00-c01"]
    a, b = (Polygon(z.outline) for z in areas)
    assert a.area == pytest.approx(250 * 260)                # its 10 m sliver to the north joined it
    assert b.area == pytest.approx(270 * 260)                # the 20 m column and the corner joined the larger
    assert a.union(b).area == pytest.approx(Polygon(BOX).area)
    assert [z.name for z in areas] == ["grid A1", "grid B1"]


def test_a_cell_big_enough_stays_its_own_zone():
    window = ((0.0, 0.0), (600.0, 0.0), (600.0, 500.0), (0.0, 500.0))   # the last column is 100 m: 40 % of a cell
    areas = zones.grid(window, graph_with())
    assert [z.id for z in areas] == [f"zone-r{r:02d}-c{c:02d}" for r in range(2) for c in range(3)]
    assert len(Polygon(areas[2].outline).exterior.coords) == 5   # a plain rectangle, no leftover corners


def test_adjacency_is_symmetric_and_needs_a_shared_side():
    window = ((0.0, 0.0), (750.0, 0.0), (750.0, 750.0), (0.0, 750.0))
    areas = {z.id: z for z in zones.grid(window, graph_with())}
    centre = areas["zone-r01-c01"]
    assert sorted(centre.adjacent) == ["zone-r00-c01", "zone-r01-c00", "zone-r01-c02", "zone-r02-c01"]   # not the corners
    for z in areas.values():
        for other in z.adjacent:
            assert z.id in areas[other].adjacent


def test_a_zone_is_an_exit_where_a_street_node_is_near_the_border():
    g = graph_with((10.0, 125.0), (375.0, 240.0), (600.0, 100.0), (125.0, 125.0))   # west edge, north edge, outside, middle
    window = ((0.0, 0.0), (500.0, 0.0), (500.0, 250.0), (0.0, 250.0))
    exits = {z.id for z in zones.grid(window, g) if z.exit}
    assert exits == {"zone-r00-c00", "zone-r00-c01"}   # the node 100 m outside is too far


def test_a_window_that_splits_a_cell_keeps_one_outline_per_zone():
    # a U: the cell over its gap is cut in two; the smaller piece joins the neighbour it shares a side with
    u_shape = ((0.0, 0.0), (500.0, 0.0), (500.0, 500.0), (400.0, 500.0), (400.0, 100.0), (100.0, 100.0),
               (100.0, 500.0), (0.0, 500.0))
    areas = zones.grid(u_shape, graph_with())
    total = sum(Polygon(z.outline).area for z in areas)
    assert total == pytest.approx(Polygon(u_shape).area)
    assert all(Polygon(z.outline).is_valid for z in areas)
    assert len({z.id for z in areas}) == len(areas)


def test_the_service_files_points_under_the_grid():
    g = rotated()
    areas = zones.grid(window_of(g, 20.0), g, cell_m=60.0)
    zoning = PolygonZoning(areas)
    for z in areas:
        c = Polygon(z.outline).representative_point()
        assert zoning.zone_of(c.x, c.y) == z.id


def test_the_grid_is_the_same_every_time():
    g = irregular()
    assert zones.grid(window_of(g), g, 60.0) == zones.grid(window_of(g), g, 60.0)


def test_names_letter_columns_past_z():
    assert zones.zone_name("zone-r04-c26") == "grid AA5"
