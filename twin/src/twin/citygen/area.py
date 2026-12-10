"""Where the city is: its border, and the window of it the Twin simulates in detail.

`resolve` turns what the user gave (a place name, a click on the globe, a drawn box) into an Area.
A place name is geocoded with Nominatim (through OSMnx) to its administrative border. The window is a
square around the chosen centre, clipped to the border. Everything after this step works in local
metres: the local UTM zone, moved so the window centre is (0, 0), so distances are true to a few
parts in ten thousand over a few kilometres.
"""
from __future__ import annotations

import math
import re
import unicodedata
from functools import lru_cache

import numpy as np
import shapely
from pyproj import CRS, Transformer
from pyproj.aoi import AreaOfInterest
from pyproj.database import query_utm_crs_info
from shapely.geometry import MultiPolygon, Point as ShapelyPoint, Polygon, box as shapely_box
from shapely.geometry.base import BaseGeometry

from twin.citygen.types import Area, Outline, Point

MIN_WINDOW_KM2 = 0.25
MAX_WINDOW_KM2 = 4.0
MIN_WINDOW_SHARE = 0.5       # a window clipped by the border to less than this share of the asked area is refused
DEFAULT_BOX_SIDE_M = 5000.0  # the border drawn around a click when no box is given
BORDERS = ("admin", "box")
_ORIGIN = ShapelyPoint(0.0, 0.0)


class AreaError(ValueError):
    """The area cannot be resolved: unknown place, geocoder unreachable, or a window that does not fit."""


# ---- coordinates ------------------------------------------------------------------------------

def utm_crs(lon: float, lat: float) -> str:
    """The WGS 84 UTM zone a point falls in, as "EPSG:326xx" (north) or "EPSG:327xx" (south)."""
    infos = query_utm_crs_info(datum_name="WGS 84",
                               area_of_interest=AreaOfInterest(lon, lat, lon, lat))
    if not infos:
        raise AreaError(f"no UTM zone covers ({lon}, {lat})")
    return f"{infos[0].auth_name}:{infos[0].code}"


@lru_cache(maxsize=64)
def _to_crs(crs: str) -> Transformer:
    return Transformer.from_crs(CRS.from_epsg(4326), CRS.from_user_input(crs), always_xy=True)


@lru_cache(maxsize=64)
def _from_crs(crs: str) -> Transformer:
    return Transformer.from_crs(CRS.from_user_input(crs), CRS.from_epsg(4326), always_xy=True)


def _origin_in_crs(lon: float, lat: float, crs: str) -> Point:
    x, y = _to_crs(crs).transform(lon, lat)
    return float(x), float(y)


def crs_origin(area: Area) -> Point:
    """The window centre in the area's projected CRS: local = projected minus this."""
    return _origin_in_crs(area.origin_lon, area.origin_lat, area.crs)


def local_converters(lon0: float, lat0: float, crs: str):
    """(to_local, to_lonlat) for local metres with (0, 0) at (lon0, lat0)."""
    fwd, inv = _to_crs(crs), _from_crs(crs)
    ox_, oy_ = _origin_in_crs(lon0, lat0, crs)

    def to_local(lon: float, lat: float) -> Point:
        x, y = fwd.transform(lon, lat)
        return float(x - ox_), float(y - oy_)

    def to_lonlat(x: float, y: float) -> Point:
        lon, lat = inv.transform(x + ox_, y + oy_)
        return float(lon), float(lat)

    return to_local, to_lonlat


def map_xy(func, geom: BaseGeometry) -> BaseGeometry:
    """Apply a point converter that takes two floats (to_local, to_lonlat) to every vertex of a geometry."""
    return shapely.transform(geom, lambda coords: np.array([func(x, y) for x, y in coords], dtype=float).reshape(-1, 2))


def window_lonlat(area: Area, margin_m: float = 0.0) -> Polygon:
    """The detail window in lon/lat, grown by margin_m metres: the polygon to ask the data sources for."""
    poly = Polygon(area.window)
    if margin_m > 0:
        poly = poly.buffer(margin_m, join_style="mitre")
    return map_xy(area.to_lonlat, poly)


# ---- window and border ------------------------------------------------------------------------

def square(side_m: float) -> Polygon:
    """A square of the given side centred on (0, 0)."""
    h = side_m / 2
    return shapely_box(-h, -h, h, h)


def _part_at_origin(geom: BaseGeometry) -> Polygon:
    """One polygon of a clipped shape: the part holding (0, 0), or else the largest part."""
    if isinstance(geom, Polygon):
        return geom
    parts = [g for g in getattr(geom, "geoms", ()) if isinstance(g, Polygon)]
    if not parts:
        raise AreaError("the window does not overlap the border")
    for part in parts:
        if part.covers(_ORIGIN):
            return part
    return max(parts, key=lambda p: p.area)


def clip_window(border_local: Polygon, window_km2: float) -> Polygon:
    """The window square of window_km2 around (0, 0), clipped to the border.

    Raises AreaError when the border leaves less than MIN_WINDOW_SHARE of it, since a sliver of a
    window would not hold a street network worth simulating."""
    if not MIN_WINDOW_KM2 <= window_km2 <= MAX_WINDOW_KM2:
        raise AreaError(f"window must be {MIN_WINDOW_KM2} to {MAX_WINDOW_KM2} km2, got {window_km2}")
    want = square(math.sqrt(window_km2) * 1000.0)
    clipped = want.intersection(border_local)
    if clipped.is_empty:
        raise AreaError("the window lies outside the border; pick a centre inside the city")
    part = _part_at_origin(clipped)
    if part.area < MIN_WINDOW_SHARE * want.area:
        raise AreaError(f"the border leaves only {part.area / 1e6:.2f} km2 of the {window_km2} km2 window; "
                        "pick a centre further inside the city or a smaller window")
    return part


def default_centre(border_lonlat: Polygon) -> Point:
    """A point inside the border near its middle: the centroid, or a representative point when the
    centroid falls outside (a crescent shaped city, a coastline)."""
    c = border_lonlat.centroid
    if not border_lonlat.covers(c):
        c = border_lonlat.representative_point()
    return float(c.x), float(c.y)


def _outer(geom: BaseGeometry, near: Point | None = None) -> Polygon:
    """One polygon of a border without holes: the part holding `near`, or else the largest part."""
    if isinstance(geom, MultiPolygon):
        parts = list(geom.geoms)
        hit = [p for p in parts if near is not None and p.covers(ShapelyPoint(near))]
        geom = hit[0] if hit else max(parts, key=lambda p: p.area)
    if not isinstance(geom, Polygon):
        raise AreaError(f"the border is a {geom.geom_type}, not a polygon")
    return Polygon(geom.exterior)


def outline(poly: Polygon) -> Outline:
    return tuple((float(x), float(y)) for x, y in list(poly.exterior.coords)[:-1])


# ---- naming ----------------------------------------------------------------------------------

def slug(name: str, centre: Point, window_km2: float) -> str:
    """A file-safe id: ascii name, the centre to 4 decimals (about 10 m) and the window size,
    e.g. "tunis-tunisia-36.8008n-10.1800e-1km2"."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-") or "area"
    lon, lat = centre
    ns = f"{abs(lat):.4f}{'n' if lat >= 0 else 's'}"
    ew = f"{abs(lon):.4f}{'e' if lon >= 0 else 'w'}"
    return f"{words}-{ns}-{ew}-{window_km2:g}km2"


# ---- geocoding (the only network call here) ---------------------------------------------------

def geocode(query: str) -> tuple[BaseGeometry, Point]:
    """The place's administrative border (or its point, when Nominatim has no polygon) and its
    geocoded point, in lon/lat. Results are cached by OSMnx; Nominatim's 1 request a second limit is
    kept by OSMnx too."""
    import osmnx as ox
    import requests
    from osmnx._errors import InsufficientResponseError, ResponseStatusCodeError

    from twin.citygen.fetch.common import configure_osmnx
    configure_osmnx()
    try:
        try:
            gdf = ox.geocode_to_gdf(query)
        except TypeError:
            # no (multi)polygon among the results: take the best match, a point, and draw a box
            gdf = ox.geocode_to_gdf(query, which_result=1)
    except InsufficientResponseError as e:
        raise AreaError(f"place not found: {query!r}") from e
    except (requests.exceptions.RequestException, ResponseStatusCodeError) as e:
        raise AreaError(f"could not reach the geocoder for {query!r}: {e}") from e
    row = gdf.iloc[0]
    return row.geometry, (float(row["lon"]), float(row["lat"]))


# ---- resolve ---------------------------------------------------------------------------------

def _box_around(centre: Point, side_m: float) -> Polygon:
    crs = utm_crs(*centre)
    _, to_lonlat = local_converters(centre[0], centre[1], crs)
    return map_xy(to_lonlat, square(side_m))


def _border_lonlat(query_geom: BaseGeometry | None, border: str, box: tuple[float, float, float, float] | None,
                   centre: Point | None, fallback_centre: Point | None) -> tuple[Polygon, str]:
    """The border polygon in lon/lat and its kind."""
    if box is not None:
        west, south, east, north = box
        if not (west < east and south < north):
            raise AreaError(f"box must be (west, south, east, north), got {box}")
        return shapely_box(west, south, east, north), "box"
    if border == "admin" and isinstance(query_geom, (Polygon, MultiPolygon)):
        return _outer(query_geom, centre), "admin"
    around = centre or fallback_centre
    if around is None:
        raise AreaError("a box border needs a centre or a box")
    return _box_around(around, DEFAULT_BOX_SIDE_M), "box"


def resolve(query: str | None = None, *, centre: Point | None = None, window_km2: float = 1.0,
            border: str = "admin", box: tuple[float, float, float, float] | None = None) -> Area:
    """The area for a place name, a click (centre, as (lon, lat)) or a drawn box.

    - query: geocoded to its administrative border; when Nominatim has only a point for it, the
      border becomes a box around that point (border_kind "box").
    - centre: the window's centre; by default a point inside the border near its middle.
    - border "box", or a centre without a query: the border is `box` (west, south, east, north),
      or a 5 km square around the centre.
    - window_km2: the detail window, 0.25 to 4 km2, a square clipped to the border.
    """
    if border not in BORDERS:
        raise AreaError(f"border must be one of {BORDERS}, got {border!r}")
    if query is None and centre is None and box is None:
        raise AreaError("give a place name, a centre or a box")
    if query is None:
        border = "box"

    query_geom, query_point = geocode(query) if query is not None else (None, None)
    if query_geom is not None and not isinstance(query_geom, (Polygon, MultiPolygon)):
        border = "box"
    if border == "box" and box is not None and centre is None:
        west, south, east, north = box
        centre = ((west + east) / 2, (south + north) / 2)

    border_ll, kind = _border_lonlat(query_geom, border, box if border == "box" else None, centre, query_point)
    if centre is None:
        centre = default_centre(border_ll)
    if not border_ll.covers(ShapelyPoint(centre)):
        raise AreaError(f"the centre {centre} is outside the border")

    lon0, lat0 = centre
    crs = utm_crs(lon0, lat0)
    to_local, to_lonlat = local_converters(lon0, lat0, crs)
    border_local = map_xy(to_local, border_ll)
    window = clip_window(border_local, window_km2)
    name = query if query is not None else f"{lat0:.4f}, {lon0:.4f}"
    return Area(name=name, slug=slug(query or "box", centre, window_km2), origin_lon=lon0, origin_lat=lat0,
                crs=crs, window=outline(window), border=outline(border_local), border_kind=kind,
                to_local=to_local, to_lonlat=to_lonlat)

