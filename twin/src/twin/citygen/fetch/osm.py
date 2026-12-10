"""OpenStreetMap through OSMnx: the drivable streets, the buildings and the places of an area.

Streets cover the window and a margin around it, so a street leaving the window keeps its far
junction; buildings and places cover the window only. Everything comes back in the area's local metres.
Signals are fetched as their own small query because OSMnx's simplification drops the street nodes
in the middle of a street, where OSM often puts a traffic light a few metres before the junction.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable
from typing import Any, TypeVar

import geopandas as gpd
import networkx as nx
import numpy as np
from shapely import affinity

from twin.citygen.area import crs_origin, window_lonlat
from twin.citygen.fetch.common import FetchError, configure_osmnx, outline_of, overpass_servers, point_of, to_local_frame
from twin.citygen.kinds import normalise_colour
from twin.citygen.types import Area, Point, RawBuilding, RawPlace, RawStreets

SIGNAL_SNAP_M = 25.0     # a light this close to a junction belongs to it (OSM often tags the stop line, not the node)
FEET_M = 0.3048

# OSM tag value -> place category, by tag, in the order they are tried: emergency stations win
# over anything else the same feature is tagged with.
AMENITY_CATEGORY = {
    "hospital": "hospital", "police": "police_station", "fire_station": "fire_station",
    "restaurant": "food", "cafe": "food", "fast_food": "food",
    "school": "school", "university": "school", "college": "school",
    "place_of_worship": "worship",
}
TOURISM_CATEGORY = {"attraction": "attraction", "museum": "attraction"}
LEISURE_CATEGORY = {"park": "park"}
PLACE_TAGS: dict[str, bool | str | list[str]] = {
    "amenity": list(AMENITY_CATEGORY), "shop": True,
    "tourism": list(TOURISM_CATEGORY), "leisure": list(LEISURE_CATEGORY),
}
EMERGENCY = ("hospital", "police_station", "fire_station")

T = TypeVar("T")


# ---- network --------------------------------------------------------------------------------

def _call(what: str, request: Callable[[], T], *, empty: T | None = None) -> T:
    """Run an OSMnx request; network failures become FetchError, "nothing found" becomes `empty`
    (or a FetchError when there is no empty answer)."""
    import requests
    from osmnx._errors import InsufficientResponseError, ResponseStatusCodeError

    import osmnx as ox

    configure_osmnx()
    failures: list[str] = []
    for server in overpass_servers():   # the next server when one is full or down
        ox.settings.overpass_url = server
        try:
            return request()
        except InsufficientResponseError as e:
            if empty is not None:
                return empty
            raise FetchError(f"OpenStreetMap has no {what} here") from e
        except (requests.exceptions.RequestException, ResponseStatusCodeError) as e:
            failures.append(f"{server}: {e}")
    raise FetchError(f"could not fetch {what} from OpenStreetMap: " + "; ".join(failures))


def _features(area: Area, tags: dict, what: str, margin_m: float = 0.0) -> gpd.GeoDataFrame:
    import osmnx as ox
    poly = window_lonlat(area, margin_m)
    return _call(what, lambda: ox.features_from_polygon(poly, tags), empty=gpd.GeoDataFrame())


# ---- streets --------------------------------------------------------------------------------

def localize_graph(graph: nx.MultiDiGraph, origin: Point, crs: str) -> nx.MultiDiGraph:
    """Move a graph projected to `crs` so `origin` (in that CRS) is (0, 0), in place.

    Lengths stay metric; graph["crs"] still names the CRS and graph["local_origin"] says how far the
    coordinates were moved, so projected = local + local_origin."""
    ox_, oy_ = origin
    for _, data in graph.nodes(data=True):
        data["x"] = float(data["x"] - ox_)
        data["y"] = float(data["y"] - oy_)
    for _, _, data in graph.edges(data=True):
        if "geometry" in data:
            data["geometry"] = affinity.translate(data["geometry"], xoff=-ox_, yoff=-oy_)
    graph.graph["crs"] = crs
    graph.graph["local_origin"] = (float(ox_), float(oy_))
    return graph


def mark_signals(graph: nx.MultiDiGraph, lights: Iterable[Point], snap_m: float = SIGNAL_SNAP_M) -> set[int]:
    """The nodes with a traffic light: those tagged highway=traffic_signals, and for each light that is
    not a node of the graph the nearest node within snap_m."""
    tagged = {n for n, d in graph.nodes(data=True) if _has_value(d.get("highway"), "traffic_signals")}
    nodes = list(graph.nodes)
    if not nodes:
        return tagged
    xy = np.array([(graph.nodes[n]["x"], graph.nodes[n]["y"]) for n in nodes])
    for lx, ly in lights:
        dist = np.hypot(xy[:, 0] - lx, xy[:, 1] - ly)
        i = int(np.argmin(dist))
        if dist[i] <= snap_m:
            tagged.add(nodes[i])
    return tagged


def _has_value(tag: Any, value: str) -> bool:
    """OSMnx keeps a node tag as a string, or a list when simplification merged several."""
    return tag == value or (isinstance(tag, list) and value in tag)


def streets(area: Area, margin_m: float = 150.0) -> RawStreets:
    """The drivable streets of the window and margin_m around it, simplified, in local metres."""
    import osmnx as ox

    poly = window_lonlat(area, margin_m)
    graph = _call("drivable streets", lambda: ox.graph_from_polygon(
        poly, network_type="drive", simplify=True, truncate_by_edge=True))
    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        raise FetchError("OpenStreetMap has no drivable streets here")
    graph = ox.project_graph(graph, to_crs=area.crs)
    localize_graph(graph, crs_origin(area), area.crs)

    lights = _features(area, {"highway": "traffic_signals"}, "traffic signals", margin_m)
    points = [p for p in (point_of(g) for g in _local_geoms(lights, area)) if p is not None]
    return RawStreets(graph=graph, signals=mark_signals(graph, points))


# ---- buildings and places -------------------------------------------------------------------

_NUMBER = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(m|meters?|metres?|ft|feet|')?\s*$", re.IGNORECASE)
_LEVELS = re.compile(r"^\s*(\d+)(?:[.,]\d+)?\s*$")


def parse_height(value: Any) -> float | None:
    """A height tag in metres: "12", "12 m", "12.5m", "12,5", "40 ft"; None for anything else."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    m = _NUMBER.match(str(value))
    if not m:
        return None
    metres = float(m.group(1).replace(",", "."))
    if (m.group(2) or "").lower() in ("ft", "feet", "'"):
        metres *= FEET_M
    return metres if metres > 0 else None


def parse_floors(value: Any) -> int | None:
    """building:levels as a whole number of floors above ground ("3", "3.5" -> 3); None if unreadable."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    m = _LEVELS.match(str(value))
    floors = int(m.group(1)) if m else 0
    return floors if floors >= 1 else None


def place_category(tags: dict[str, Any]) -> str | None:
    """The place category of an OSM feature's tags, or None when it is none of ours."""
    amenity = tags.get("amenity")
    by_tag = (
        AMENITY_CATEGORY.get(amenity) if isinstance(amenity, str) else None,
        TOURISM_CATEGORY.get(tags.get("tourism")) if isinstance(tags.get("tourism"), str) else None,
        LEISURE_CATEGORY.get(tags.get("leisure")) if isinstance(tags.get("leisure"), str) else None,
        "shop" if isinstance(tags.get("shop"), str) and tags.get("shop") != "no" else None,
    )
    found = [c for c in by_tag if c]
    for c in EMERGENCY:
        if c in found:
            return c
    return found[0] if found else None


def _text(value: Any) -> str | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return str(value)


def _roof_shape(value: Any) -> str | None:
    """The roof:shape tag lower-cased; None when missing."""
    text = _text(value)
    return text.strip().lower() or None if text else None


def _source_id(index: Any) -> str | None:
    """OSMnx indexes features by (element, id), e.g. ("way", 123) -> "way/123"."""
    if isinstance(index, tuple) and len(index) == 2:
        return f"{index[0]}/{index[1]}"
    return None


def _local_geoms(gdf: gpd.GeoDataFrame, area: Area) -> list:
    if gdf.empty or "geometry" not in gdf:
        return []
    return list(to_local_frame(gdf, area))


def _rows(gdf: gpd.GeoDataFrame, columns: Iterable[str]) -> list[dict[str, Any]]:
    present = [c for c in columns if c in gdf.columns]
    return [dict(zip(present, values)) for values in gdf[present].itertuples(index=False, name=None)] \
        if present else [{} for _ in range(len(gdf))]


def buildings(area: Area) -> list[RawBuilding]:
    """The OSM building footprints touching the window, in local metres."""
    gdf = _features(area, {"building": True}, "buildings")
    out = []
    for idx, geom, tags in zip(gdf.index, _local_geoms(gdf, area),
                               _rows(gdf, ("building", "height", "building:levels", "name", "roof:shape",
                                           "roof:colour", "building:colour"))):
        ring = outline_of(geom)
        if ring is None:
            continue
        kind = _text(tags.get("building"))
        out.append(RawBuilding(outline=ring, source="osm", height_m=parse_height(tags.get("height")),
                               floors=parse_floors(tags.get("building:levels")),
                               kind=None if kind == "yes" else kind, name=_text(tags.get("name")),
                               source_id=_source_id(idx), roof_shape=_roof_shape(tags.get("roof:shape")),
                               roof_color=normalise_colour(tags.get("roof:colour")),
                               facade_color=normalise_colour(tags.get("building:colour"))))
    return out


def places(area: Area) -> list[RawPlace]:
    """Emergency stations and the places people go to, in the window, as points in local metres."""
    gdf = _features(area, PLACE_TAGS, "places")
    out = []
    for idx, geom, tags in zip(gdf.index, _local_geoms(gdf, area),
                               _rows(gdf, ("amenity", "shop", "tourism", "leisure", "name"))):
        category = place_category(tags)
        point = point_of(geom)
        if category is None or point is None:
            continue
        out.append(RawPlace(x=point[0], y=point[1], category=category, name=_text(tags.get("name")),
                            source="osm", source_id=_source_id(idx)))
    return out
