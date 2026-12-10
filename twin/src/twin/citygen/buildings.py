"""Real buildings fitted to the street graph: clear of the street corridors, each facing one street.

    fit(raw, graph, window) -> [Building]

The open data outlines do not know where the engine draws its streets: a street here is a straight centreline
with lanes, parking and sidewalks on each side, and its outline in the data may stand in that corridor. So
every outline is repaired, cut back to the building line of the streets around it, and given the street it
faces, with `front` just inside that street's corridor (as twin/world/buildings.py does for the two-block map).

Steps, each a small function below: combine the two sources, clean the outlines, cut the corridors out,
work out heights, find the street each faces, number them in a fixed order.
"""
from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass

import networkx as nx
import shapely
import shapely.ops
from shapely import STRtree
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.polygon import orient

from twin.citygen.kinds import kind_of
from twin.citygen.types import Outline, RawBuilding
from twin.engine.buildings import Building
from twin.engine.street_profile import building_line_offset

MIN_AREA_M2 = 20.0            # smaller pieces are sheds, kiosks or slivers left by a cut
SIMPLIFY_M = 0.3              # removes the survey jitter of the outlines, not their shape
KEEP_SHARE = 0.5              # a cut building must keep at least this share of its outline
OSM_OVERLAP_SHARE = 0.5       # an OSM outline covered more than this by Overture ones is already in Overture
FACE_INSET_M = 0.5            # `front` is this far inside the street corridor (world/buildings.py's value)
FIRE_STREET_M = 30.0          # the fire truck stands only on streets at least this long (engine/fire_response.py)
FIRE_STREET_SLACK_M = 10.0    # a long street this much further away still wins over a short nearer one
FLOOR_M = 3.2

# floors (low, high) by the data's own word when it gives no height: a plausible skyline, not a survey. A word that
# says what the building is (a house, an apartment block) is trusted whatever the footprint
FLOORS_BY_WORD = {
    "house": (1, 2), "detached": (1, 2), "semidetached_house": (1, 2), "terrace": (2, 3), "bungalow": (1, 1),
    "residential": (2, 5), "apartments": (4, 8), "commercial": (2, 5), "office": (4, 10), "retail": (1, 3),
    "industrial": (1, 2), "warehouse": (1, 2), "garage": (1, 1), "garages": (1, 1), "shed": (1, 1),
    "hospital": (3, 7), "school": (2, 3), "university": (3, 5), "religious": (1, 3), "mosque": (1, 3),
    "church": (1, 3), "hotel": (4, 10), "civic": (2, 4), "government": (2, 5), "public": (2, 4),
}
# floors by the engine kind, for kinds whose height does not follow the footprint
FLOORS_BY_KIND = {
    "industrial": (1, 2), "transport": (1, 2), "religious": (1, 3), "education": (2, 4), "medical": (3, 6),
    "emergency": (1, 3), "civic": (2, 4),
}
# floors by footprint area (upper bound m2, low, high) for the kinds that follow it: a 40 m2 building is never a
# tower and a 2000 m2 one is never a hut
FLOORS_BY_AREA = ((60.0, 1, 2), (150.0, 2, 4), (400.0, 2, 5), (1000.0, 3, 7), (math.inf, 4, 9))
MAX_FLOORS = 12
STOREY_M_BY_WORD = {"industrial": 6.0, "warehouse": 7.0, "religious": 6.0, "mosque": 6.0, "church": 7.0}
STOREY_M_BY_KIND = {"industrial": 6.0, "transport": 4.5, "religious": 6.0}


@dataclass(frozen=True)
class _Street:
    """One undirected street of the graph: its centreline and the building line on each side."""
    key: tuple[int, int]          # (smaller node id, larger)
    line: LineString              # from key[0] to key[1]
    right_m: float                # building line on the right of key[0] -> key[1]
    left_m: float                 # and on its left
    end_gap_m: float              # how far from each end a front may be: clear of the crossing street's corridor
    face: LineString              # the centreline without those ends: what a building can face. Measuring to it,
                                  # not to the whole line, keeps a building beyond a street's end from facing it

    @property
    def half_width_m(self) -> float:
        return max(self.right_m, self.left_m)


def fit(raw: list[RawBuilding], graph: nx.MultiDiGraph, window: Outline) -> list[Building]:
    """The buildings of `raw` inside `window`, clear of the streets of `graph`, each facing a street."""
    streets = street_segments(graph)
    if not streets:
        return []
    corridors = corridor_pieces(graph, streets)
    area = Polygon(window)
    placed: list[tuple[Polygon, RawBuilding]] = []
    for poly, rb in combine_sources(raw):
        if not area.covers(poly.centroid):
            continue
        cut = cut_corridors(poly, corridors)
        if cut is not None:
            placed.append((cut, rb))
    return _build(placed, streets)


# ---- streets and their corridors -------------------------------------------------------------

def _side_offset(graph: nx.MultiDiGraph, a: int, b: int) -> float:
    """The building line on the right of a -> b; a one-way street seen against its direction is symmetric."""
    return building_line_offset(graph, a, b) if graph.has_edge(a, b) else building_line_offset(graph, b, a)


def street_segments(graph: nx.MultiDiGraph) -> list[_Street]:
    """Every street once, in a fixed order (by node ids)."""
    keys = sorted({(min(u, v), max(u, v)) for u, v in graph.edges() if u != v})
    out = []
    for a, b in keys:
        na, nb = graph.nodes[a], graph.nodes[b]
        line = LineString([(na["x"], na["y"]), (nb["x"], nb["y"])])
        if line.length <= 0.0:
            continue
        right, left = _side_offset(graph, a, b), _side_offset(graph, b, a)
        gap = min(max(right, left), 0.45 * line.length)
        out.append(_Street(key=(a, b), line=line, right_m=right, left_m=left, end_gap_m=gap,
                           face=shapely.ops.substring(line, gap, line.length - gap)))
    return out


def corridor_pieces(graph: nx.MultiDiGraph, streets: list[_Street]) -> STRtree:
    """The ground no building may stand on: each street out to its wider building line, flat at the ends, and a
    disc at every junction as wide as its widest street. The discs round the outer side of a corner (where two
    flat ends leave a notch) and fill the wedge an acute junction leaves between its streets; the inner corner of
    a block stays square, as the sidewalks meet there."""
    pieces = [s.line.buffer(s.half_width_m, cap_style="flat") for s in streets]
    reach: dict[int, float] = {}
    for s in streets:
        for n in s.key:
            reach[n] = max(reach.get(n, 0.0), s.half_width_m)
    for n in sorted(reach):
        pieces.append(Point(graph.nodes[n]["x"], graph.nodes[n]["y"]).buffer(reach[n]))
    return STRtree(pieces)


# ---- outlines ---------------------------------------------------------------------------------

def clean_outline(outline: Outline) -> Polygon | None:
    """A valid simple polygon from a raw outline: repaired, its largest part, without holes (the engine draws an
    outline only), slightly simplified. None when nothing of at least MIN_AREA_M2 is left."""
    if len(outline) < 3:
        return None
    poly = _largest_polygon(shapely.make_valid(Polygon(outline)))
    if poly is None:
        return None
    poly = Polygon(poly.exterior).simplify(SIMPLIFY_M, preserve_topology=True)
    poly = _largest_polygon(poly)
    if poly is None or poly.area < MIN_AREA_M2:
        return None
    return orient(Polygon(poly.exterior), 1.0)


def _largest_polygon(geom) -> Polygon | None:
    """The largest polygon in any geometry (a repair or a cut can give several, or lines and points)."""
    if geom is None or geom.is_empty:
        return None
    parts = [geom] if isinstance(geom, Polygon) else [g for g in getattr(geom, "geoms", ()) if not g.is_empty]
    polys = []
    for p in parts:
        if isinstance(p, Polygon):
            polys.append(p)
        elif hasattr(p, "geoms"):
            found = _largest_polygon(p)
            if found is not None:
                polys.append(found)
    polys = [p for p in polys if p.area > 0.0]
    return max(polys, key=lambda p: (p.area, p.centroid.x, p.centroid.y)) if polys else None


def combine_sources(raw: list[RawBuilding]) -> list[tuple[Polygon, RawBuilding]]:
    """Overture's outlines, then each OSM one that Overture does not already have (covered by Overture outlines for
    no more than half of its area). Overture is built on OSM and more besides, so it goes first."""
    overture = [(p, rb) for rb in raw if rb.source == "overture" for p in [clean_outline(rb.outline)] if p is not None]
    tree = STRtree([p for p, _ in overture])
    out = list(overture)
    for rb in raw:
        if rb.source == "overture":
            continue
        poly = clean_outline(rb.outline)
        if poly is None:
            continue
        near = tree.query(poly, predicate="intersects")
        covered = shapely.union_all([overture[i][0] for i in near]).intersection(poly).area if len(near) else 0.0
        if covered <= OSM_OVERLAP_SHARE * poly.area:
            out.append((poly, rb))
    return out


def cut_corridors(poly: Polygon, corridors: STRtree) -> Polygon | None:
    """The outline with the street corridors cut out: its largest remaining part, if it is at least MIN_AREA_M2 and
    KEEP_SHARE of the outline (a building mostly in the street is a data error, not a building), else None."""
    near = corridors.query(poly, predicate="intersects")
    if not len(near):
        return poly
    rest = poly.difference(shapely.union_all(corridors.geometries.take(near)))
    part = _largest_polygon(rest)
    if part is None or part.area < MIN_AREA_M2 or part.area < KEEP_SHARE * poly.area:
        return None
    part = Polygon(part.exterior)
    return orient(part, 1.0) if part.is_valid else _largest_polygon(shapely.make_valid(part))


# ---- height -------------------------------------------------------------------------------------

def _seed(rb: RawBuilding, poly: Polygon) -> int:
    """A stable seed per building: its source id, else its position (never hash(), which changes per process)."""
    key = rb.source_id or f"{poly.centroid.x:.1f},{poly.centroid.y:.1f}"
    return int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], "big")


def _floors_range(rb: RawBuilding, kind: str, area_m2: float) -> tuple[int, int]:
    """(low, high) floors to draw from: the data's word, else the engine kind, else the footprint."""
    word = (rb.kind or "").strip().lower()
    if word in FLOORS_BY_WORD:
        return FLOORS_BY_WORD[word]
    if kind in FLOORS_BY_KIND:
        return FLOORS_BY_KIND[kind]
    low, high = next((lo, hi) for limit, lo, hi in FLOORS_BY_AREA if area_m2 < limit)
    return (min(low + 1, high), high) if kind == "hospitality" else (low, high)


def height_and_source(rb: RawBuilding, poly: Polygon) -> tuple[float, str]:
    """The height and how far to trust it: "data" (measured), "floors" (floors x FLOOR_M), or "guess" (a plausible
    height for the kind and footprint, the same for the same building on every run)."""
    if rb.height_m is not None and rb.height_m > 0:
        return float(rb.height_m), "data"
    if rb.floors is not None and rb.floors > 0:
        return rb.floors * FLOOR_M, "floors"
    kind = kind_of(rb.kind)
    low, high = _floors_range(rb, kind, poly.area)
    floors = min(random.Random(_seed(rb, poly)).randint(low, high), MAX_FLOORS)
    word = (rb.kind or "").strip().lower()
    storey = STOREY_M_BY_WORD.get(word, STOREY_M_BY_KIND.get(kind, FLOOR_M))
    return round(floors * storey, 1), "guess"


def height_of(rb: RawBuilding, poly: Polygon) -> float:
    """The data's height, else its floors x FLOOR_M, else a plausible height for its kind and footprint."""
    return height_and_source(rb, poly)[0]


# ---- the street it faces ---------------------------------------------------------------------------

def facing_street(poly: Polygon, streets: list[_Street], tree: STRtree, widest_m: float) -> _Street:
    """The street the building faces: the one whose building line is nearest, unless a street at least
    FIRE_STREET_M long is within FIRE_STREET_SLACK_M of that (the fire truck can stand in front of it there)."""
    nearest = int(tree.query_nearest(poly, all_matches=False)[0])
    # the nearest centreline need not have the nearest building line: a wider street a little further may
    reach = poly.distance(streets[nearest].face) + FIRE_STREET_SLACK_M + widest_m
    gaps = []
    for i in tree.query(poly, predicate="dwithin", distance=reach):
        s = streets[int(i)]
        gaps.append((max(0.0, poly.distance(s.face) - s.half_width_m), s.key, s))
    gaps.sort(key=lambda g: (g[0], g[1]))
    best_gap = gaps[0][0]
    long_enough = [g for g in gaps if g[2].line.length >= FIRE_STREET_M and g[0] <= best_gap + FIRE_STREET_SLACK_M]
    return (long_enough or gaps)[0][2]


def front_on(street: _Street, poly: Polygon) -> tuple[float, float]:
    """The point on the street's building line facing the building, FACE_INSET_M inside the corridor. Kept clear of
    the street's ends by the building line, so it does not fall inside the crossing street."""
    (ax, ay), (bx, by) = street.line.coords
    length = street.line.length
    ux, uy = (bx - ax) / length, (by - ay) / length
    c = poly.centroid
    along = min(max((c.x - ax) * ux + (c.y - ay) * uy, street.end_gap_m), length - street.end_gap_m)
    right = (c.x - ax) * uy - (c.y - ay) * ux > 0     # cross product: the building is right of a -> b
    nx_, ny_, offset = (uy, -ux, street.right_m) if right else (-uy, ux, street.left_m)
    d = offset - FACE_INSET_M
    return ax + ux * along + nx_ * d, ay + uy * along + ny_ * d


# ---- the buildings ---------------------------------------------------------------------------------

def _build(placed: list[tuple[Polygon, RawBuilding]], streets: list[_Street]) -> list[Building]:
    """Numbered from the south row by row, west to east (centroids rounded to 0.1 m), so ids do not depend on the
    order the data came in."""
    tree = STRtree([s.face for s in streets])
    widest = max(s.half_width_m for s in streets)
    placed = sorted(placed, key=lambda pr: (round(pr[0].centroid.y, 1), round(pr[0].centroid.x, 1), pr[1].source_id or ""))
    out = []
    for i, (poly, rb) in enumerate(placed, start=1):
        street = facing_street(poly, streets, tree, widest)
        outline = [(float(x), float(y)) for x, y in poly.exterior.coords[:-1]]
        height, source = height_and_source(rb, poly)
        out.append(Building.of_outline(id=f"bld-{i:04d}", outline=outline, height=height, street=street.key,
                                       front=front_on(street, poly), kind=kind_of(rb.kind, rb.name), name=rb.name,
                                       height_source=source, roof_shape=rb.roof_shape, roof_colour=rb.roof_color,
                                       facade_colour=rb.facade_color))
    return out


def fit_stats(raw: list[RawBuilding], graph: nx.MultiDiGraph, window: Outline) -> dict[str, int]:
    """How many outlines each step kept, cut or dropped, for the build record and the tests."""
    streets = street_segments(graph)
    corridors = corridor_pieces(graph, streets)
    area = Polygon(window)
    combined = combine_sources(raw)
    inside = [(p, rb) for p, rb in combined if area.covers(p.centroid)]
    cut = dropped = 0
    for poly, _ in inside:
        rest = cut_corridors(poly, corridors)
        if rest is None:
            dropped += 1
        elif not math.isclose(rest.area, poly.area, rel_tol=1e-9):
            cut += 1
    return {"raw": len(raw), "combined": len(combined), "inside": len(inside), "cut": cut, "dropped": dropped,
            "kept": len(inside) - dropped}
