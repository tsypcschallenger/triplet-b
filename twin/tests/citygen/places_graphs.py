"""Test graphs and synthetic open data for the building, facility, zone and drain steps (network-free).

    two_blocks()     the two-block map, every width defaulted
    rotated()        the same, turned 30 degrees about the origin
    irregular()      an irregular city: an acute junction, a 25 m street, a one-way street, mixed widths
    window_of(g)     a square window round a graph's nodes
    raw_buildings(g) outlines along every street: some reaching into the corridor, some turned, some L-shaped,
                     an OSM copy of an Overture one, one standing in the street, one self-crossing
"""
from __future__ import annotations

import math
import random

import networkx as nx

from twin.citygen.types import RawBuilding
from twin.engine.street_profile import building_line_offset
from twin.world.map import build_two_blocks_graph


def two_blocks() -> nx.MultiDiGraph:
    return build_two_blocks_graph()


def rotated(degrees: float = 30.0) -> nx.MultiDiGraph:
    g = build_two_blocks_graph()
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    for _, d in g.nodes(data=True):
        d["x"], d["y"] = d["x"] * c - d["y"] * s, d["x"] * s + d["y"] * c
    return g


IRREGULAR_NODES = {1: (0.0, 0.0), 2: (130.0, 0.0), 3: (230.0, 35.0), 4: (0.0, 100.0), 5: (125.0, 105.0),
                   6: (200.0, 110.0), 7: (60.0, 190.0), 8: (60.0, 30.0), 9: (125.0, 130.0)}
ARTERIAL = {"highway": "tertiary", "lanes": 2, "lane_width_m": 3.25, "parking_lane_m": 0.0, "sidewalk_m": 3.0, "speed_kph": 50.0}
LOCAL = {"highway": "residential", "lanes": 1, "lane_width_m": 3.0, "parking_lane_m": 2.2, "sidewalk_m": 2.0, "speed_kph": 30.0}
WIDE = {"highway": "residential", "lanes": 1, "lane_width_m": 3.5, "parking_lane_m": 2.5, "sidewalk_m": 4.5, "speed_kph": 30.0}
# (a, b, profile, one-way a -> b): 2-8 meets 2-1 at 23 degrees; 5-9 is 25 m long
IRREGULAR_STREETS = [(1, 2, ARTERIAL, False), (2, 3, LOCAL, False), (1, 4, WIDE, False), (4, 5, LOCAL, False),
                     (2, 5, WIDE, False), (5, 6, LOCAL, True), (3, 6, LOCAL, False), (4, 7, LOCAL, False),
                     (2, 8, LOCAL, False), (8, 4, LOCAL, False), (5, 9, LOCAL, False), (9, 7, LOCAL, False)]


def irregular(oneway: bool = True) -> nx.MultiDiGraph:
    """`oneway=False` makes street 5-6 two-way: the engine's witness corridors (engine/witnesses.py) read both
    directions of every street, so a simulation cannot run on a one-way street yet."""
    g = nx.MultiDiGraph(crs="local-metres")
    for n, (x, y) in IRREGULAR_NODES.items():
        g.add_node(n, x=x, y=y)
    for a, b, profile, one in IRREGULAR_STREETS:
        one = one and oneway
        for u, v in ((a, b),) if one else ((a, b), (b, a)):
            (ux, uy), (vx, vy) = IRREGULAR_NODES[u], IRREGULAR_NODES[v]
            length = math.hypot(vx - ux, vy - uy)
            g.add_edge(u, v, length=length, oneway=one, travel_time=length / (profile["speed_kph"] / 3.6), **profile)
    return g


def window_of(g: nx.MultiDiGraph, margin: float = 30.0) -> tuple[tuple[float, float], ...]:
    xs = [d["x"] for _, d in g.nodes(data=True)]
    ys = [d["y"] for _, d in g.nodes(data=True)]
    x0, y0, x1, y1 = min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def _box(cx: float, cy: float, ux: float, uy: float, w: float, d: float, turn: float = 0.0):
    """A w x d box centred at (cx, cy), w along (ux, uy), turned by `turn` radians."""
    c, s = math.cos(turn), math.sin(turn)
    ax, ay = ux * c - uy * s, ux * s + uy * c
    px, py = -ay, ax
    return tuple((cx + ax * i * w / 2 + px * j * d / 2, cy + ay * i * w / 2 + py * j * d / 2)
                 for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1)))


def _ell(cx: float, cy: float, ux: float, uy: float, w: float, d: float):
    """An L: a w x d box with its back corner (half of each side) cut away."""
    px, py = -uy, ux
    pts = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.0), (0.0, 0.0), (0.0, 0.5), (-0.5, 0.5)]
    return tuple((cx + ux * i * w + px * j * d, cy + uy * i * w + py * j * d) for i, j in pts)


def _line(g: nx.MultiDiGraph, a: int, b: int) -> float:
    """Building line on the right of a -> b (a one-way street is symmetric)."""
    return building_line_offset(g, a, b) if g.has_edge(a, b) else building_line_offset(g, b, a)


def raw_buildings(g: nx.MultiDiGraph, seed: int = 1) -> list[RawBuilding]:
    """Outlines along both sides of every street, behind its building line; every fifth reaches 3 m into the
    corridor, every seventh is turned 20 degrees, every ninth is an L. Heights vary in how they are given."""
    rng = random.Random(seed)
    out: list[RawBuilding] = []
    keys = sorted({(min(u, v), max(u, v)) for u, v in g.edges()})
    k = 0
    for a, b in keys:
        na, nb = g.nodes[a], g.nodes[b]
        length = math.hypot(nb["x"] - na["x"], nb["y"] - na["y"])
        ux, uy = (nb["x"] - na["x"]) / length, (nb["y"] - na["y"]) / length
        for side in (1, -1):   # 1: left of a -> b
            line = _line(g, b, a) if side == 1 else _line(g, a, b)
            s = 22.0
            while s + 14.0 < length - 22.0:
                k += 1
                depth = 12.0
                back = line + depth / 2 - (3.0 if k % 5 == 0 else 0.0)
                cx = na["x"] + ux * (s + 6) + (-uy) * side * back
                cy = na["y"] + uy * (s + 6) + ux * side * back
                outline = _ell(cx, cy, ux, uy, 11.0, depth) if k % 9 == 0 else _box(cx, cy, ux, uy, 11.0, depth, math.radians(20) if k % 7 == 0 else 0.0)
                height = rng.choice([None, 12.0]) if k % 3 else None
                floors = rng.choice([None, 4]) if height is None else None
                out.append(RawBuilding(outline=outline, source="overture", height_m=height, floors=floors,
                                       kind=rng.choice([None, "residential", "apartments", "commercial"]),
                                       source_id=f"ov-{k:04d}"))
                s += 15.0
    first = out[0]
    out.append(RawBuilding(outline=first.outline, source="osm", source_id="way/1"))                      # a copy: left out
    mid_a, mid_b = g.nodes[keys[0][0]], g.nodes[keys[0][1]]
    mx, my = (mid_a["x"] + mid_b["x"]) / 2, (mid_a["y"] + mid_b["y"]) / 2
    out.append(RawBuilding(outline=_box(mx, my, 1.0, 0.0, 10.0, 6.0), source="osm", source_id="way/2"))  # in the street
    out.append(RawBuilding(outline=((mx + 200, my), (mx + 210, my + 10), (mx + 210, my), (mx + 200, my + 10)),
                           source="osm", source_id="way/3"))                                               # self-crossing, outside
    return out
