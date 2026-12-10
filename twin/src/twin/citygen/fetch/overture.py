"""Overture Maps through the `overturemaps` client: building footprints and places of the window.

Overture merges OSM with other footprints (Google, Microsoft open buildings) and with places from
commercial sources, so it fills gaps where OSM is thin. The client reads GeoParquet over HTTP for the
window's lon/lat bounding box; the shapes that do not touch the window itself are dropped.

Columns relied on (checked on release 2026-11-18.0, schema 2.0.0): building id, names.primary,
height, num_floors, class, subtype, roof_shape, roof_color, facade_color (the colours are empty in most places); place id, names.primary, confidence, basic_category, taxonomy.hierarchy.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

import geopandas as gpd

from twin.citygen.area import window_lonlat
from twin.citygen.fetch.common import FetchError, outline_of, point_of, to_local_frame, window_polygon
from twin.citygen.kinds import normalise_colour, specific_kind
from twin.citygen.types import Area, RawBuilding, RawPlace

MIN_PLACE_CONFIDENCE = 0.5   # Overture's own score that the place exists; below it many are stale or duplicates

# A place's taxonomy hierarchy (most general first, e.g. ["health_care", "hospital"]) -> our category.
# The first rule whose name is anywhere in the hierarchy wins, so emergency stations come first.
HIERARCHY_CATEGORY: tuple[tuple[str, str], ...] = (
    ("hospital", "hospital"),
    ("police_station", "police_station"),
    ("fire_station", "fire_station"),
    ("place_of_worship", "worship"),
    ("park", "park"),
    ("museum", "attraction"),
    ("historic_site", "attraction"),
    ("memorial_site", "attraction"),
    ("science_attraction", "attraction"),
    ("animal_attraction", "attraction"),
    ("place_of_learning", "school"),
    ("food_and_drink", "food"),
    ("shopping", "shop"),
)


def _read(overture_type: str, area: Area) -> gpd.GeoDataFrame:
    """Every feature of a type in the window's lon/lat bounding box."""
    import overturemaps.core as core

    bbox = window_lonlat(area).bounds   # (west, south, east, north), the client's (xmin, ymin, xmax, ymax)
    try:
        gdf = core.geodataframe(overture_type, bbox=bbox)
    except Exception as e:   # the client surfaces network trouble as OSError, pyarrow or fsspec errors
        raise FetchError(f"could not fetch Overture {overture_type}s: {e}") from e
    return gdf.set_crs("EPSG:4326", allow_override=True) if not gdf.empty else gdf


def _in_window(gdf: gpd.GeoDataFrame, area: Area) -> tuple[gpd.GeoDataFrame, list]:
    """The rows touching the window, and their geometries in local metres."""
    if gdf.empty:
        return gdf, []
    local = to_local_frame(gdf, area)
    keep = local.intersects(window_polygon(area)).to_numpy()
    return gdf[keep], list(local[keep])


def _num(value: Any) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return float(value)


def _text(value: Any) -> str | None:
    """A string cell, or None for a missing one (pandas reads a null string as None or NaN)."""
    return value if isinstance(value, str) and value else None


def primary_name(names: Any) -> str | None:
    """names.primary of an Overture names struct (a dict once read into pandas)."""
    if isinstance(names, dict):
        return _text(names.get("primary"))
    return None


def _rows(gdf: gpd.GeoDataFrame, columns: Iterable[str]) -> list[dict[str, Any]]:
    present = [c for c in columns if c in gdf.columns]
    return [dict(zip(present, values)) for values in gdf[present].itertuples(index=False, name=None)]


def buildings(area: Area) -> list[RawBuilding]:
    """The Overture building footprints touching the window, in local metres."""
    gdf, geoms = _in_window(_read("building", area), area)
    out = []
    columns = ("id", "names", "height", "num_floors", "class", "subtype", "roof_shape", "roof_color", "facade_color")
    for geom, row in zip(geoms, _rows(gdf, columns)):
        ring = outline_of(geom)
        if ring is None:
            continue
        height, floors = _num(row.get("height")), _num(row.get("num_floors"))
        roof = _text(row.get("roof_shape"))
        out.append(RawBuilding(outline=ring, source="overture", height_m=height if height and height > 0 else None,
                               floors=int(floors) if floors and floors >= 1 else None,
                               kind=specific_kind(_text(row.get("class")), _text(row.get("subtype"))),
                               name=primary_name(row.get("names")), source_id=_text(row.get("id")),
                               roof_shape=roof.lower() if roof else None,
                               roof_color=normalise_colour(row.get("roof_color")),
                               facade_color=normalise_colour(row.get("facade_color"))))
    return out


def place_category(basic_category: str | None, hierarchy: Iterable[str] | None) -> str | None:
    """Our category for an Overture place, from its taxonomy hierarchy (and basic_category, which is
    one of the hierarchy's levels); None when it is none of ours."""
    levels = {str(h) for h in (hierarchy if hierarchy is not None else ())}
    if isinstance(basic_category, str):
        levels.add(basic_category)
    for name, category in HIERARCHY_CATEGORY:
        if name in levels:
            return category
    return None


def places(area: Area) -> list[RawPlace]:
    """The Overture places in the window that fit our categories, as points in local metres."""
    gdf, geoms = _in_window(_read("place", area), area)
    out = []
    for geom, row in zip(geoms, _rows(gdf, ("id", "names", "confidence", "basic_category", "taxonomy"))):
        confidence = _num(row.get("confidence"))
        if confidence is not None and confidence < MIN_PLACE_CONFIDENCE:
            continue
        taxonomy = row.get("taxonomy") if isinstance(row.get("taxonomy"), dict) else {}
        category = place_category(row.get("basic_category"), taxonomy.get("hierarchy"))
        point = point_of(geom)
        if category is None or point is None:
            continue
        out.append(RawPlace(x=point[0], y=point[1], category=category, name=primary_name(row.get("names")),
                            source="overture", source_id=_text(row.get("id"))))
    return out

