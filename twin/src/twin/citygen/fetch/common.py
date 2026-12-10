"""What both open data sources share: the error they raise and the way their shapes become local metres.

A source hands over shapes in lon/lat; `to_local_frame` projects a GeoDataFrame to the area's CRS and
moves it so the window centre is (0, 0). A building keeps one ring (`outline_of`), a place one point
(`point_of`).
"""
from __future__ import annotations

import geopandas as gpd
from shapely import affinity
from shapely.geometry import MultiPolygon, Point as ShapelyPoint, Polygon
from shapely.geometry.base import BaseGeometry

from twin.citygen.area import crs_origin
from twin.citygen.types import Area, Outline, Point

USER_AGENT = "triplet-b-twin-citygen/0.1"   # generic on purpose: requests carry no personal data


class FetchError(RuntimeError):
    """The open data could not be fetched, or came back unusable (no streets at all)."""


CONNECT_TIMEOUT_S = 8.0   # per address: a host with a dead IPv4 or IPv6 route is skipped after this long


def fail_over_quickly() -> None:
    """Give up on one address of a host after CONNECT_TIMEOUT_S and try the next (IPv4 after IPv6 or the reverse).
    OSMnx gives every request one timeout, 180 s, for connecting and for reading the answer, and the HTTP client
    spends the whole of it on the first address: with one family dead, a lookup hangs for minutes though the
    other answers in a second. Only the connecting is capped; waiting for a big answer keeps its long timeout."""
    import socket  # noqa: PLC0415

    import urllib3.util.connection as connection  # noqa: PLC0415

    if getattr(connection.create_connection, "_twin_failover", False):
        return
    original = connection.create_connection

    def create_connection(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, *args, **kwargs):  # noqa: SLF001
        if not isinstance(timeout, (int, float)) or timeout > CONNECT_TIMEOUT_S:
            timeout = CONNECT_TIMEOUT_S
        return original(address, timeout, *args, **kwargs)

    create_connection._twin_failover = True  # type: ignore[attr-defined]
    connection.create_connection = create_connection


OVERPASS_URL_ENV = "TWIN_OVERPASS_URL"     # Overpass servers, comma separated, tried in this order
NOMINATIM_URL_ENV = "TWIN_NOMINATIM_URL"


# Public Overpass servers are shared and often full or broken (the main one answers "at capacity" for minutes), so a
# request goes to each in turn until one answers. A server of your own goes first in TWIN_OVERPASS_URL.
DEFAULT_OVERPASS_SERVERS = ("https://overpass.openstreetmap.fr/api", "https://overpass-api.de/api")


def overpass_servers() -> list[str]:
    import os  # noqa: PLC0415

    listed = [u.strip().rstrip("/") for u in os.environ.get(OVERPASS_URL_ENV, "").split(",") if u.strip()]
    return listed or list(DEFAULT_OVERPASS_SERVERS)


def configure_osmnx() -> None:
    """OSMnx set up for the Twin: a generic User-Agent (Nominatim and Overpass ask every client for one, and
    OSMnx's default names OSMnx itself), its cache in the city directory (the working directory may be read-only,
    and a cached answer spares the servers), and the servers, which can be changed when one is down."""
    import os  # noqa: PLC0415

    import osmnx as ox  # noqa: PLC0415

    from twin.citygen.package import city_dir  # noqa: PLC0415

    fail_over_quickly()
    ox.settings.http_user_agent = USER_AGENT
    ox.settings.use_cache = True
    ox.settings.cache_folder = str(city_dir() / ".cache" / "osmnx")
    ox.settings.overpass_url = overpass_servers()[0]
    if os.environ.get(NOMINATIM_URL_ENV):
        ox.settings.nominatim_url = os.environ[NOMINATIM_URL_ENV]


def to_local_frame(gdf: gpd.GeoDataFrame, area: Area) -> gpd.GeoSeries:
    """The geometries of a lon/lat GeoDataFrame in the area's local metres."""
    ox_, oy_ = crs_origin(area)
    projected = gdf.geometry.to_crs(area.crs)
    return projected.translate(xoff=-ox_, yoff=-oy_)


def translate_to_local(geom: BaseGeometry, area: Area) -> BaseGeometry:
    """A geometry already in the area's CRS, moved so the window centre is (0, 0)."""
    ox_, oy_ = crs_origin(area)
    return affinity.translate(geom, xoff=-ox_, yoff=-oy_)


def outline_of(geom: BaseGeometry | None) -> Outline | None:
    """A footprint's outer ring without the closing point; for a multipolygon the largest part's.

    Courtyards (holes) are dropped: the engine treats a building as one solid outline.
    Anything that is not a polygon (a node tagged building, a line) has no footprint."""
    if geom is None or geom.is_empty:
        return None
    if isinstance(geom, MultiPolygon):
        geom = max(geom.geoms, key=lambda part: part.area)
    if not isinstance(geom, Polygon) or geom.area <= 0:
        return None
    coords = list(geom.exterior.coords)[:-1]
    return tuple((float(x), float(y)) for x, y in coords)


def point_of(geom: BaseGeometry | None) -> Point | None:
    """Where a place is: the point itself, or the centroid of its outline."""
    if geom is None or geom.is_empty:
        return None
    pt = geom if isinstance(geom, ShapelyPoint) else geom.centroid
    return float(pt.x), float(pt.y)


def window_polygon(area: Area) -> Polygon:
    return Polygon(area.window)
