"""Fits a real street network (OSMnx, local metres) into a street graph the Twin engine can drive and walk on.

The engine draws every edge as the straight line between its two nodes, routes cars by node lists (so two
edges between the same nodes cannot be told apart), puts a crosswalk on every arm of every junction of three
or more streets, and stops cars just before the far crosswalk of each edge. A raw OSM graph breaks all of
that: curved streets, junctions split into clusters of nodes a few metres apart, dual carriageways, streets
too short for their crosswalks. `fit` repairs it in steps, each a small pure function:

    topology    merge junction clusters (OSMnx consolidate_intersections), keep the strongly connected
                streets of the window and the outside streets that keep them connected, drop dead ends
    streets     one record per street: two-way pairs joined, OSM tags read into lanes, speed, class
    splitting   curved streets cut into straight pieces at their bends
    profile     lane, parking and sidewalk widths per street, shrunk to fit between the buildings
    lengths     streets too short for the engine (crosswalks, stop line, one waiting car) are removed by
                straightening a bend or merging their two junctions, measured with the engine's own geometry
    graph       nodes renumbered 1..N, edges with every attribute the engine reads

`fit_with_report` also says what it changed; `fit` returns only the graph and its signalised nodes.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field, replace

import networkx as nx
import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as ShapelyPoint

from twin.citygen.types import Outline, Point, RawStreets
from twin.engine.idm import IDMParams
from twin.engine.parking import ELIGIBLE_HIGHWAY
from twin.engine.road_network import (
    DEFAULT_LANES_FALLBACK,
    DEFAULT_SPEED_FALLBACK,
    HWY_LANES_FALLBACK,
    HWY_SPEED_FALLBACK,
)
from twin.engine.street_profile import CROSSWALK_WIDTH_M, STOP_LINE_GAP_M, right_sidewalk_offset
from twin.engine.walk_network import MAX_CORNER_DIST_M, _arms, _line_intersection

# ---- parameters -----------------------------------------------------------------------------------

MERGE_RADIUS_M = 5.0          # consolidate_intersections buffer radius: nodes up to 10 m apart become one junction
DUAL_GAP_M = 30.0             # opposite one-way streets between the same two nodes this close are one two-way street
SIMPLIFY_TOLERANCE_M = 2.0    # a straight piece strays at most this far from the real curve
MIN_PIECE_M = 15.0            # pieces of a curve shorter than this are joined (a bend every few metres slows cars)
MAX_MERGE_M = 30.0            # a too-short street is shrunk to a point only up to this long (its nodes move <= 15 m)
MAX_FIT_ROUNDS = 25           # length repair rounds; each removes every independent short street at once
MAX_LANES_PER_DIRECTION: int | None = None   # cap on lanes each way; None keeps what OSM says
SIGNAL_SNAP_M = 30.0          # a mapped signal that is not on a junction moves to the nearest junction this close
_CAR = IDMParams()
ROOM_AT_JUNCTION_M = STOP_LINE_GAP_M + _CAR.s0 + _CAR.length   # one car waiting between two crosswalks
MIN_SIDEWALK_GAP_M = 1.0      # a street between two bends keeps at least this much straight sidewalk

LANE_FLOOR_M = 2.75           # narrowest lane when the buildings are close
SIDEWALK_FLOOR_M = 1.5        # narrowest sidewalk the engine's pedestrians fit on (bodies 0.6 m, margin 0.1 m)
PARKING_LANE_M = 2.0          # a parallel parking lane, where parking is plausible
PARKING_TAGGED_M = 2.25       # ... where OSM says there is one
PARKING_ANGLED_M = 2.5        # ... angled or perpendicular in OSM: the engine parks parallel, give it the widest
FIT_SLACK_M = 0.25            # a building line this much past the measured free width still counts as fitting

RAY_REACH_M = 40.0            # how far beside a street to look for buildings
RAY_STEP_M = 3.0              # one look sideways every this many metres along the street
RAY_END_SHARE = 0.15          # skip this share of the street at both ends: there the rays look down the cross street
FREE_PERCENTILE = 30          # free width of a side: this percentile of the ray hits (robust to one protruding porch)
OPEN_SIDE_SHARE = 0.7         # a side where this share of rays hits nothing is open (a square, a park)
MIN_HIT_M = 1.0               # hits closer than this are arcades or bridges over the street, not a building line

LANE_WIDTH_BY_CLASS = {
    "motorway": 3.5, "trunk": 3.5, "primary": 3.5, "secondary": 3.25, "tertiary": 3.25,
    "unclassified": 3.0, "residential": 3.0, "living_street": 3.0, "service": 3.0,
}
SIDEWALK_BY_CLASS = {
    "motorway": 1.5, "trunk": 2.5, "primary": 3.0, "secondary": 3.0, "tertiary": 2.5,
    "unclassified": 2.0, "residential": 2.0, "living_street": 1.5, "service": 1.5,
}
CLASS_RANK = ["motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
              "living_street", "service"]
DEFAULT_LANE_WIDTH_M = 3.0
DEFAULT_SIDEWALK_M = 2.0

PARKING_YES = {"lane", "street_side", "on_kerb", "half_on_kerb", "shoulder", "yes", "parallel", "marked", "on_street",
               "painted_area_only", "inline"}
PARKING_ANGLED = {"diagonal", "perpendicular"}
PARKING_NO = {"no", "no_parking", "no_stopping", "separate", "fire_lane", "none"}
SIDEWALK_NONE = {"no", "none"}


# ---- data -----------------------------------------------------------------------------------------

@dataclass
class Junction:
    x: float
    y: float
    osm_ids: frozenset[int] = frozenset()
    signal: bool = False


@dataclass(frozen=True)
class Profile:
    """The cross-section of one street, the same for both of its directions (engine/street_profile.py)."""
    lane_width_m: float
    parking_lane_m: float
    sidewalk_m: float


@dataclass(frozen=True)
class Street:
    """A street from node a to node b. Two-way: lanes_ab and lanes_ba lanes; one-way a -> b: lanes_ba is 0."""
    a: int
    b: int
    coords: tuple[Point, ...]     # from a to b, both ends included
    lanes_ab: int
    lanes_ba: int
    highway: str
    speed_kph: float
    name: str = ""
    osm_ways: tuple[int, ...] = ()
    tags: tuple[tuple[str, str], ...] = ()   # the OSM tags the profile reads (width, parking, sidewalk)
    profile: Profile | None = None

    @property
    def two_way(self) -> bool:
        return self.lanes_ba > 0

    @property
    def length(self) -> float:
        return LineString(self.coords).length

    def tag(self, key: str) -> str | None:
        return dict(self.tags).get(key)


@dataclass
class Net:
    """Junctions and streets while they are being fitted; node ids are free-form until the graph is built."""
    nodes: dict[int, Junction]
    streets: list[Street]

    def next_id(self) -> int:
        return max(self.nodes, default=0) + 1

    def xy(self, n: int) -> Point:
        j = self.nodes[n]
        return j.x, j.y

    def neighbours(self) -> dict[int, set[int]]:
        out: dict[int, set[int]] = defaultdict(set)
        for s in self.streets:
            out[s.a].add(s.b)
            out[s.b].add(s.a)
        return out


@dataclass
class FitReport:
    raw_nodes: int = 0
    consolidated_nodes: int = 0
    core_nodes: int = 0
    connector_nodes: int = 0           # outside the window, kept so the window's streets stay connected
    dead_ends_dropped: int = 0
    dual_carriageways_joined: int = 0
    bends_added: int = 0
    duplicates_dropped: int = 0
    bends_straightened: int = 0
    junctions_merged: int = 0
    rounds: int = 0
    too_short_left: list[tuple[int, int, float, float]] = field(default_factory=list)  # a, b, length, needed
    streets: int = 0
    measured_streets: int = 0          # streets with a building on at least one side
    profile_shrunk: int = 0
    profile_not_fitting: int = 0       # even the narrowest cross-section is wider than the gap between buildings
    signals_mapped: int = 0
    signals_dropped: int = 0


# ---- entry points ---------------------------------------------------------------------------------

def fit(raw: RawStreets, window: Outline, buildings: list[Outline] | None = None) -> tuple[nx.MultiDiGraph, frozenset[int]]:
    """The engine graph for `raw` (see the module docstring) and its signalised node ids."""
    graph, signals, _ = fit_with_report(raw, window, buildings)
    return graph, signals


def fit_with_report(
    raw: RawStreets, window: Outline, buildings: list[Outline] | None = None, keep_dead_ends: bool = False,
) -> tuple[nx.MultiDiGraph, frozenset[int], FitReport]:
    report = FitReport(raw_nodes=raw.graph.number_of_nodes())
    core = core_graph(raw, window, report, keep_dead_ends)
    net = streets_from_graph(core)
    net, report.dual_carriageways_joined = join_dual_carriageways(net)
    net, report.bends_added = split_curves(net)
    net, report.duplicates_dropped = dedupe(net)
    walls = BuildingIndex.of(buildings or [])
    net = repair_lengths(net, walls, report)
    if not keep_dead_ends:
        net, dropped = prune(net)
        report.dead_ends_dropped += dropped
    graph, signals = to_engine_graph(net, raw.graph.graph.get("crs"), report)
    report.streets = len(net.streets)
    return graph, signals, report


# ---- topology -------------------------------------------------------------------------------------

def core_graph(raw: RawStreets, window: Outline, report: FitReport, keep_dead_ends: bool = False) -> nx.MultiDiGraph:
    """Junction clusters merged, then the strongly connected streets inside the window and what connects them,
    without self-loops and (unless kept) dead ends. Nodes carry `osm_ids` and `signal`."""
    g = consolidate(raw.graph, raw.signals)
    report.consolidated_nodes = g.number_of_nodes()
    g.remove_edges_from([(u, v, k) for u, v, k in g.edges(keys=True) if u == v])
    keep, connectors = window_core(g, window)
    g = g.subgraph(keep).copy()
    report.core_nodes, report.connector_nodes = len(keep), connectors
    if not keep_dead_ends:
        g, report.dead_ends_dropped = drop_dead_ends(g)
    return g


def consolidate(graph: nx.MultiDiGraph, signals: set[int]) -> nx.MultiDiGraph:
    """OSMnx consolidate_intersections (topological, dead ends kept: dropping them is decided later), with
    each merged node's OSM ids and whether any of them carried a signal."""
    import osmnx as ox  # noqa: PLC0415 (the `city` group: only the city builder needs it)

    g = ox.simplification.consolidate_intersections(
        graph, tolerance=MERGE_RADIUS_M, rebuild_graph=True, dead_ends=True, reconnect_edges=True)
    g = nx.relabel_nodes(g, {n: int(n) for n in g})   # its cluster ids are numpy integers on the edges
    for _, d in g.nodes(data=True):
        original = d.get("osmid_original")
        ids = original if isinstance(original, list) else [original]
        d["osm_ids"] = frozenset(int(i) for i in ids if i is not None)
        d["signal"] = bool(d["osm_ids"] & signals)
    return g


def window_core(g: nx.MultiDiGraph, window: Outline) -> tuple[set[int], int]:
    """The largest strongly connected set of the window's nodes, plus every node inside that reaches it and is
    reached from it through the margin, with the margin nodes on those ways (returned as a count)."""
    poly = Polygon(window).buffer(1.0)
    inside = {n for n, d in g.nodes(data=True) if poly.contains(ShapelyPoint(d["x"], d["y"]))}
    if not inside:
        return set(), 0
    whole = max(nx.strongly_connected_components(g), key=lambda c: (len(c & inside), len(c)))
    inner = g.subgraph(inside & whole)
    if not inner.number_of_nodes():
        return set(), 0
    main = max(nx.strongly_connected_components(inner), key=len)
    keep = set(main)
    sub = g.subgraph(whole)
    _, out_paths = nx.multi_source_dijkstra(sub, main, weight="length")
    _, back_paths = nx.multi_source_dijkstra(sub.reverse(copy=False), main, weight="length")
    for n in sorted((inside & whole) - main):
        if n in out_paths and n in back_paths:
            keep.update(out_paths[n])
            keep.update(back_paths[n])
    return keep, len(keep - inside)


def drop_dead_ends(g: nx.MultiDiGraph) -> tuple[nx.MultiDiGraph, int]:
    """Removes streets that end without a junction, repeatedly. A car routed into one would have to turn round
    in its lane, which the engine's cars cannot (routing.py keeps a U-turn only where it is the only way)."""
    g = g.copy()
    dropped = 0
    while True:
        ends = [n for n in g.nodes if len((set(g.successors(n)) | set(g.predecessors(n))) - {n}) <= 1]
        if not ends:
            return g, dropped
        g.remove_nodes_from(ends)
        dropped += len(ends)


# ---- streets from OSM edges -----------------------------------------------------------------------

def first(value):
    """OSM tags are sometimes a list (several ways merged into one edge)."""
    if isinstance(value, (list, tuple)):
        return value[0] if value else None
    return value


def base_class(highway: str) -> str:
    return highway[:-5] if highway.endswith("_link") else highway


def parse_lanes(value) -> int | None:
    """Total lanes from an OSM `lanes` tag ("2", "2;3", ["2", "3"]): the first whole number, None if none."""
    for v in value if isinstance(value, (list, tuple)) else [value]:
        if v is None:
            continue
        m = re.match(r"\s*(\d+)", str(v))
        if m and int(m.group(1)) >= 1:
            return int(m.group(1))
    return None


def lanes_per_direction(total: int | None, oneway: bool, highway: str) -> int:
    """The engine's rule (road_network._add_lane_counts): a two-way street's tag counts both directions."""
    if total is None:
        total = HWY_LANES_FALLBACK.get(base_class(highway), DEFAULT_LANES_FALLBACK)
    lanes = total if oneway else max(1, total // 2)
    return lanes if MAX_LANES_PER_DIRECTION is None else min(lanes, MAX_LANES_PER_DIRECTION)


_ZONE_SPEEDS = {"urban": 50.0, "rural": 80.0, "living_street": 20.0, "walk": 7.0, "motorway": 110.0, "trunk": 90.0}


def parse_speed_kph(value) -> float | None:
    """OSM maxspeed: "50", "30 mph", "FR:urban", "DE:zone30", "walk"; the lowest of several. None if unreadable."""
    speeds = []
    for v in value if isinstance(value, (list, tuple)) else [value]:
        if v is None:
            continue
        s = str(v).strip().lower()
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(mph|km/h|kmh|kph)?", s)
        if m:
            speeds.append(float(m.group(1)) * (1.609344 if m.group(2) == "mph" else 1.0))
            continue
        m = re.search(r"zone:?(\d+)", s)
        if m:
            speeds.append(float(m.group(1)))
            continue
        zone = s.split(":")[-1]
        if zone in _ZONE_SPEEDS:
            speeds.append(_ZONE_SPEEDS[zone])
    speeds = [sp for sp in speeds if sp > 0]
    return min(speeds) if speeds else None


def speed_kph(maxspeed, highway: str) -> float:
    parsed = parse_speed_kph(maxspeed)
    return parsed if parsed is not None else float(HWY_SPEED_FALLBACK.get(base_class(highway), DEFAULT_SPEED_FALLBACK))


_PROFILE_TAGS = ("width", "parking:both", "parking:left", "parking:right", "parking:lane:both", "parking:lane:left",
                 "parking:lane:right", "sidewalk", "sidewalk:both", "sidewalk:left", "sidewalk:right")


def _osm_ids(value) -> tuple[int, ...]:
    values = value if isinstance(value, (list, tuple)) else [value]
    return tuple(sorted({int(v) for v in values if v is not None}))


def streets_from_graph(g: nx.MultiDiGraph) -> Net:
    """One Street per physical street: an OSM two-way street is two directed edges with the same ways and length."""
    nodes = {n: Junction(d["x"], d["y"], d.get("osm_ids", frozenset()), d.get("signal", False))
             for n, d in g.nodes(data=True)}
    pending: dict[tuple, list[tuple[int, int, dict]]] = defaultdict(list)
    streets = []
    for u, v, k in sorted(g.edges(keys=True)):
        d = g.edges[u, v, k]
        if d.get("oneway") in (True, "True", "yes"):
            streets.append(_street(nodes, u, v, d, two_way=False))
            continue
        key = (min(u, v), max(u, v), _osm_ids(d.get("osmid")), round(float(d.get("length", 0.0)), 1))
        pending[key].append((u, v, d))
    for key in sorted(pending):
        group = pending[key]
        while group:
            u, v, d = group.pop(0)
            partner = next((i for i, (pu, pv, _) in enumerate(group) if (pu, pv) == (v, u)), None)
            if partner is not None:
                group.pop(partner)
            streets.append(_street(nodes, u, v, d, two_way=True))
    return Net(nodes, streets)


def _street(nodes: dict[int, Junction], u: int, v: int, d: dict, two_way: bool) -> Street:
    highway = str(first(d.get("highway")) or "unclassified")
    geom = d.get("geometry")
    coords = list(geom.coords) if geom is not None else []
    coords = [(nodes[u].x, nodes[u].y)] + [tuple(c[:2]) for c in coords[1:-1]] + [(nodes[v].x, nodes[v].y)]
    lanes = lanes_per_direction(parse_lanes(d.get("lanes")), not two_way, highway)
    tags = tuple((t, str(first(d[t]))) for t in _PROFILE_TAGS if d.get(t) is not None and first(d[t]) is not None)
    return Street(
        a=u, b=v, coords=tuple(_dedupe_points(coords)), lanes_ab=lanes, lanes_ba=lanes if two_way else 0,
        highway=highway, speed_kph=speed_kph(d.get("maxspeed"), highway), name=str(first(d.get("name")) or ""),
        osm_ways=_osm_ids(d.get("osmid")), tags=tags)


def _dedupe_points(coords: list[Point]) -> list[Point]:
    out = [coords[0]]
    for c in coords[1:]:
        if math.hypot(c[0] - out[-1][0], c[1] - out[-1][1]) > 1e-6:
            out.append(c)
    if len(out) == 1:
        out.append(coords[-1])
    return out


def _rank(highway: str) -> int:
    cls = base_class(highway)
    return CLASS_RANK.index(cls) if cls in CLASS_RANK else len(CLASS_RANK)


def _reversed(s: Street) -> Street:
    """A two-way street seen from its other end."""
    return replace(s, a=s.b, b=s.a, coords=tuple(reversed(s.coords)), lanes_ab=s.lanes_ba, lanes_ba=s.lanes_ab)


def _two_way_of(ab: Street, ba: Street, coords: tuple[Point, ...]) -> Street:
    """One two-way street from the one-way a -> b and the one-way b -> a: each keeps its lanes."""
    major = ab if (_rank(ab.highway), -ab.lanes_ab) <= (_rank(ba.highway), -ba.lanes_ab) else ba
    return Street(a=ab.a, b=ab.b, coords=coords, lanes_ab=ab.lanes_ab, lanes_ba=ba.lanes_ab, highway=major.highway,
                  speed_kph=max(ab.speed_kph, ba.speed_kph), name=major.name,
                  osm_ways=tuple(sorted(set(ab.osm_ways) | set(ba.osm_ways))), tags=major.tags)


def _mean_line(p: tuple[Point, ...], q: tuple[Point, ...], samples: int = 24) -> tuple[Point, ...]:
    """The line halfway between two lines that run the same way (a divided road's centreline)."""
    lp, lq = LineString(p), LineString(q)
    pts = []
    for i in range(samples + 1):
        f = i / samples
        a, b = lp.interpolate(f, normalized=True), lq.interpolate(f, normalized=True)
        pts.append(((a.x + b.x) / 2, (a.y + b.y) / 2))
    pts[0], pts[-1] = p[0], p[-1]
    return tuple(pts)


def join_dual_carriageways(net: Net) -> tuple[Net, int]:
    """Opposite one-way streets between the same two junctions that run side by side (a divided road whose
    junctions were merged) become one two-way street along the line between them: drawn apart, both would be
    centred on their own lines with sidewalks in the median."""
    by_pair: dict[frozenset, list[int]] = defaultdict(list)
    for i, s in enumerate(net.streets):
        if not s.two_way:
            by_pair[frozenset((s.a, s.b))].append(i)
    used, joined, out = set(), 0, []
    for pair in sorted(by_pair, key=sorted):
        idx = by_pair[pair]
        for i in idx:
            if i in used:
                continue
            s = net.streets[i]
            for j in idx:
                t = net.streets[j]
                if j in used or j == i or t.a != s.b:
                    continue
                back = tuple(reversed(t.coords))
                if LineString(s.coords).hausdorff_distance(LineString(back)) <= DUAL_GAP_M:
                    out.append(_two_way_of(s, t, _mean_line(s.coords, back)))
                    used.update((i, j))
                    joined += 1
                    break
    out.extend(s for i, s in enumerate(net.streets) if i not in used)
    return Net(dict(net.nodes), out), joined


# ---- straight pieces ------------------------------------------------------------------------------

def bend_points(coords: tuple[Point, ...], tolerance: float = SIMPLIFY_TOLERANCE_M,
                min_piece: float = MIN_PIECE_M) -> list[Point]:
    """The corners of a polyline to keep as nodes: Douglas-Peucker within `tolerance`, then the corner nearest
    a straight line is dropped while any piece is shorter than `min_piece`. Ends included."""
    pts = list(LineString(coords).simplify(tolerance, preserve_topology=False).coords)
    while len(pts) > 2:
        pieces = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        shortest = min(range(len(pieces)), key=lambda i: pieces[i])
        if pieces[shortest] >= min_piece:
            break
        candidates = [i for i in (shortest, shortest + 1) if 0 < i < len(pts) - 1]
        drop = min(candidates, key=lambda i: _deviation(pts[i - 1], pts[i], pts[i + 1]))
        del pts[drop]
    return pts


def _deviation(a: Point, p: Point, b: Point) -> float:
    """Distance of p from the line a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    if n < 1e-9:
        return math.dist(a, p)
    return abs(dx * (p[1] - a[1]) - dy * (p[0] - a[0])) / n


def split_curves(net: Net) -> tuple[Net, int]:
    """Every curved street becomes straight pieces between new bend nodes; both directions share the nodes."""
    nodes = dict(net.nodes)
    next_id = net.next_id()
    out, added = [], 0
    for s in net.streets:
        pts = bend_points(s.coords)
        ids = [s.a]
        for p in pts[1:-1]:
            nodes[next_id] = Junction(p[0], p[1])
            ids.append(next_id)
            next_id += 1
            added += 1
        ids.append(s.b)
        for a, b in zip(ids, ids[1:]):
            out.append(replace(s, a=a, b=b, coords=((nodes[a].x, nodes[a].y), (nodes[b].x, nodes[b].y))))
    return Net(nodes, out), added


def dedupe(net: Net) -> tuple[Net, int]:
    """At most one street per pair of nodes (the engine reads only the first edge between two nodes), and no
    loops: a two-way street wins over one-ways, the major class over the minor; two opposite one-ways become
    one two-way street."""
    by_pair: dict[frozenset, list[Street]] = defaultdict(list)
    for s in net.streets:
        if s.a != s.b:
            by_pair[frozenset((s.a, s.b))].append(s)
    out, dropped = [], len(net.streets) - sum(len(v) for v in by_pair.values())
    for pair in sorted(by_pair, key=sorted):
        group = by_pair[pair]
        if len(group) == 1:
            out.append(group[0])
            continue
        best = sorted(group, key=lambda s: (not s.two_way, _rank(s.highway), -(s.lanes_ab + s.lanes_ba)))
        keep = best[0]
        if not keep.two_way:
            back = next((s for s in best if s.a == keep.b), None)
            if back is not None:
                keep = _two_way_of(keep, back, keep.coords)
        out.append(keep)
        dropped += len(group) - 1
    return Net(dict(net.nodes), out), dropped


# ---- the cross-section ----------------------------------------------------------------------------

def _tag_values(street: Street, keys: tuple[str, ...]) -> list[str]:
    return [v.lower() for k in keys if (v := street.tag(k)) is not None]


def parking_width(street: Street) -> float:
    """Parking lane width from OSM parking tags, else a parallel lane on the streets the engine parks on."""
    values = _tag_values(street, ("parking:both", "parking:lane:both", "parking:left", "parking:right",
                                  "parking:lane:left", "parking:lane:right"))
    if any(v in PARKING_ANGLED for v in values):
        return PARKING_ANGLED_M
    if any(v in PARKING_YES for v in values):
        return PARKING_TAGGED_M
    if values and all(v in PARKING_NO for v in values):
        return 0.0
    return PARKING_LANE_M if street.highway in ELIGIBLE_HIGHWAY else 0.0


def sidewalk_width_of(street: Street) -> float:
    """Sidewalk width by class; the narrowest the engine walks on where OSM says there is none (pedestrians
    still need a walkway beside every street)."""
    values = _tag_values(street, ("sidewalk", "sidewalk:both"))
    if values and all(v in SIDEWALK_NONE for v in values):
        return SIDEWALK_FLOOR_M
    return SIDEWALK_BY_CLASS.get(base_class(street.highway), DEFAULT_SIDEWALK_M)


def lane_width_of(street: Street) -> float:
    """Lane width by class, or from the OSM carriageway `width` when it gives a plausible lane."""
    default = LANE_WIDTH_BY_CLASS.get(base_class(street.highway), DEFAULT_LANE_WIDTH_M)
    raw = street.tag("width")
    m = re.match(r"\s*(\d+(?:\.\d+)?)", raw or "")
    if m:
        per_lane = float(m.group(1)) / (street.lanes_ab + street.lanes_ba)
        if LANE_FLOOR_M <= per_lane <= 4.0:
            return min(per_lane, 3.75)
    return default


def base_profile(street: Street) -> Profile:
    return Profile(lane_width_of(street), parking_width(street), sidewalk_width_of(street))


def lanes_out(street: Street) -> float:
    """Lanes between the centreline and one kerb: a direction's lanes on a two-way street, half of them on a
    one-way street (its lanes are centred on the centreline, street_profile.driving_outer_offset)."""
    return float(max(street.lanes_ab, street.lanes_ba)) if street.two_way else street.lanes_ab / 2.0


def building_line(profile: Profile, lanes: float) -> float:
    return lanes * profile.lane_width_m + profile.parking_lane_m + profile.sidewalk_m


def fit_profile(base: Profile, lanes: float, free: float | None) -> tuple[Profile, bool]:
    """Shrinks the cross-section until its building line fits within `free` metres of the centreline: the
    sidewalk first (down to SIDEWALK_FLOOR_M), then the parking lane (all or nothing), then the lanes (down to
    LANE_FLOOR_M). Returns the profile and whether it fits."""
    if free is None:
        return base, True
    limit = free + FIT_SLACK_M
    p = base
    if building_line(p, lanes) > limit:
        over = building_line(p, lanes) - limit
        p = replace(p, sidewalk_m=max(SIDEWALK_FLOOR_M, p.sidewalk_m - over))
    if building_line(p, lanes) > limit and p.parking_lane_m > 0:
        p = replace(p, parking_lane_m=0.0)
    if building_line(p, lanes) > limit:
        over = building_line(p, lanes) - limit
        p = replace(p, lane_width_m=max(LANE_FLOOR_M, p.lane_width_m - over / lanes))
    return p, building_line(p, lanes) <= limit + 1e-9


@dataclass
class BuildingIndex:
    """Building outlines with a spatial index, to measure how far beside a street the first wall stands."""
    polygons: list
    tree: shapely.STRtree | None
    _measured: dict = field(default_factory=dict, repr=False)   # the repair rounds ask about the same streets again

    @classmethod
    def of(cls, outlines: list[Outline]) -> "BuildingIndex":
        polys = [p for o in outlines if len(o) >= 3 and (p := Polygon(o).buffer(0)).area > 0]
        return cls(polys, shapely.STRtree(polys) if polys else None)

    def free_half_width(self, a: Point, b: Point) -> float | None:
        """Metres from the centreline a-b to the buildings, the mean of both sides (the drawn street is
        symmetric; OSM centrelines are often off-centre); one side's if the other is open; None if both are."""
        key = (a, b) if a <= b else (b, a)
        if key not in self._measured:
            sides = [self.side_distance(key[0], key[1], side) for side in (1.0, -1.0)]
            known = [d for d in sides if d is not None]
            self._measured[key] = sum(known) / len(known) if known else None
        return self._measured[key]

    def side_distance(self, a: Point, b: Point, side: float) -> float | None:
        """Distance to the first wall on one side (+1 right of a -> b, -1 left), as a low percentile of rays cast
        sideways along the middle of the street; None if most rays hit nothing."""
        if self.tree is None:
            return None
        length = math.dist(a, b)
        if length < 1e-6:
            return None
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        px, py = uy * side, -ux * side
        count = max(3, int(length * (1 - 2 * RAY_END_SHARE) / RAY_STEP_M) + 1)
        fractions = np.linspace(RAY_END_SHARE, 1 - RAY_END_SHARE, count)
        ox = a[0] + ux * length * fractions
        oy = a[1] + uy * length * fractions
        rays = shapely.linestrings(np.stack([np.stack([ox, oy], 1),
                                             np.stack([ox + px * RAY_REACH_M, oy + py * RAY_REACH_M], 1)], 1))
        origins = shapely.points(ox, oy)
        ray_idx, poly_idx = self.tree.query(rays, predicate="intersects")
        hits = np.full(count, np.inf)
        if len(ray_idx):
            polys = np.asarray(self.polygons, dtype=object)
            parts = shapely.intersection(rays[ray_idx], polys[poly_idx])
            dists = shapely.distance(origins[ray_idx], parts)
            for r, d in zip(ray_idx, dists):
                if d >= MIN_HIT_M:
                    hits[r] = min(hits[r], d)
        found = hits[np.isfinite(hits)]
        if len(found) < (1 - OPEN_SIDE_SHARE) * count:
            return None
        return float(np.percentile(found, FREE_PERCENTILE))


def fit_profiles(net: Net, walls: BuildingIndex, report: FitReport | None = None) -> Net:
    """Every street's cross-section, shrunk where buildings stand closer than its default building line."""
    out = []
    shrunk = not_fitting = measured = 0
    for s in net.streets:
        base = base_profile(s)
        free = walls.free_half_width(net.xy(s.a), net.xy(s.b))
        measured += free is not None
        profile, fits = fit_profile(base, lanes_out(s), free)
        shrunk += profile != base
        not_fitting += not fits
        out.append(replace(s, profile=profile))
    if report is not None:
        report.measured_streets, report.profile_shrunk, report.profile_not_fitting = measured, shrunk, not_fitting
    return even_out_chains(Net(net.nodes, out))


def chains(net: Net) -> list[list[int]]:
    """Indexes of the streets that run on from one another through bend nodes (two streets, same kind of
    traffic), from junction to junction: the pieces of one real street."""
    by_node: dict[int, list[int]] = defaultdict(list)
    for i, s in enumerate(net.streets):
        by_node[s.a].append(i)
        by_node[s.b].append(i)
    parent = list(range(len(net.streets)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for n in sorted(by_node):
        pair = by_node[n]
        if len(pair) == 2 and net.streets[pair[0]].two_way == net.streets[pair[1]].two_way:
            parent[root(pair[0])] = root(pair[1])
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(net.streets)):
        groups[root(i)].append(i)
    return [groups[k] for k in sorted(groups)]


def even_out_chains(net: Net) -> Net:
    """One cross-section along each real street, the narrowest of its pieces: widths that jump at every bend
    look wrong, and lanes whose offset changes at a slight bend make the cars' lane lines meet far away."""
    streets = list(net.streets)
    for group in chains(net):
        profiles = [streets[i].profile for i in group]
        even = Profile(min(p.lane_width_m for p in profiles), min(p.parking_lane_m for p in profiles),
                       min(p.sidewalk_m for p in profiles))
        for i in group:
            streets[i] = replace(streets[i], profile=even)
    return Net(net.nodes, streets)


# ---- lengths the engine needs ---------------------------------------------------------------------

def arm_reach(road: nx.MultiDiGraph, n: int) -> dict[int, float]:
    """How far along each arm of node n the walk network's sidewalk ends sit, plus half a crosswalk at a
    junction of three or more streets: the same corner geometry as walk_network.build_walk_network, so the
    street left between two nodes is what the engine really has (tests check it against the crosswalks)."""
    arms = _arms(road, n)
    if not arms:
        return {}
    w_left = {m: right_sidewalk_offset(road, m, n) for m, _, _ in arms}
    w_right = {m: right_sidewalk_offset(road, n, m) for m, _, _ in arms}
    junction = len(arms) >= 3
    inner: dict[tuple[int, str], tuple[float, float]] = {}
    if len(arms) > 1:
        for i, (ma, ax, ay) in enumerate(arms):
            mb, bx, by = arms[(i + 1) % len(arms)]
            gap = (math.atan2(by, bx) - math.atan2(ay, ax)) % (2 * math.pi)
            corner = _line_intersection((-ay, ax), w_left[ma], (by, -bx), w_right[mb])
            if corner is not None and math.hypot(*corner) > MAX_CORNER_DIST_M:
                corner = None
            if gap < math.pi - 1e-3 and corner is not None:
                inner[(ma, "L")] = corner
                inner[(mb, "R")] = corner
    clearance = max(max(w_left.values()), max(w_right.values()))
    reach = {}
    for m, ux, uy in arms:
        t = clearance if junction else 0.0
        for side in ("L", "R"):
            if (m, side) in inner:
                cx, cy = inner[(m, side)]
                t = max(t, cx * ux + cy * uy)
        reach[m] = t + (CROSSWALK_WIDTH_M / 2 if junction else 0.0)
    return reach


def short_streets(net: Net, road: nx.MultiDiGraph) -> list[tuple[Street, float]]:
    """Streets shorter than the engine needs, with what they need: both ends' reach, plus room for one car
    between the crosswalk it leaves and the stop line it waits at when either end is a junction."""
    reach = {n: arm_reach(road, n) for n in road.nodes}
    arms = {n: len(r) for n, r in reach.items()}
    out = []
    for s in net.streets:
        room = ROOM_AT_JUNCTION_M if max(arms[s.a], arms[s.b]) >= 3 else MIN_SIDEWALK_GAP_M
        need = reach[s.a].get(s.b, 0.0) + reach[s.b].get(s.a, 0.0) + room
        if s.length < need - 1e-6:
            out.append((s, need))
    return sorted(out, key=lambda t: (t[0].length, t[0].a, t[0].b))


def straighten_bend(net: Net, n: int) -> Net | None:
    """Removes the two-street node n, joining its streets into one straight street, if they carry traffic the
    same way through it (both two-way, or one-way in and on). None if n is not such a node. A signal on n moves
    to the nearer neighbour within SIGNAL_SNAP_M."""
    touching = [s for s in net.streets if n in (s.a, s.b)]
    if len(touching) != 2:
        return None

    def into(s: Street) -> Street | None:
        return s if s.b == n else _reversed(s) if s.two_way else None

    def out_of(s: Street) -> Street | None:
        return s if s.a == n else _reversed(s) if s.two_way else None

    for first_, second in (touching, touching[::-1]):
        s1, s2 = into(first_), out_of(second)
        if s1 is None or s2 is None or s1.two_way != s2.two_way or s1.a == s2.b:
            continue
        longer = s1 if s1.length >= s2.length else s2
        joined = replace(longer, a=s1.a, b=s2.b, coords=(net.xy(s1.a), net.xy(s2.b)),
                         lanes_ab=min(s1.lanes_ab, s2.lanes_ab), lanes_ba=min(s1.lanes_ba, s2.lanes_ba))
        nodes = dict(net.nodes)
        gone = nodes.pop(n)
        if gone.signal:
            _move_signal(nodes, gone, (s1.a, s2.b))
        return Net(nodes, [s for s in net.streets if s not in touching] + [joined])
    return None


def _move_signal(nodes: dict[int, Junction], gone: Junction, candidates: tuple[int, ...]) -> None:
    near = min(candidates, key=lambda m: math.hypot(nodes[m].x - gone.x, nodes[m].y - gone.y))
    if math.hypot(nodes[near].x - gone.x, nodes[near].y - gone.y) <= SIGNAL_SNAP_M:
        nodes[near] = replace(nodes[near], signal=True)


def merge_nodes(net: Net, a: int, b: int) -> Net:
    """Node b merged into a, at their midpoint; streets between them vanish, the others follow their node."""
    ja, jb = net.nodes[a], net.nodes[b]
    nodes = dict(net.nodes)
    del nodes[b]
    nodes[a] = Junction((ja.x + jb.x) / 2, (ja.y + jb.y) / 2, ja.osm_ids | jb.osm_ids, ja.signal or jb.signal)
    streets = []
    for s in net.streets:
        sa, sb = (a if s.a == b else s.a), (a if s.b == b else s.b)
        if sa == sb:
            continue
        streets.append(replace(s, a=sa, b=sb, coords=((nodes[sa].x, nodes[sa].y), (nodes[sb].x, nodes[sb].y))))
    return Net(nodes, streets)


def _refresh_coords(net: Net) -> Net:
    return Net(net.nodes, [replace(s, coords=(net.xy(s.a), net.xy(s.b))) for s in net.streets])


def shorten_fix(net: Net, street: Street) -> tuple[Net, str] | None:
    """The repair for one too-short street: straighten a bend at either end (the one that moves the drawn street
    least), else merge its two nodes if it is short enough. None if neither applies."""
    bends = []
    for n in (street.a, street.b):
        fixed = straighten_bend(net, n)
        if fixed is not None:
            nb = net.neighbours()[n]
            p, q = (net.xy(m) for m in sorted(nb))
            bends.append((_deviation(p, net.xy(n), q), n, fixed))
    if bends:
        _, _, fixed = min(bends, key=lambda t: (t[0], t[1]))
        return fixed, "bend"
    if street.length <= MAX_MERGE_M:
        return merge_nodes(net, min(street.a, street.b), max(street.a, street.b)), "merge"
    return None


def repair_lengths(net: Net, walls: BuildingIndex, report: FitReport) -> Net:
    """Fits the profiles, finds the streets too short for the engine and repairs them, until none is left that
    can be repaired. Each round repairs streets that share no node, shortest first, then measures again."""
    for rnd in range(1, MAX_FIT_ROUNDS + 1):
        net = fit_profiles(net, walls, report)
        road = to_graph(net)
        short = short_streets(net, road)
        report.rounds = rnd
        touched: set[int] = set()
        changed = False
        for street, _ in short:
            if street.a in touched or street.b in touched:
                continue
            if street.a not in net.nodes or street.b not in net.nodes or street not in net.streets:
                continue
            result = shorten_fix(net, street)
            if result is None:
                continue
            region = set(net.neighbours()[street.a]) | set(net.neighbours()[street.b]) | {street.a, street.b}
            net, kind = result
            net, dropped = dedupe(_refresh_coords(net))
            report.duplicates_dropped += dropped
            if kind == "bend":
                report.bends_straightened += 1
            else:
                report.junctions_merged += 1
            touched |= region
            changed = True
        if not changed:
            report.too_short_left = [(s.a, s.b, round(s.length, 1), round(need, 1)) for s, need in short]
            return net
    net = fit_profiles(net, walls, report)
    report.too_short_left = [(s.a, s.b, round(s.length, 1), round(need, 1)) for s, need in short_streets(net, to_graph(net))]
    return net


def open_u_turn_traps(net: Net) -> tuple[Net, int]:
    """A node whose only way out is back along the two-way street it can be entered from (one-way streets
    lead in, none leads on) forces a U-turn there, which the engine's cars cannot drive. That street becomes
    one-way out of the node; the node stays reachable through the one-way streets into it, so nothing is
    cut off. Returns the net and how many streets changed."""
    changed = 0
    while True:
        g = to_graph(net)
        trap = next(((n, u) for n in sorted(g) if len(succ := set(g.successors(n))) == 1
                     and (u := next(iter(succ))) in set(g.predecessors(n)) and len(set(g.predecessors(n))) > 1), None)
        if trap is None:
            return net, changed
        n, u = trap
        streets = []
        for s in net.streets:
            if {s.a, s.b} == {n, u}:
                out = s if s.a == n else _reversed(s)
                s = replace(out, lanes_ba=0)
            streets.append(s)
        net = Net(net.nodes, streets)
        changed += 1


def prune(net: Net) -> tuple[Net, int]:
    """Merging junctions can leave a street that leads nowhere, or cut a one-way loop off: drops dead ends,
    opens U-turn traps, then keeps the largest strongly connected part. Returns the net and how many nodes
    went."""
    g, dropped = drop_dead_ends(to_graph(net))
    net = Net({n: j for n, j in net.nodes.items() if n in g}, [s for s in net.streets if s.a in g and s.b in g])
    net, _ = open_u_turn_traps(net)
    g = to_graph(net)
    if g.number_of_nodes():
        keep = max(nx.strongly_connected_components(g), key=lambda c: (len(c), -min(c)))
    else:
        keep = set()
    dropped += g.number_of_nodes() - len(keep)
    nodes = {n: j for n, j in net.nodes.items() if n in keep}
    return Net(nodes, [s for s in net.streets if s.a in keep and s.b in keep]), dropped


# ---- the engine graph -----------------------------------------------------------------------------

def _edge_attrs(s: Street, lanes: int, oneway: bool) -> dict:
    p = s.profile or base_profile(s)
    length = s.length
    return {
        "length": length,
        "lanes": lanes,
        "oneway": oneway,
        "highway": s.highway,
        "speed_kph": s.speed_kph,
        "travel_time": length / (s.speed_kph / 3.6),
        "width": lanes * p.lane_width_m,
        "lane_width_m": p.lane_width_m,
        "parking_lane_m": p.parking_lane_m,
        "sidewalk_m": p.sidewalk_m,
        "name": s.name,
        "osm_ways": s.osm_ways,
    }


def to_graph(net: Net, crs=None) -> nx.MultiDiGraph:
    """The engine's graph for the streets as they are, node ids unchanged."""
    g = nx.MultiDiGraph(crs=crs)
    for n in sorted(net.nodes):
        j = net.nodes[n]
        g.add_node(n, x=j.x, y=j.y)
    for s in net.streets:
        g.add_edge(s.a, s.b, **_edge_attrs(s, s.lanes_ab, not s.two_way))
        if s.two_way:
            g.add_edge(s.b, s.a, **_edge_attrs(s, s.lanes_ba, False))
    return g


def renumber(net: Net) -> Net:
    """Nodes 1..N in a fixed order (west to east, then south to north), whatever ids the steps gave them."""
    order = sorted(net.nodes, key=lambda n: (round(net.nodes[n].x, 3), round(net.nodes[n].y, 3), n))
    new = {old: i + 1 for i, old in enumerate(order)}
    nodes = {new[n]: net.nodes[n] for n in order}
    streets = sorted((replace(s, a=new[s.a], b=new[s.b]) for s in net.streets), key=lambda s: (s.a, s.b))
    return Net(nodes, streets)


def signalised(net: Net, report: FitReport | None = None) -> frozenset[int]:
    """Junctions (three or more streets) with a mapped signal; a signal on any other node moves to the nearest
    junction within SIGNAL_SNAP_M, or is dropped."""
    arms = {n: len(m) for n, m in net.neighbours().items()}
    junctions = [n for n in sorted(net.nodes) if arms.get(n, 0) >= 3]
    out, dropped = set(), 0
    for n in sorted(net.nodes):
        j = net.nodes[n]
        if not j.signal:
            continue
        if arms.get(n, 0) >= 3:
            out.add(n)
            continue
        near = min(junctions, key=lambda m: (math.hypot(net.nodes[m].x - j.x, net.nodes[m].y - j.y), m), default=None)
        if near is not None and math.hypot(net.nodes[near].x - j.x, net.nodes[near].y - j.y) <= SIGNAL_SNAP_M:
            out.add(near)
        else:
            dropped += 1
    if report is not None:
        report.signals_mapped, report.signals_dropped = len(out), dropped
    return frozenset(out)


def to_engine_graph(net: Net, crs, report: FitReport | None = None) -> tuple[nx.MultiDiGraph, frozenset[int]]:
    net = renumber(net)
    g = to_graph(net, crs)
    for n, j in net.nodes.items():
        g.nodes[n]["osm_ids"] = tuple(sorted(j.osm_ids))
    return g, signalised(net, report)
