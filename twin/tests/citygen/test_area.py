"""The area resolver: window maths, clipping, local metres and slugs, with the geocoder mocked."""
import math
import os

import pytest
from shapely.geometry import Polygon, box

from twin.citygen import area as area_mod
from twin.citygen.area import AreaError, clip_window, default_centre, local_converters, resolve, slug, utm_crs

TUNIS = (10.1800, 36.8008)


def _fake_geocode(geom, point):
    return lambda query: (geom, point)


def test_utm_zone_follows_hemisphere():
    assert utm_crs(*TUNIS) == "EPSG:32632"
    assert utm_crs(151.2093, -33.8688) == "EPSG:32756"     # Sydney, south


def test_local_round_trip_within_a_centimetre():
    to_local, to_lonlat = local_converters(*TUNIS, utm_crs(*TUNIS))
    assert to_local(*TUNIS) == pytest.approx((0.0, 0.0), abs=1e-6)
    for dx, dy in ((0, 0), (1200, -800), (-2500, 2500)):
        lon, lat = to_lonlat(dx, dy)
        x, y = to_local(lon, lat)
        assert math.hypot(x - dx, y - dy) < 0.01


def test_local_metres_are_true_metres():
    to_local, _ = local_converters(*TUNIS, utm_crs(*TUNIS))
    x, y = to_local(TUNIS[0], TUNIS[1] + 0.01)          # 0.01 degree north is about 1109 m
    assert x == pytest.approx(0, abs=15) and y == pytest.approx(1109, rel=0.005)


@pytest.mark.parametrize("km2", [0.25, 1.0, 4.0])
def test_window_is_a_square_of_the_asked_area(km2):
    w = clip_window(box(-10_000, -10_000, 10_000, 10_000), km2)
    assert w.area == pytest.approx(km2 * 1e6)
    minx, miny, maxx, maxy = w.bounds
    assert maxx - minx == pytest.approx(maxy - miny)
    assert w.centroid.x == pytest.approx(0) and w.centroid.y == pytest.approx(0)


def test_window_is_clipped_to_the_border():
    w = clip_window(box(-200, -10_000, 10_000, 10_000), 1.0)     # border cuts 300 m off the left
    assert w.area == pytest.approx(700 * 1000)
    assert w.bounds[0] == pytest.approx(-200)


def test_window_mostly_outside_the_border_is_refused():
    with pytest.raises(AreaError, match="only"):
        clip_window(box(-10_000, -10_000, -100, 10_000), 1.0)   # only 400 m of the 1000 m left


@pytest.mark.parametrize("km2", [0.1, 5.0])
def test_window_size_is_bounded(km2):
    with pytest.raises(AreaError):
        clip_window(box(-10_000, -10_000, 10_000, 10_000), km2)


def test_default_centre_is_inside_a_crescent():
    ring = Polygon([(0, 0), (10, 0), (10, 10), (0, 10), (0, 9), (9, 9), (9, 1), (0, 1)])
    x, y = default_centre(ring)
    assert ring.covers(Polygon([(x, y), (x, y), (x, y)]).centroid)


def test_slug():
    assert slug("Tunis, Tunisia", TUNIS, 1.0) == "tunis-tunisia-36.8008n-10.1800e-1km2"
    assert slug("São Paulo", (-46.6333, -23.55), 0.25) == "sao-paulo-23.5500s-46.6333w-0.25km2"
    assert slug("تونس", TUNIS, 4) == "area-36.8008n-10.1800e-4km2"


def test_resolve_admin_border(monkeypatch):
    border = box(10.10, 36.75, 10.30, 36.86)
    monkeypatch.setattr(area_mod, "geocode", _fake_geocode(border, (10.2, 36.8)))
    a = resolve("Tunis, Tunisia", centre=TUNIS, window_km2=0.25)
    assert a.border_kind == "admin" and a.crs == "EPSG:32632"
    assert (a.origin_lon, a.origin_lat) == TUNIS
    assert a.slug == "tunis-tunisia-36.8008n-10.1800e-0.25km2"
    assert Polygon(a.window).area == pytest.approx(0.25e6, rel=1e-6)
    assert Polygon(a.border).contains(Polygon(a.window))
    lon, lat = a.to_lonlat(*a.to_local(10.19, 36.81))
    assert (lon, lat) == pytest.approx((10.19, 36.81), abs=1e-8)


def test_resolve_point_only_place_falls_back_to_a_box(monkeypatch):
    from shapely.geometry import Point
    monkeypatch.setattr(area_mod, "geocode", _fake_geocode(Point(10.18, 36.80), (10.18, 36.80)))
    a = resolve("Somewhere", window_km2=1.0)
    assert a.border_kind == "box"
    assert Polygon(a.border).area == pytest.approx(25e6, rel=1e-3)        # the 5 km square
    assert Polygon(a.window).area == pytest.approx(1e6, rel=1e-6)


def test_resolve_centre_only_is_a_box_and_needs_no_network(monkeypatch):
    monkeypatch.setattr(area_mod, "geocode", lambda q: pytest.fail("no geocoding without a query"))
    a = resolve(centre=TUNIS, window_km2=1.0)
    assert a.border_kind == "box" and a.slug.startswith("box-36.8008n")


def test_resolve_drawn_box(monkeypatch):
    monkeypatch.setattr(area_mod, "geocode", lambda q: pytest.fail("no geocoding without a query"))
    a = resolve(box=(10.17, 36.79, 10.19, 36.81), window_km2=1.0)
    assert a.border_kind == "box"
    assert (a.origin_lon, a.origin_lat) == pytest.approx((10.18, 36.80))


def test_resolve_refuses_a_centre_outside_the_border(monkeypatch):
    monkeypatch.setattr(area_mod, "geocode", _fake_geocode(box(10.10, 36.75, 10.30, 36.86), (10.2, 36.8)))
    with pytest.raises(AreaError, match="outside"):
        resolve("Tunis", centre=(11.0, 36.8))


def test_resolve_needs_something():
    with pytest.raises(AreaError):
        resolve()


def test_unknown_place_is_an_area_error(monkeypatch):
    import osmnx as ox
    from osmnx._errors import InsufficientResponseError

    def none(*a, **k):
        raise InsufficientResponseError("0 results")
    monkeypatch.setattr(ox, "geocode_to_gdf", none)
    with pytest.raises(AreaError, match="not found"):
        resolve("Nowhere at all")


def test_network_failure_is_an_area_error(monkeypatch):
    import osmnx as ox
    import requests

    def down(*a, **k):
        raise requests.exceptions.ConnectionError("down")
    monkeypatch.setattr(ox, "geocode_to_gdf", down)
    with pytest.raises(AreaError, match="could not reach"):
        resolve("Tunis")


@pytest.mark.skipif(not os.environ.get("TWIN_NETWORK_TESTS"), reason="needs the network")
def test_resolve_tunis_for_real():
    a = resolve("Tunis, Tunisia", centre=TUNIS, window_km2=0.25)
    assert a.border_kind == "admin"
    assert Polygon(a.window).area == pytest.approx(0.25e6, rel=1e-3)
