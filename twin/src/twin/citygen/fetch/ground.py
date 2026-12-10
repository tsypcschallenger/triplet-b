"""Overture Maps land use, land cover, land and water of the window: the ground under the streets and buildings.

Each Overture type is read for the window's lon/lat bounding box, projected to local metres, and every
polygon part becomes a RawGround of one of twin.world.spec.GROUND_KINDS.

Columns and values relied on (checked on release 2026-11-18.0 for Tunis and Lyon windows of 0.25 km2):
  land_use    subtype (park, managed, education, residential, developed, pedestrian, horticulture, ...)
              and class (village_green, grass, school, retail, plaza, flowerbed, ...), names.primary
  land_cover  subtype (crop, forest, grass, urban, barren, shrub, ...): a coarse satellite classification whose
              polygons are huge, so it only fills what the mapped land use leaves uncovered
  land        subtype and class; its polygons are scrub or the landmass itself, its points are single trees
  water       subtype (river, stream, physical, ...) and class (river, bay, lake, ...); streams and some
              rivers come as lines, which are given a width here
"""
from __future__ import annotations

from typing import Any

import geopandas as gpd
import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry

from twin.citygen.fetch.common import FetchError, to_local_frame, window_polygon
from twin.citygen.fetch.overture import _read, _text, primary_name
from twin.citygen.types import Area, RawGround

COVER_MARGIN_M = 30.0     # land cover is cut to the window plus this, so the cut edge is never seen
LINE_WIDTH_M = {"stream": 3.0, "canal": 6.0, "drain": 2.0, "ditch": 2.0, "river": 8.0}   # full width of a water line
DEFAULT_LINE_WIDTH_M = 4.0

# Land use: the class is the specific word, tried first, then the subtype. None means "carries no information".
LAND_USE_CLASS: dict[str, str | None] = {
    "village_green": "park", "grass": "grass", "flowerbed": "park", "garden": "park", "playground": "park",
    "recreation_ground": "park", "golf_course": "park", "park": "park", "dog_park": "park", "common": "park",
    "forest": "wood", "wood": "wood", "meadow": "grass", "scrub": "grass", "orchard": "farmland",
    "vineyard": "farmland", "farmland": "farmland", "farmyard": "farmland", "allotments": "farmland",
    "retail": "commercial", "commercial": "commercial", "residential": "residential",
    "industrial": "industrial", "railway": "industrial", "quarry": "industrial", "landfill": "industrial",
    "school": "institutional", "college": "institutional", "university": "institutional", "kindergarten": "institutional",
    "hospital": "institutional", "military": "institutional", "cemetery": "institutional", "religious": "institutional",
    "plaza": "other", "pedestrian": "other", "sand": "sand", "beach": "sand",
}
LAND_USE_SUBTYPE: dict[str, str | None] = {
    "park": "park", "golf": "park", "recreation": "park", "horticulture": "park", "protected": "park",
    "managed": "grass", "agriculture": "farmland", "winery": "farmland", "residential": "residential",
    "education": "institutional", "military": "institutional", "religious": "institutional",
    "cemetery": "institutional", "grave_yard": "institutional", "medical": "institutional",
    "entertainment": "commercial", "construction": "other", "resource_extraction": "industrial",
    "transportation": "other", "pedestrian": "other", "developed": "other", "campground": "park",
    "aboriginal": None,
}
# Land cover is a satellite classification: urban says nothing, snow and moss do not occur in a city.
LAND_COVER_SUBTYPE: dict[str, str | None] = {
    "forest": "wood", "mangrove": "wood", "grass": "grass", "shrub": "grass", "moss": "grass",
    "crop": "farmland", "barren": "sand", "urban": None, "snow": None,
}
LAND_SUBTYPE: dict[str, str | None] = {
    "forest": "wood", "tree": "wood", "grass": "grass", "shrub": "grass", "sand": "sand", "desert": "sand",
    "wetland": "grass", "land": None, "physical": None, "rock": None, "reef": None, "glacier": None, "crater": None,
}
WATER_SUBTYPES_SKIPPED = frozenset({"spring", "fountain", "water_storage", "wastewater", "pool", "swimming_pool"})   # too small or not open water


def kind_of_land_use(subtype: Any, cls: Any) -> str | None:
    """Our ground kind for an Overture land_use feature; None when it says nothing (skipped)."""
    if isinstance(cls, str) and cls in LAND_USE_CLASS:
        return LAND_USE_CLASS[cls]
    if isinstance(subtype, str) and subtype in LAND_USE_SUBTYPE:
        return LAND_USE_SUBTYPE[subtype]
    return "other" if isinstance(subtype, str) or isinstance(cls, str) else None


def kind_of_land_cover(subtype: Any) -> str | None:
    return LAND_COVER_SUBTYPE.get(subtype) if isinstance(subtype, str) else None


def kind_of_land(subtype: Any, cls: Any) -> str | None:
    """Only polygons reach here: a scrub or forest patch. The landmass and mountain ranges say nothing."""
    if isinstance(cls, str) and cls in ("scrub", "shrubbery", "wood", "forest", "grass"):
        return {"scrub": "grass", "shrubbery": "grass", "wood": "wood", "forest": "wood", "grass": "grass"}[cls]
    return LAND_SUBTYPE.get(subtype) if isinstance(subtype, str) else None


def kind_of_water(subtype: Any, cls: Any) -> str | None:
    """Open water, or None for the small stuff (pools, fountains) that is not worth drawing."""
    if subtype in WATER_SUBTYPES_SKIPPED or cls in WATER_SUBTYPES_SKIPPED:
        return None
    return "water"


def polygons_of(geom: BaseGeometry | None, line_width_m: float = DEFAULT_LINE_WIDTH_M) -> list[Polygon]:
    """Every polygon part of a geometry; a line becomes a strip of the given width, a point has no area."""
    if geom is None or geom.is_empty:
        return []
    if geom.geom_type in ("LineString", "MultiLineString"):
        return polygons_of(geom.buffer(line_width_m / 2, cap_style="flat"))
    if isinstance(geom, Polygon):
        return [geom] if geom.area > 0 else []
    if isinstance(geom, MultiPolygon) or geom.geom_type == "GeometryCollection":
        return [p for part in geom.geoms for p in polygons_of(part, line_width_m)]
    return []


def _rows(gdf: gpd.GeoDataFrame, columns: tuple[str, ...]) -> list[dict[str, Any]]:
    present = [c for c in columns if c in gdf.columns]
    return [dict(zip(present, values)) for values in gdf[present].itertuples(index=False, name=None)]


def _local(overture_type: str, area: Area) -> tuple[list[dict[str, Any]], list[BaseGeometry]]:
    """The rows of a type and their geometries in local metres (repaired, since land cover is often invalid)."""
    gdf = _read(overture_type, area)
    if gdf.empty:
        return [], []
    geoms = [shapely.make_valid(g) if g is not None and not g.is_valid else g for g in to_local_frame(gdf, area)]
    return _rows(gdf, ("names", "subtype", "class")), geoms


def _pieces(geoms_kinds: list[tuple[BaseGeometry, str, str | None]], line_width: list[float]) -> list[RawGround]:
    out = []
    for (geom, kind, name), width in zip(geoms_kinds, line_width):
        for poly in polygons_of(geom, width):
            out.append(RawGround(outline=tuple((float(x), float(y)) for x, y in list(poly.exterior.coords)[:-1]),
                                 kind=kind, name=name))
    return out


def _mapped(overture_type: str, area: Area, kind_of) -> tuple[list[RawGround], list[BaseGeometry]]:
    """The ground pieces of a type, and the polygons they cover (for cutting land cover back)."""
    rows, geoms = _local(overture_type, area)
    keep, widths, covers = [], [], []
    for row, geom in zip(rows, geoms):
        kind = kind_of(row.get("subtype"), row.get("class"))
        if kind is None:
            continue
        keep.append((geom, kind, primary_name(row.get("names"))))
        widths.append(LINE_WIDTH_M.get(row.get("class") or row.get("subtype"), DEFAULT_LINE_WIDTH_M))
        covers.extend(polygons_of(geom, widths[-1]))
    return _pieces(keep, widths), covers


def _cover(area: Area, taken: list[BaseGeometry]) -> list[RawGround]:
    """Land cover cut to the window and cut back to what land use and water do not already say."""
    rows, geoms = _local("land_cover", area)
    frame = window_polygon(area).buffer(COVER_MARGIN_M)
    taken_union = shapely.union_all(taken) if taken else None
    out = []
    for row, geom in zip(rows, geoms):
        kind = kind_of_land_cover(row.get("subtype"))
        if kind is None:
            continue
        piece = geom.intersection(frame)
        if taken_union is not None:
            piece = piece.difference(taken_union)
        out.extend(_pieces([(piece, kind, None)], [DEFAULT_LINE_WIDTH_M]))
    return out


def ground(area: Area) -> list[RawGround]:
    """The ground of the window from Overture, in local metres. Raises FetchError when Overture cannot be read."""
    try:
        use, use_cover = _mapped("land_use", area, kind_of_land_use)
        water, water_cover = _mapped("water", area, kind_of_water)
        land, land_cover_taken = _mapped("land", area, kind_of_land)
        cover = _cover(area, use_cover + water_cover + land_cover_taken)
    except FetchError:
        raise
    except Exception as e:  # noqa: BLE001  a malformed geometry must not look like an empty answer
        raise FetchError(f"could not read Overture ground: {e}") from e
    return cover + land + use + water
