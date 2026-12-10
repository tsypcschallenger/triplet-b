"""The ground under a city fitted to the window: parks, water, woods and land use the viewer can draw.

    fit(raw, window) -> (GroundArea, ...)

Steps, each a small function below: repair and clip each piece to the window (a little beyond it, so no edge
shows), simplify, drop the tiny and the duplicates, put the big background kinds first and water, parks and
woods on top, and keep the total point count the viewer has to draw under a cap.

Holes are not kept. A lake in a park is drawn because water comes after parks in the order, not because the
park has a hole; a park around a courtyard of another kind shows the courtyard the same way when that
kind is later in the order.
"""
from __future__ import annotations

import shapely
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.polygon import orient

from twin.citygen.types import Outline, RawGround
from twin.world.spec import GROUND_KINDS, GroundArea

CLIP_MARGIN_M = 20.0     # pieces run this far past the window
SIMPLIFY_M = 1.0         # removes survey jitter, not the shape of a park
MIN_AREA_M2 = 50.0       # smaller pieces are flowerbeds and slivers left by a clip
MAX_POINTS = 20000       # the viewer builds a mesh from every point
ROUND_M = 0.1            # coordinates are rounded to this, which also makes duplicates equal

# Drawing order, first is lowest. Big background land uses first, so what is mapped on top of them shows.
KIND_ORDER = ("other", "residential", "commercial", "industrial", "institutional", "farmland", "grass", "sand",
              "wood", "park", "water")
assert set(KIND_ORDER) == set(GROUND_KINDS)


def _parts(geom) -> list[Polygon]:
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom]
    if isinstance(geom, MultiPolygon) or geom.geom_type == "GeometryCollection":
        return [p for g in geom.geoms for p in _parts(g)]
    return []


def _clean(outline: Outline, frame: Polygon, tolerance: float) -> list[Polygon]:
    """The valid, clipped, simplified polygon parts of one outline (exteriors only)."""
    if len(outline) < 3:
        return []
    poly = Polygon(outline)
    if not poly.is_valid:
        poly = shapely.make_valid(poly)
    out = []
    for part in _parts(poly.intersection(frame)):
        for piece in _parts(Polygon(part.exterior).simplify(tolerance, preserve_topology=True)):
            if piece.area >= MIN_AREA_M2:
                out.append(piece)
    return out


def _outline(poly: Polygon) -> Outline:
    ring = shapely.set_precision(poly, ROUND_M)
    pts = list(orient(ring).exterior.coords)[:-1] if isinstance(ring, Polygon) and not ring.is_empty else []
    return tuple((round(float(x), 1), round(float(y), 1)) for x, y in pts)


def _build(raw: list[RawGround], frame: Polygon, tolerance: float) -> list[GroundArea]:
    seen: set[tuple[str, Outline]] = set()
    out = []
    for item in raw:
        if item.kind not in GROUND_KINDS:
            continue
        for part in _clean(item.outline, frame, tolerance):
            outline = _outline(part)
            if len(outline) < 3 or (item.kind, outline) in seen:
                continue
            seen.add((item.kind, outline))
            out.append(GroundArea(kind=item.kind, outline=outline, name=item.name))
    return out


def _ordered(areas: list[GroundArea]) -> tuple[GroundArea, ...]:
    """By kind in drawing order; within a kind, biggest first then by position, so the order never varies."""
    def key(a: GroundArea):
        xs, ys = zip(*a.outline)
        return KIND_ORDER.index(a.kind), -abs(float(shapely.area(Polygon(a.outline)))), min(xs), min(ys)
    return tuple(sorted(areas, key=key))


def fit(raw: list[RawGround], window: Outline) -> tuple[GroundArea, ...]:
    """The ground pieces inside the window (and a margin), repaired, simplified and in drawing order."""
    frame = Polygon(window).buffer(CLIP_MARGIN_M, join_style="mitre")
    tolerance = SIMPLIFY_M
    areas = _build(raw, frame, tolerance)
    while sum(len(a.outline) for a in areas) > MAX_POINTS and tolerance < 64:
        tolerance *= 2
        areas = _build(raw, frame, tolerance)
    return _ordered(areas)
