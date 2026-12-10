"""Say what more buildings are, from what stands in them and around them.

    infer_kinds(buildings, places, ground) -> [Building]

The building data names a kind for few buildings (in a Tunis window, 32 of 731), but the same open data says
where the shops, schools, mosques and hospitals are, as points, and what the land under a block is used for.
A point inside a building's outline (or within PLACE_SNAP_M of it: the data's points are a few metres off) tells
what the building is; failing that, the land use under its centre gives a plain residential, commercial,
industrial or civic kind. A kind the data itself gave is never replaced.
"""
from __future__ import annotations

import dataclasses

from shapely import STRtree
from shapely.geometry import Point, Polygon

from twin.citygen.types import RawPlace
from twin.engine.buildings import Building
from twin.world.spec import GroundArea

PLACE_SNAP_M = 6.0
# a place of this category makes its building this kind; the more telling first when one building holds several
PLACE_KIND = {"hospital": "medical", "police_station": "emergency", "fire_station": "emergency", "school": "education",
              "worship": "religious", "attraction": "civic", "shop": "commercial", "food": "commercial"}
_PRIORITY = ("medical", "emergency", "education", "religious", "civic", "commercial")
GROUND_KIND = {"residential": "residential", "commercial": "commercial", "industrial": "industrial", "institutional": "civic"}
UNKNOWN = (None, "other")


def infer_kinds(buildings: list[Building], places: list[RawPlace], ground: tuple[GroundArea, ...] = ()) -> list[Building]:
    """The buildings, with a kind (and a name, from a place standing inside) where the data left it open."""
    if not buildings:
        return []
    polygons = [b.polygon for b in buildings]
    tree = STRtree(polygons)
    found: dict[int, list[tuple[RawPlace, bool]]] = {}
    for place in places:
        kind = PLACE_KIND.get(place.category)
        if kind is None:
            continue
        point = Point(place.x, place.y)
        inside = [int(i) for i in tree.query(point, predicate="intersects")]
        if inside:
            found.setdefault(min(inside), []).append((place, True))
            continue
        near = tree.query_nearest(point, max_distance=PLACE_SNAP_M, all_matches=False)
        if len(near):
            found.setdefault(int(near[0]), []).append((place, False))
    areas = [(GROUND_KIND[g.kind], Polygon(g.outline)) for g in ground if g.kind in GROUND_KIND and len(g.outline) >= 3]
    out = []
    for i, b in enumerate(buildings):
        changes: dict[str, str] = {}
        if b.kind in UNKNOWN:
            kind = _kind_from_places(found.get(i, []))
            kind = kind or _kind_from_ground(areas, b)
            if kind:
                changes["kind"] = kind
        if b.name is None:
            name = next((p.name for p, inside in found.get(i, []) if inside and p.name), None)
            if name:
                changes["name"] = name
        out.append(dataclasses.replace(b, **changes) if changes else b)
    return out


def _kind_from_places(hits: list[tuple[RawPlace, bool]]) -> str | None:
    kinds = {PLACE_KIND[p.category] for p, _ in hits}
    return next((k for k in _PRIORITY if k in kinds), None)


def _kind_from_ground(areas: list[tuple[str, Polygon]], b: Building) -> str | None:
    centre = Point(b.x, b.y)
    for kind, polygon in reversed(areas):   # the layer drawn last is the one you see
        if polygon.covers(centre):
            return kind
    return None
