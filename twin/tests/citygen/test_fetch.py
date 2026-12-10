"""The open data fetchers: parsers, geometry, categories and the local frame, with the network mocked."""
import os

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box

from twin.citygen.area import map_xy, resolve
from twin.citygen.fetch import common, osm, overture
from twin.citygen.fetch.common import FetchError, outline_of, point_of

TUNIS = (10.1800, 36.8008)


@pytest.fixture
def area():
    return resolve(centre=TUNIS, window_km2=0.25)      # a box border: no geocoding


def _lonlat_gdf(area, rows, index=None):
    """A GeoDataFrame like the sources return: lon/lat geometries built from local metres."""
    geoms = [_to_lonlat(area, r.pop("geometry")) for r in rows]
    return gpd.GeoDataFrame(pd.DataFrame(rows, index=index), geometry=geoms, crs="EPSG:4326")


def _to_lonlat(area, geom):
    return map_xy(area.to_lonlat, geom)


# ---- geometry -------------------------------------------------------------------------------

def test_outline_drops_the_closing_point_and_holes():
    poly = Polygon([(0, 0), (10, 0), (10, 10), (0, 10)], holes=[[(4, 4), (6, 4), (6, 6)]])
    assert outline_of(poly) == ((0, 0), (10, 0), (10, 10), (0, 10))


def test_outline_of_a_multipolygon_is_its_largest_part():
    small, big = box(0, 0, 1, 1), box(5, 5, 15, 15)
    assert Polygon(outline_of(MultiPolygon([small, big]))).equals(big)


@pytest.mark.parametrize("geom", [None, Point(1, 1), LineString([(0, 0), (1, 1)]), Polygon()])
def test_no_outline_for_what_is_not_a_footprint(geom):
    assert outline_of(geom) is None


def test_point_of_a_polygon_is_its_centroid():
    assert point_of(box(0, 0, 10, 4)) == (5, 2)
    assert point_of(Point(3, 4)) == (3, 4)


def test_local_frame_puts_the_window_centre_at_the_origin(area):
    gdf = gpd.GeoDataFrame(geometry=[Point(*TUNIS)], crs="EPSG:4326")
    p = common.to_local_frame(gdf, area).iloc[0]
    assert (p.x, p.y) == pytest.approx((0, 0), abs=1e-6)


# ---- OSM parsers ----------------------------------------------------------------------------

@pytest.mark.parametrize("raw, metres", [
    ("12", 12.0), ("12 m", 12.0), ("12.5m", 12.5), ("12,5", 12.5), (" 7 metres", 7.0), ("40 ft", 12.192),
    (None, None), (float("nan"), None), ("tall", None), ("0", None), ("12;14", None),
])
def test_parse_height(raw, metres):
    assert osm.parse_height(raw) == (pytest.approx(metres) if metres else None)


@pytest.mark.parametrize("raw, floors", [("3", 3), ("3.5", 3), ("0", None), ("3 m", None), (None, None), ("x", None)])
def test_parse_floors(raw, floors):
    assert osm.parse_floors(raw) == floors


@pytest.mark.parametrize("tags, category", [
    ({"amenity": "hospital"}, "hospital"), ({"amenity": "police"}, "police_station"),
    ({"amenity": "fire_station"}, "fire_station"), ({"amenity": "cafe"}, "food"),
    ({"amenity": "university"}, "school"), ({"leisure": "park"}, "park"),
    ({"tourism": "museum"}, "attraction"), ({"amenity": "place_of_worship"}, "worship"),
    ({"shop": "bakery"}, "shop"), ({"shop": "chemist", "amenity": "hospital"}, "hospital"),
    ({"amenity": "bench"}, None), ({"shop": float("nan")}, None), ({}, None),
])
def test_osm_place_category(tags, category):
    assert osm.place_category(tags) == category


# ---- OSM fetchers, network mocked -----------------------------------------------------------

def _mock_features(monkeypatch, gdf):
    import osmnx as ox
    monkeypatch.setattr(ox, "features_from_polygon", lambda polygon, tags: gdf.copy())


def test_osm_buildings_in_local_metres(monkeypatch, area):
    rows = [
        {"geometry": box(-20, -10, 20, 10), "building": "residential", "height": "15 m", "building:levels": "5",
         "name": "Dar"},
        {"geometry": MultiPolygon([box(50, 50, 52, 52), box(60, 60, 80, 80)]), "building": "yes",
         "height": None, "building:levels": None, "name": None},
        {"geometry": Point(0, 0), "building": "yes", "height": None, "building:levels": None, "name": None},
    ]
    idx = pd.MultiIndex.from_tuples([("way", 1), ("relation", 2), ("node", 3)], names=["element", "id"])
    _mock_features(monkeypatch, _lonlat_gdf(area, rows, idx))
    got = osm.buildings(area)
    assert len(got) == 2
    first, second = got
    assert Polygon(first.outline).bounds == pytest.approx((-20, -10, 20, 10), abs=0.01)
    assert (first.height_m, first.floors, first.kind, first.name, first.source_id, first.source) == \
        (15.0, 5, "residential", "Dar", "way/1", "osm")
    assert Polygon(second.outline).area == pytest.approx(400, rel=1e-3) and second.kind is None
    assert second.source_id == "relation/2"


def test_osm_places_become_points(monkeypatch, area):
    rows = [
        {"geometry": box(0, 0, 100, 100), "amenity": "hospital", "name": "Charles Nicolle"},
        {"geometry": Point(10, -5), "shop": "bakery", "amenity": None, "name": None},
        {"geometry": Point(1, 1), "amenity": "bench", "name": None},
    ]
    idx = pd.MultiIndex.from_tuples([("way", 7), ("node", 8), ("node", 9)])
    _mock_features(monkeypatch, _lonlat_gdf(area, rows, idx))
    got = osm.places(area)
    assert [p.category for p in got] == ["hospital", "shop"]
    assert (got[0].x, got[0].y) == pytest.approx((50, 50), abs=0.01)
    assert (got[1].x, got[1].y) == pytest.approx((10, -5), abs=0.01)
    assert got[0].source_id == "way/7"


def test_no_osm_features_is_an_empty_list(monkeypatch, area):
    import osmnx as ox
    from osmnx._errors import InsufficientResponseError

    def nothing(*a, **k):
        raise InsufficientResponseError("no matching features")
    monkeypatch.setattr(ox, "features_from_polygon", nothing)
    assert osm.buildings(area) == [] and osm.places(area) == []


def test_osm_network_failure_is_a_fetch_error(monkeypatch, area):
    import osmnx as ox
    import requests

    def down(*a, **k):
        raise requests.exceptions.ConnectionError("down")
    monkeypatch.setattr(ox, "features_from_polygon", down)
    monkeypatch.setattr(ox, "graph_from_polygon", down)
    with pytest.raises(FetchError):
        osm.buildings(area)
    with pytest.raises(FetchError):
        osm.streets(area)


def test_no_streets_is_a_fetch_error(monkeypatch, area):
    import osmnx as ox
    from osmnx._errors import InsufficientResponseError

    def nothing(*a, **k):
        raise InsufficientResponseError("no data")
    monkeypatch.setattr(ox, "graph_from_polygon", nothing)
    with pytest.raises(FetchError, match="no drivable streets"):
        osm.streets(area)


def _projected_graph():
    g = nx.MultiDiGraph(crs="EPSG:32632")
    g.add_node(1, x=1000.0, y=2000.0, highway="traffic_signals")
    g.add_node(2, x=1100.0, y=2000.0)
    g.add_node(3, x=1100.0, y=2100.0)
    g.add_edge(1, 2, length=100.0, geometry=LineString([(1000, 2000), (1050, 2010), (1100, 2000)]))
    g.add_edge(2, 3, length=100.0)
    return g


def test_localize_graph_moves_nodes_and_geometries():
    g = osm.localize_graph(_projected_graph(), (1000.0, 2000.0), "EPSG:32632")
    assert (g.nodes[2]["x"], g.nodes[2]["y"]) == (100.0, 0.0)
    assert list(g.edges[1, 2, 0]["geometry"].coords) == [(0, 0), (50, 10), (100, 0)]
    assert g.edges[1, 2, 0]["length"] == 100.0
    assert g.graph["crs"] == "EPSG:32632" and g.graph["local_origin"] == (1000.0, 2000.0)


def test_signals_are_tagged_nodes_and_lights_snapped_to_a_near_node():
    g = osm.localize_graph(_projected_graph(), (1000.0, 2000.0), "EPSG:32632")
    assert osm.mark_signals(g, []) == {1}
    assert osm.mark_signals(g, [(92.0, 8.0)]) == {1, 2}           # a stop line light 11 m from node 2
    assert osm.mark_signals(g, [(100.0, 50.0)]) == {1}            # mid street, 50 m from any node


def test_streets_end_to_end_with_mocks(monkeypatch, area):
    import osmnx as ox
    from shapely.geometry import Point as P
    g = nx.MultiDiGraph(crs="EPSG:4326")
    a_ll, b_ll = area.to_lonlat(-50, 0), area.to_lonlat(50, 0)
    g.add_node(1, x=a_ll[0], y=a_ll[1], highway="traffic_signals")
    g.add_node(2, x=b_ll[0], y=b_ll[1])
    g.add_edge(1, 2, length=100.0, highway="primary")
    monkeypatch.setattr(ox, "graph_from_polygon", lambda *a, **k: g)
    lights = gpd.GeoDataFrame(geometry=[P(*area.to_lonlat(45, 3))], crs="EPSG:4326")
    monkeypatch.setattr(ox, "features_from_polygon", lambda polygon, tags: lights)
    raw = osm.streets(area)
    n1, n2 = raw.graph.nodes[1], raw.graph.nodes[2]
    assert (n1["x"], n1["y"]) == pytest.approx((-50, 0), abs=0.01)
    assert (n2["x"], n2["y"]) == pytest.approx((50, 0), abs=0.01)
    assert raw.signals == {1, 2}
    assert raw.graph.graph["crs"] == area.crs


# ---- Overture -------------------------------------------------------------------------------

@pytest.mark.parametrize("basic, hierarchy, category", [
    ("hospital", ["health_care", "hospital"], "hospital"),
    ("police_station", ["community_and_government", "public_safety_service", "police_station"], "police_station"),
    ("cafe", ["food_and_drink", "casual_eatery"], "food"),
    ("college_university", ["education", "place_of_learning"], "school"),
    ("electronics_store", ["shopping", "specialty_store"], "shop"),
    ("muslim_place_of_worship", ["cultural_and_historic", "place_of_worship"], "worship"),
    ("museum", ["arts_and_entertainment", "museum"], "attraction"),
    ("park", ["sports_and_recreation", "park"], "park"),
    ("dental_clinic", ["health_care", "outpatient_care_facility"], None),
    (None, None, None),
])
def test_overture_place_category(basic, hierarchy, category):
    assert overture.place_category(basic, hierarchy) == category


def _mock_overture(monkeypatch, by_type):
    import overturemaps.core as core
    monkeypatch.setattr(core, "geodataframe", lambda overture_type, bbox=None, **k: by_type[overture_type].copy())


def test_overture_buildings(monkeypatch, area):
    rows = [
        {"geometry": box(-10, -10, 10, 10), "id": "gers-1", "names": {"primary": "Tour"}, "height": 30.0,
         "num_floors": 9, "class": "office"},
        {"geometry": box(-5, 20, 5, 30), "id": "gers-2", "names": None, "height": float("nan"),
         "num_floors": None, "class": float("nan")},
        {"geometry": box(900, 900, 910, 910), "id": "far", "names": None, "height": None, "num_floors": None,
         "class": None},
    ]
    _mock_overture(monkeypatch, {"building": _lonlat_gdf(area, rows)})
    got = overture.buildings(area)
    assert [b.source_id for b in got] == ["gers-1", "gers-2"]       # the one outside the window is dropped
    tour = got[0]
    assert (tour.height_m, tour.floors, tour.kind, tour.name, tour.source) == (30.0, 9, "office", "Tour", "overture")
    assert got[1].height_m is None and got[1].floors is None and got[1].name is None and got[1].kind is None


def test_overture_places(monkeypatch, area):
    rows = [
        {"geometry": Point(5, 5), "id": "p1", "names": {"primary": "Hopital"}, "confidence": 0.9,
         "basic_category": "hospital",
         "taxonomy": {"primary": "hospital", "hierarchy": np.array(["health_care", "hospital"])}},   # as pyarrow gives it
        {"geometry": Point(6, 6), "id": "p2", "names": {"primary": "Ghost"}, "confidence": 0.2,
         "basic_category": "cafe", "taxonomy": {"hierarchy": ["food_and_drink", "cafe"]}},
        {"geometry": Point(7, 7), "id": "p3", "names": None, "confidence": 0.9,
         "basic_category": None, "taxonomy": None},
    ]
    _mock_overture(monkeypatch, {"place": _lonlat_gdf(area, rows)})
    got = overture.places(area)
    assert [(p.source_id, p.category, p.name) for p in got] == [("p1", "hospital", "Hopital")]
    assert (got[0].x, got[0].y) == pytest.approx((5, 5), abs=0.01)


def test_overture_failure_is_a_fetch_error(monkeypatch, area):
    import overturemaps.core as core

    def down(*a, **k):
        raise OSError("unreachable")
    monkeypatch.setattr(core, "geodataframe", down)
    with pytest.raises(FetchError, match="Overture"):
        overture.buildings(area)


# ---- for real -------------------------------------------------------------------------------

@pytest.mark.skipif(not os.environ.get("TWIN_NETWORK_TESTS"), reason="needs the network")
def test_fetch_tunis_for_real(area):
    raw = osm.streets(area)
    assert raw.graph.number_of_nodes() > 10
    assert osm.buildings(area) and overture.buildings(area)


def test_osmnx_caches_in_the_city_directory_and_its_servers_can_be_changed(tmp_path, monkeypatch):
    import osmnx as ox

    from twin.citygen.fetch.common import USER_AGENT, configure_osmnx, overpass_servers
    saved = (ox.settings.cache_folder, ox.settings.overpass_url, ox.settings.http_user_agent)
    monkeypatch.setenv("TWIN_CITY_DIR", str(tmp_path))
    monkeypatch.setenv("TWIN_OVERPASS_URL", "https://overpass.example/api/")
    try:
        configure_osmnx()
        assert ox.settings.cache_folder == str(tmp_path / ".cache" / "osmnx")
        assert ox.settings.overpass_url == "https://overpass.example/api"
        assert overpass_servers() == ["https://overpass.example/api"]
        assert ox.settings.http_user_agent == USER_AGENT
    finally:
        ox.settings.cache_folder, ox.settings.overpass_url, ox.settings.http_user_agent = saved


def test_connecting_gives_up_on_a_dead_address_quickly_but_reading_keeps_its_timeout(monkeypatch):
    import socket

    import urllib3.util.connection as connection

    from twin.citygen.fetch import common
    seen = []
    monkeypatch.setattr(connection, "create_connection", lambda address, timeout=None, *a, **k: seen.append(timeout))
    common.fail_over_quickly()
    common.fail_over_quickly()   # twice does not wrap twice
    connection.create_connection(("example.org", 443), 180)
    connection.create_connection(("example.org", 443), 3)
    connection.create_connection(("example.org", 443), socket._GLOBAL_DEFAULT_TIMEOUT)
    assert seen == [common.CONNECT_TIMEOUT_S, 3, common.CONNECT_TIMEOUT_S]


def test_a_request_goes_to_the_next_overpass_server_when_one_is_down(monkeypatch):
    import osmnx as ox
    import requests

    from twin.citygen.fetch import osm
    from twin.citygen.fetch.common import FetchError
    monkeypatch.setenv("TWIN_OVERPASS_URL", "https://one.example/api, https://two.example/api")
    tried = []

    def request():
        tried.append(ox.settings.overpass_url)
        if len(tried) == 1:
            raise requests.exceptions.ConnectionError("at capacity")
        return "answer"

    saved = ox.settings.overpass_url
    try:
        assert osm._call("streets", request) == "answer"
        assert tried == ["https://one.example/api", "https://two.example/api"]
        with pytest.raises(FetchError, match="one.example.*two.example"):
            osm._call("streets", lambda: (_ for _ in ()).throw(requests.exceptions.Timeout("slow")))
    finally:
        ox.settings.overpass_url = saved


def test_overture_buildings_read_subtype_roof_and_colours(monkeypatch, area):
    rows = [
        {"geometry": box(-10, -10, 10, 10), "id": "g1", "names": {"primary": "Dar"}, "height": None, "num_floors": None,
         "class": "roof", "subtype": "civic", "roof_shape": "Gabled", "roof_color": "#C0392B", "facade_color": "beige"},
        {"geometry": box(-5, 20, 5, 30), "id": "g2", "names": None, "height": None, "num_floors": None,
         "class": float("nan"), "subtype": "residential", "roof_shape": None, "roof_color": "pinkish",
         "facade_color": None},
    ]
    _mock_overture(monkeypatch, {"building": _lonlat_gdf(area, rows)})
    first, second = overture.buildings(area)
    assert (first.kind, first.roof_shape, first.roof_color, first.facade_color) == ("civic", "gabled", "#c0392b", "#f5f5dc")
    assert (second.kind, second.roof_shape, second.roof_color, second.facade_color) == ("residential", None, None, None)


def test_osm_buildings_read_roof_and_colours(monkeypatch, area):
    rows = [{"geometry": box(-20, -10, 20, 10), "building": "yes", "height": None, "building:levels": None,
             "name": None, "roof:shape": "Hipped", "roof:colour": "red", "building:colour": "#EEE"}]
    idx = pd.MultiIndex.from_tuples([("way", 1)], names=["element", "id"])
    _mock_features(monkeypatch, _lonlat_gdf(area, rows, idx))
    (b,) = osm.buildings(area)
    assert (b.kind, b.roof_shape, b.roof_color, b.facade_color) == (None, "hipped", "#ff0000", "#eeeeee")
