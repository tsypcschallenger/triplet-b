"""Where the staged scenarios happen, found by query so they can be staged in any city.

Each function looks at a built Simulation (streets, signals, crosswalks, parking, buildings, drains) and
returns the place its scenario needs, or raises NoAnchor when the city has none. Ties go to the first
in the map's own order, so the answer is the same every time. On the two-block map the queries give
exactly the places the scenarios were tuned on: crosswalk cw_2_1, node 2 with the runner from 5,
building bld-01-03 and drain dip-2-3 (tests/engine/test_anchors.py).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import twin.engine.sim as sim_module
from twin.engine import cameras as cams

MIN_STAGING_EDGE_M = 30.0    # a staged car pulls out of a parking spot on a street at least this long
STRAIGHT_MIN_COS = 0.9       # driving through a junction counts as straight on when the turn's cosine is at least this


class NoAnchor(ValueError):
    """The city has no place for this scenario."""


@dataclass(frozen=True)
class PedHitAnchor:
    node: int        # the signalised junction
    arm: int         # the car comes from here, over the crosswalk across this arm
    exit: int        # and drives straight on to here


@dataclass(frozen=True)
class CarCrashAnchor:
    node: int
    victim_from: int   # the victim drives straight through: victim_from -> node -> victim_to
    victim_to: int
    runner_from: int   # the runner turns left across it: runner_from -> node -> victim_from


@dataclass(frozen=True)
class FloodAnchor:
    zone_index: int                  # in sim.flood_zones
    start: tuple[int, int]           # the driver parks here
    through: tuple[int, int]         # drives along the flooded street
    end: tuple[int, int]             # to a spot here


# ---- geometry helpers -----------------------------------------------------------------------

def _unit(sim: sim_module.Simulation, a: int, b: int) -> tuple[float, float]:
    na, nb = sim.graph.nodes[a], sim.graph.nodes[b]
    dx, dy = nb["x"] - na["x"], nb["y"] - na["y"]
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def _straight(sim: sim_module.Simulation, a: int, node: int, b: int) -> float:
    """Cosine of the turn from a -> node onto node -> b: 1 is dead straight on, 0 a right angle."""
    ax, ay = _unit(sim, a, node)
    bx, by = _unit(sim, node, b)
    return ax * bx + ay * by


def _turn(sim: sim_module.Simulation, a: int, node: int, b: int) -> float:
    """> 0 for a left turn a -> node -> b, < 0 for a right turn."""
    ax, ay = _unit(sim, a, node)
    bx, by = _unit(sim, node, b)
    return ax * by - ay * bx


def _has_spots(sim: sim_module.Simulation, edge: tuple[int, int]) -> bool:
    return sim.graph.has_edge(*edge) and sim.edge_length(*edge) >= MIN_STAGING_EDGE_M and any(
        sp.edge == edge for sp in sim.parking_spots.values())


def _nodes_in_order(sim: sim_module.Simulation) -> list[int]:
    return list(sim.graph.nodes)


def _neighbours(sim: sim_module.Simulation, node: int) -> list[int]:
    order = {n: i for i, n in enumerate(sim.graph.nodes)}
    return sorted((set(sim.graph.predecessors(node)) | set(sim.graph.successors(node))) - {node}, key=order.get)


# ---- the queries ----------------------------------------------------------------------------

def ped_hit(sim: sim_module.Simulation) -> PedHitAnchor:
    """A signalised junction with a crosswalk across an arm the car drives in on, straight on through it,
    with parking on both streets; the straightest such line wins."""
    best = None
    for node in _nodes_in_order(sim):
        if node not in sim.traffic_lights:
            continue
        for arm in _neighbours(sim, node):
            if sim.walk.crosswalk_at(node, arm) is None or not _has_spots(sim, (arm, node)):
                continue
            for out in _neighbours(sim, node):
                if out == arm or not _has_spots(sim, (node, out)):
                    continue
                straight = _straight(sim, arm, node, out)
                if straight < STRAIGHT_MIN_COS:
                    continue
                if best is None or straight > best[0] + 1e-9:
                    best = (straight, PedHitAnchor(node, arm, out))
    if best is None:
        raise NoAnchor("no signalised crosswalk with a straight line of parked streets through its junction")
    return best[1]


def car_crash(sim: sim_module.Simulation) -> CarCrashAnchor:
    """A signalised junction where one car drives straight through on its green while another, from a crossing arm
    on the other phase, turns left into the street the first came from, across its lane."""
    for node in _nodes_in_order(sim):
        light = sim.traffic_lights.get(node)
        if light is None:
            continue
        for v_from in _neighbours(sim, node):
            for v_to in _neighbours(sim, node):
                if v_to == v_from or _straight(sim, v_from, node, v_to) < STRAIGHT_MIN_COS:
                    continue
                if not (_has_spots(sim, (v_from, node)) and _has_spots(sim, (node, v_to))):
                    continue
                for r_from in _neighbours(sim, node):
                    if r_from in (v_from, v_to) or not sim.graph.has_edge(r_from, node) or not sim.graph.has_edge(node, v_from):
                        continue
                    if light.approach_phase.get(r_from) == light.approach_phase.get(v_from):
                        continue
                    if _turn(sim, r_from, node, v_from) <= 0 or not (_has_spots(sim, (r_from, node)) and _has_spots(sim, (node, v_from))):
                        continue
                    if sim.walk.crosswalk_at(node, r_from) is None:
                        continue
                    return CarCrashAnchor(node, v_from, v_to, r_from)
    raise NoAnchor("no signalised junction where a left turn crosses a straight-on lane, with parking on every street")


def building_fire(sim: sim_module.Simulation) -> str:
    """The building that best shows a fire: on a street long enough for the fire truck to stand in front, with the most
    buildings touching it (so a late truck sees it spread), and nearest a traffic camera's junction while still out of
    the camera's direct view, so the smoke sensor and the people on the street are what report it."""
    from twin.engine.buildings import adjacency  # noqa: PLC0415

    buildings = list(sim.buildings.values())
    if not buildings:
        raise NoAnchor("the city has no buildings")
    touching = adjacency(buildings)

    def camera_distance(b) -> float:
        fx, fy = b.front
        return min((math.hypot(c.x - fx, c.y - fy) for c in sim.cameras), default=math.inf)

    def seen(b) -> bool:
        fx, fy = b.front
        return any(math.hypot(c.x - fx, c.y - fy) <= cams.CAMERA_RANGE_M and sim.corridors.line_of_sight(c.x, c.y, fx, fy)
                   for c in sim.cameras)

    long_street = [b for b in buildings if sim.graph.has_edge(*b.street) and sim.edge_length(*b.street) >= MIN_STAGING_EDGE_M]
    pool = long_street or buildings
    most = max(len(touching[b.id]) for b in pool)
    pool = [b for b in pool if len(touching[b.id]) == most]
    unseen = [b for b in pool if not seen(b)] or pool
    return min(unseen, key=camera_distance).id   # min keeps the first of equals


def flood(sim: sim_module.Simulation) -> FloodAnchor:
    """The first drain whose street a car can drive through: in from a parked street, along the dip, out to a parked
    street; the line that leaves straightest on wins (then the straightest way in)."""
    for i, zone in enumerate(sim.flood_zones):
        u, v = zone.street
        best = None
        for a, b in ((u, v), (v, u)):
            if not sim.graph.has_edge(a, b):
                continue
            for s in _neighbours(sim, a):
                if s == b or not _has_spots(sim, (s, a)):
                    continue
                for e in _neighbours(sim, b):
                    if e == a or not _has_spots(sim, (b, e)):
                        continue
                    score = (_straight(sim, a, b, e), _straight(sim, s, a, b))
                    if best is None or score > best[0]:
                        best = (score, FloodAnchor(i, (s, a), (a, b), (b, e)))
        if best is not None:
            return best[1]
    raise NoAnchor("no drain on a street a car can drive through between parked streets")


def direction(sim: sim_module.Simulation, a: int, b: int) -> tuple[float, float]:
    """Unit vector from node a to node b."""
    return _unit(sim, a, b)
