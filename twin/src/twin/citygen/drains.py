"""Storm drains of a generated city: one per zone, at the low point of its longest street.

    place(graph, zones) -> (Drain, ...)

The flood model (engine/flood.py) fills a dip in a street, centred on its drain. The dip must stay clear of
the crosswalks and stop lines at both ends, or cars would queue for a light in the water and pedestrians wade
across. The two-block map's dips (world/map.py: 80 m streets, crosswalks 10 m from each junction, dips 48 m
long ending 14 m from each end) give the rule: a dip ends DIP_CLEARANCE_M beyond the stop line, which is
STOP_LINE_GAP_M before the crosswalk's far edge (walk_network.stop_setback). A street with no crosswalk at an
end (a bend, a dead end) keeps the dip clear of the corner by its building line instead.
"""
from __future__ import annotations

import math

import networkx as nx
from shapely.geometry import Point, Polygon

from twin.engine.street_profile import building_line_offset
from twin.engine.walk_network import WalkNetwork, build_walk_network
from twin.world.spec import Drain, ZoneArea

MAX_HALF_LENGTH_M = 24.0     # the two-block map's dip: 48 m of an 80 m street
MIN_HALF_LENGTH_M = 8.0      # a shorter dip holds too little water to flood a car
DIP_DEPTH_M = 0.5
DIP_CLEARANCE_M = 1.5        # from the stop line to where the dip starts: 14 m from a junction on two blocks


def place(graph: nx.MultiDiGraph, zones: tuple[ZoneArea, ...]) -> tuple[Drain, ...]:
    """A drain per zone (in the zones' order), on the longest street whose midpoint is in the zone and that has room
    for a dip of at least MIN_HALF_LENGTH_M each side clear of both ends; a zone without one gets none. A midpoint on
    the side two zones share is in the first of them, as city/zoning.PolygonZoning files points."""
    walk = build_walk_network(graph, set())   # crosswalk positions do not depend on which junctions have signals
    polygons = [Polygon(z.outline) for z in zones]
    by_zone: dict[int, list[tuple[float, tuple[int, int]]]] = {}
    for a, b in sorted({(min(u, v), max(u, v)) for u, v in graph.edges() if u != v}):
        mid = _midpoint(graph, a, b)
        home = next((i for i, p in enumerate(polygons) if p.covers(mid)), None)
        if home is not None:
            by_zone.setdefault(home, []).append((_length(graph, a, b), (a, b)))
    drains = []
    for i, zone in enumerate(zones):
        for length, (a, b) in sorted(by_zone.get(i, []), key=lambda s: (-s[0], s[1])):
            drain = drain_on(graph, walk, a, b, polygons[i].area)
            if drain is not None:
                drains.append(drain)
                break
    return tuple(drains)


def _midpoint(graph: nx.MultiDiGraph, a: int, b: int) -> Point:
    na, nb = graph.nodes[a], graph.nodes[b]
    return Point((na["x"] + nb["x"]) / 2, (na["y"] + nb["y"]) / 2)


def _length(graph: nx.MultiDiGraph, a: int, b: int) -> float:
    """The straight centreline the flood zone runs along (WorldSpec.flood_zones draws it node to node)."""
    na, nb = graph.nodes[a], graph.nodes[b]
    return math.hypot(nb["x"] - na["x"], nb["y"] - na["y"])


def end_clearance(graph: nx.MultiDiGraph, walk: WalkNetwork, node: int, other: int) -> float:
    """How far from `node`, along the street to `other`, a dip may start: past the stop line of node's crosswalk
    across this street, or past the building line of the street round the corner where there is no crosswalk."""
    setback = walk.stop_setback(other, node)
    if setback is None:
        setback = max(building_line_offset(graph, *e) for e in _edges_at(graph, node))
    return setback + DIP_CLEARANCE_M


def _edges_at(graph: nx.MultiDiGraph, node: int) -> list[tuple[int, int]]:
    return [(u, v) for u, v in graph.out_edges(node)] + [(u, v) for u, v in graph.in_edges(node)]


def drain_on(graph: nx.MultiDiGraph, walk: WalkNetwork, a: int, b: int, catchment_m2: float) -> Drain | None:
    """The drain of street a-b, its dip centred between the two clearances and as long as they allow up to
    MAX_HALF_LENGTH_M a side; None when less than MIN_HALF_LENGTH_M a side fits."""
    length = _length(graph, a, b)
    start, end = end_clearance(graph, walk, a, b), length - end_clearance(graph, walk, b, a)
    half = min(MAX_HALF_LENGTH_M, (end - start) / 2)
    if half < MIN_HALF_LENGTH_M:
        return None
    return Drain(id=f"dip-{a}-{b}", street=(a, b), centre_s=round((start + end) / 2, 2), half_length_m=round(half, 2),
                 dip_depth_m=DIP_DEPTH_M, catchment_m2=round(catchment_m2, 1), pump_id=f"pump-{a}-{b}")
