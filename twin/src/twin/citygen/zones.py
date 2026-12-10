"""Zones of a generated city: a grid of square cells over the detail window (docs/data-dictionary.md section 6).

    grid(window, graph, cell_m=250.0) -> (ZoneArea, ...)

A zone holds its streets and buildings alike; every sensor and actuator in it is filed under its id
(city/zoning.PolygonZoning). Cells are clipped to the window, and a cell the window cuts down to a sliver
joins its largest neighbour, so no zone is too small to mean anything. Ids name the cell's place in the grid,
`zone-r00-c00` being the south-west one, so they stay the same however the city's data changes.
"""
from __future__ import annotations

import math

import networkx as nx
import shapely
from shapely.geometry import Point, Polygon, box

from twin.citygen.types import Outline
from twin.world.spec import ZoneArea

SLIVER_SHARE = 0.15        # a cell clipped to less than this share of a full cell joins a neighbour
SHARED_SIDE_M = 1.0        # zones touching along more than this are adjacent (not at a corner point)
EXIT_REACH_M = 25.0        # a street node this close to the window's border is where a road leaves the map


def grid(window: Outline, graph: nx.MultiDiGraph, cell_m: float = 250.0) -> tuple[ZoneArea, ...]:
    """The zones of the window: cells of `cell_m`, clipped, slivers merged; sorted by id."""
    area = Polygon(window)
    cells = merge_slivers(clipped_cells(area, cell_m), cell_m * cell_m)
    ids = sorted(cells)
    adjacent = adjacency(cells)
    exits = exit_zones(cells, area, graph)
    return tuple(ZoneArea(id=z, name=zone_name(z), outline=_outline(cells[z]), exit=z in exits,
                          adjacent=tuple(adjacent[z])) for z in ids)


def zone_id(row: int, col: int) -> str:
    return f"zone-r{row:02d}-c{col:02d}"


def zone_name(zone: str) -> str:
    """`zone-r01-c02` -> `grid C2`: a map grid reference, columns lettered from the west, rows numbered from the south."""
    row, col = int(zone[6:8]), int(zone[10:12])
    letters = ""
    n = col + 1
    while n:
        n, r = divmod(n - 1, 26)
        letters = chr(ord("A") + r) + letters
    return f"grid {letters}{row + 1}"


def clipped_cells(area: Polygon, cell_m: float) -> dict[str, Polygon]:
    """Every grid cell over the window's bounding box, clipped to the window. A cell the window splits in pieces
    keeps its largest; the others are returned under their own keys (`<id>/<n>`) to be merged as slivers."""
    x0, y0, x1, y1 = area.bounds
    rows, cols = max(1, math.ceil((y1 - y0) / cell_m - 1e-9)), max(1, math.ceil((x1 - x0) / cell_m - 1e-9))
    out: dict[str, Polygon] = {}
    for r in range(rows):
        for c in range(cols):
            cell = box(x0 + c * cell_m, y0 + r * cell_m, x0 + (c + 1) * cell_m, y0 + (r + 1) * cell_m)
            parts = _polygons(cell.intersection(area))
            for k, part in enumerate(sorted(parts, key=lambda p: (-p.area, p.centroid.x, p.centroid.y))):
                out[zone_id(r, c) if k == 0 else f"{zone_id(r, c)}/{k}"] = part
    return out


def _polygons(geom) -> list[Polygon]:
    if geom.is_empty:
        return []
    if isinstance(geom, Polygon):
        return [geom] if geom.area > 0 else []
    return [p for g in geom.geoms for p in _polygons(g)]


def _shared(a: Polygon, b: Polygon) -> float:
    """Length of boundary two zones share."""
    return a.boundary.intersection(b.boundary).length


def merge_slivers(cells: dict[str, Polygon], full_m2: float) -> dict[str, Polygon]:
    """Slivers (pieces split off a cell, and cells under SLIVER_SHARE of a full one) join the largest neighbour they
    share a side with, smallest sliver first. Size is a cell's own clipped area, not what it has taken in, and a
    neighbour that is a sliver itself is a host only when there is no other: so a thin strip along the window's
    edge joins the full cells it lines, instead of snowballing into whichever one took the first piece. Of equal
    neighbours, the one sharing the longest side wins. A sliver with no neighbour is kept if it is a cell of its
    own, and dropped if it is a split-off piece (PolygonZoning files a point outside every zone under the nearest)."""
    cells = dict(cells)
    own = {k: p.area for k, p in cells.items()}
    slivers = {k for k in cells if "/" in k or own[k] < SLIVER_SHARE * full_m2}
    for key in sorted(slivers, key=lambda k: (own[k], k)):
        piece = cells[key]
        neighbours = {k: _shared(piece, cells[k]) for k in cells if k != key}
        neighbours = {k: v for k, v in neighbours.items() if v > SHARED_SIDE_M}
        if not neighbours:
            if "/" in key:
                del cells[key]
            continue
        pool = [k for k in neighbours if k not in slivers] or list(neighbours)
        host = max(pool, key=lambda k: (round(own[k], 3), round(neighbours[k], 3), k))
        merged = _polygons(shapely.union_all([cells[host], piece]))
        cells[host] = max(merged, key=lambda p: p.area)
        del cells[key]
    return {k: Polygon(p.exterior) for k, p in cells.items()}


def adjacency(cells: dict[str, Polygon]) -> dict[str, list[str]]:
    """Zone id -> the zones sharing more than SHARED_SIDE_M of boundary with it, sorted; symmetric by construction."""
    ids = sorted(cells)
    out: dict[str, list[str]] = {z: [] for z in ids}
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if cells[a].distance(cells[b]) == 0.0 and _shared(cells[a], cells[b]) > SHARED_SIDE_M:
                out[a].append(b)
                out[b].append(a)
    return out


def exit_zones(cells: dict[str, Polygon], area: Polygon, graph: nx.MultiDiGraph) -> set[str]:
    """The zones with a street node within EXIT_REACH_M of the window's border: a road leaves the map there. A node
    just outside the window counts for the zone nearest it."""
    ids = sorted(cells)
    border = area.exterior
    out = set()
    for _, d in graph.nodes(data=True):
        p = Point(d["x"], d["y"])
        if border.distance(p) > EXIT_REACH_M:
            continue
        inside = [z for z in ids if cells[z].covers(p)]
        out.add(inside[0] if inside else min(ids, key=lambda z: (cells[z].distance(p), z)))
    return out


def _outline(poly: Polygon) -> tuple[tuple[float, float], ...]:
    """Corners without the closing point and without the collinear points a merge leaves on a straight side."""
    clean = poly.simplify(0.01, preserve_topology=True)
    return tuple((round(x, 3), round(y, 3)) for x, y in clean.exterior.coords[:-1])
