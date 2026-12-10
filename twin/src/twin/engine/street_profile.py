"""Street cross-section: where lanes, parking, kerb and sidewalk sit, measured
sideways from a street's centreline. One source of truth for cars, parking,
pedestrians, crosswalks and the viewers.

For one direction of travel (offsets grow to the right of travel):

    centreline | driving lanes | parking lane | kerb | sidewalk | building line
               0          driving_outer      kerb_offset     kerb + sidewalk

On a two-way street each direction's lanes sit on its own side of the centreline
(sim._update_xy pushes them out by half their block width); a one-way street's
lanes are centred on the centreline.

Every street can have its own widths, as edge attributes (a generated city sets them from
the real street): `lane_width_m`, `parking_lane_m` (0 for no parking lane) and `sidewalk_m`.
An edge without them has the defaults below, which are the two-block map's.
"""
from __future__ import annotations

import networkx as nx

from twin.engine.road_network import LANE_WIDTH_M

PARKING_LANE_M = 3.0
SIDEWALK_WIDTH_M = 4.0
CROSSWALK_WIDTH_M = 3.0
STOP_LINE_GAP_M = 1.0       # stop line sits this far before the crosswalk


def _edge(graph: nx.MultiDiGraph, u: int, v: int) -> dict:
    data = graph.get_edge_data(u, v)
    if not data:
        raise ValueError(f"no edge {u}->{v}")
    return data[0]


def _either_way(graph: nx.MultiDiGraph, u: int, v: int) -> dict:
    """Edge u->v, or v->u for a one-way street seen against its direction (its cross-section is symmetric)."""
    return _edge(graph, u, v) if graph.has_edge(u, v) else _edge(graph, v, u)


def is_oneway(graph: nx.MultiDiGraph, u: int, v: int) -> bool:
    """A street with an edge one way only, or tagged one-way; also asked from its far end."""
    if not (graph.has_edge(u, v) and graph.has_edge(v, u)):
        return True
    return bool(_edge(graph, u, v).get("oneway"))


def lane_width(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    """Width of one driving lane of u->v."""
    return _either_way(graph, u, v).get("lane_width_m", LANE_WIDTH_M)


def parking_lane_width(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    """Width of the parking lane on the right of u->v; 0 when the street has none."""
    return _either_way(graph, u, v).get("parking_lane_m", PARKING_LANE_M)


def sidewalk_width(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    """Width of the sidewalk on the right of u->v."""
    return _either_way(graph, u, v).get("sidewalk_m", SIDEWALK_WIDTH_M)


def driving_outer_offset(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    """Outer edge of the driving lanes of edge u->v (right of travel)."""
    lanes = _either_way(graph, u, v).get("lanes", 1)
    median = 0.0 if is_oneway(graph, u, v) else lanes / 2.0
    return (median + lanes / 2.0) * lane_width(graph, u, v)


def parking_offset(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    """Centre of a parked car on the right of u->v."""
    return driving_outer_offset(graph, u, v) + parking_lane_width(graph, u, v) / 2.0


def kerb_offset(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    return driving_outer_offset(graph, u, v) + parking_lane_width(graph, u, v)


def sidewalk_centre_offset(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    """Centreline of the sidewalk on the right of travel u->v."""
    return kerb_offset(graph, u, v) + sidewalk_width(graph, u, v) / 2.0


def building_line_offset(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    """Outer edge of the sidewalk on the right of u->v, where the buildings start."""
    return kerb_offset(graph, u, v) + sidewalk_width(graph, u, v)


def right_sidewalk_offset(graph: nx.MultiDiGraph, u: int, v: int) -> float:
    """Sidewalk centre on the right of u->v, also for a one-way street walked against
    its direction (u->v missing): a one-way cross-section is symmetric."""
    if graph.has_edge(u, v):
        return sidewalk_centre_offset(graph, u, v)
    return sidewalk_centre_offset(graph, v, u)


def edge_profile(graph: nx.MultiDiGraph, u: int, v: int) -> dict:
    """The cross-section of u->v, for the viewers: every offset from the centreline, right of travel."""
    return {
        "lane_width_m": lane_width(graph, u, v),
        "driving_outer_m": driving_outer_offset(graph, u, v),
        "parking_lane_m": parking_lane_width(graph, u, v),
        "kerb_m": kerb_offset(graph, u, v),
        "sidewalk_width_m": sidewalk_width(graph, u, v),
    }
