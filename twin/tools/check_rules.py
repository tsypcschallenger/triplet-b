"""Checks the movement rules on the real Simulation, from geometry only, so it
runs against the baseline and the current engine alike, on any world.

Spec (the cross-section the engine implements; see twin/engine/street_profile.py):
  every street has its own cross-section, read from the simulation's road graph:
  asphalt is the band from the centreline to the kerb on each side (the kerb
  offset of that side), the sidewalk runs from the kerb to the building line,
  between the street's two end nodes. Around a node, the area where the bands
  of two of its streets that are not in line cross belongs to both (the paved
  corner of a bend, a junction's box, the sidewalk round its corners); a dead
  end's asphalt runs past its node by its own half width. Crosswalks are bands
  CROSSWALK_W wide, centred where the walk network puts each one along its arm
  (Crosswalk.along_m). Junctions are the nodes with three or more streets.
Rules:
  R1  a pedestrian on foot (walking, waiting, arrived) is never on asphalt
      outside a crosswalk band
  R1b a pedestrian's body never goes past the building line (into a block, or
      off the map): it stays inside the building line of some street
  R1c the straight path between two ticks never crosses asphalt outside a
      crosswalk band (catches cutting across a street between ticks)
  R1d a pedestrian who is not distracted steps onto a signalised crosswalk only
      on the WALK signal
  R2  no two pedestrians overlap (centre distance < 2 x body radius)
  R3  a car stopped at a red light has its front before the crosswalk, and is
      never pushed backwards along its edge
  R4  a car driving into a pedestrian is flagged as an accident (forced scenario)
  R5  a car never stands still (below 0.1 m/s) with any part of its body on a
      crosswalk or inside a junction box (crashed cars excepted, and cars
      giving way to a pedestrian on a crosswalk just ahead of them, e.g. a
      distracted one who stepped out in front of a car already in the junction;
      ambulances may stop anywhere on a call)
  R6  no two car bodies overlap (crashed pairs excepted): every overlap must be a
      real, detected crash
Usage (from twin/): uv run python -m tools.check_rules
From Python, on any world: check(world=..., seeds=(7,), seconds=60.0, cars=3, pedestrians=6)
"""
from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from functools import cache

import networkx as nx

from twin.engine.car_collisions import body_corners, overlap_depth
from twin.engine.street_profile import building_line_offset, kerb_offset
from twin.engine.traffic_lights import WALK
from twin.engine.walk_network import WalkNetwork, build_walk_network
from twin.world.map import build_two_blocks_graph
from twin.world.scenario import build_simulation, step
from twin.world.spec import WorldSpec

CROSSWALK_W = 3.0
BODY_RADIUS_M = 0.3
BODY_DIAMETER_M = 2 * BODY_RADIUS_M
PATH_SAMPLE_M = 0.1
IN_LINE_SIN = 0.05     # two arms closer to a straight line than this make one street through a junction
GRID_CELL_M = 50.0     # a point is tested only against the streets and junctions near it
# rules measured but not enforced yet (rule_violations leaves them out); none at the moment
OPEN_RULES: frozenset[str] = frozenset()
STEPPING_OFF_M = 2.5  # R5: a pedestrian this close past the kerb still holds the car
YIELD_AHEAD_M = 6.0   # R5: a car waits for a pedestrian on the crosswalk under this much road ahead of it
ON_FOOT = ("walking", "waiting", "arrived", "calling")


def rule_violations(result: dict) -> dict:
    """Enforced rules with a non-zero count."""
    return {k: n for k, n in result.items() if k.startswith("R") and n and k not in OPEN_RULES}


def _right_of(graph: nx.MultiDiGraph, u: int, v: int, offset) -> float:
    """An offset on the right of travel u->v; a one-way street seen against its direction
    has a symmetric cross-section, so its own edge v->u answers."""
    return offset(graph, u, v) if graph.has_edge(u, v) else offset(graph, v, u)


def _sides(graph: nx.MultiDiGraph, u: int, v: int, offset) -> tuple[float, float]:
    """(right, left) of travel u->v; the left of u->v is the right of v->u."""
    return _right_of(graph, u, v, offset), _right_of(graph, v, u, offset)


def _side(pair: tuple[float, float], lateral: float) -> float:
    return pair[0] if lateral >= 0 else pair[1]


@dataclass(frozen=True)
class Street:
    """One street (both directions) in its own frame: along from a, lateral positive to the right of a->b."""
    a: int
    b: int
    ax: float
    ay: float
    ux: float
    uy: float
    length: float
    kerb: tuple[float, float]         # (right, left) of a->b
    line: tuple[float, float]         # building line, (right, left) of a->b
    past: tuple[float, float]         # a dead end's road runs past its node by its own half width; 0 elsewhere,
                                      # where the node's area (NodeArea) covers the corner

    def frame(self, x: float, y: float) -> tuple[float, float]:
        dx, dy = x - self.ax, y - self.ay
        return dx * self.ux + dy * self.uy, dx * self.uy - dy * self.ux

    def on_asphalt(self, x: float, y: float) -> bool:
        along, lateral = self.frame(x, y)
        return abs(lateral) < _side(self.kerb, lateral) and -self.past[0] <= along <= self.length + self.past[1]

    def inside_building_line(self, x: float, y: float, radius: float) -> bool:
        along, lateral = self.frame(x, y)
        reach = [max(self.line) - radius if p else 0.0 for p in self.past]   # a dead end's sidewalk wraps its end
        return abs(lateral) <= _side(self.line, lateral) - radius and -reach[0] <= along <= self.length + reach[1]


@dataclass(frozen=True)
class NodeArea:
    """Round a node: the outer corners its streets' own bands leave out, and its junction box.

    A street's band ends at its nodes. Between two streets that turn by less than 180 degrees
    the bands overlap and pave the inner corner themselves; on the outer side of a turn (a gap of
    more than 180 degrees between consecutive streets) the paving, and the sidewalk, reach on to
    where the two kerb lines (building lines) meet: that lobe, behind both streets, is added here.
    A junction's box is the asphalt where two streets that are not in line cross, as far out as the corner
    of a square of their two widths (_box_radius)."""
    node: int
    x: float
    y: float
    junction: bool                    # three or more streets meet here
    arms: tuple[tuple[float, float, tuple[float, float], tuple[float, float]], ...]   # (ux, uy, kerb, line) of node->arm
    crossings: tuple[tuple[int, int], ...]   # every pair of arms not in line
    lobes: tuple[tuple[int, int], ...]       # consecutive arms with an outer corner between them

    def _inside(self, x: float, y: float, offset: int, margin: float, strict: bool) -> list[bool]:
        """Per arm: is the point within that arm's band, its whole line through the node?"""
        dx, dy = x - self.x, y - self.y
        inside = []
        for arm in self.arms:
            lateral = dx * arm[1] - dy * arm[0]
            limit = _side(arm[offset], lateral) - margin
            inside.append(abs(lateral) < limit if strict else abs(lateral) <= limit)
        return inside

    def on_asphalt(self, x: float, y: float) -> bool:
        inside = self._inside(x, y, 2, 0.0, strict=True)
        return any(inside[i] and inside[j] for i, j in self.lobes)

    def in_box(self, x: float, y: float) -> bool:
        inside = self._inside(x, y, 2, 0.0, strict=True)
        away = math.hypot(x - self.x, y - self.y)
        return self.junction and any(inside[i] and inside[j] and away <= self._box_radius(i, j) for i, j in self.crossings)

    def _box_radius(self, i: int, j: int) -> float:
        """How far from the node two crossing bands count as its box. Streets that meet at a shallow angle
        overlap along a long sliver (a 13 degree bend of a real street: 16 m), which is the bend, not a
        junction; the box is as far out as the corner of the square two streets of these widths make at right
        angles. (At right angles, as on the two-block map, that is the whole overlap.)"""
        return math.hypot(max(self.arms[i][2]), max(self.arms[j][2])) + 1e-6

    def inside_building_line(self, x: float, y: float, radius: float) -> bool:
        inside = self._inside(x, y, 3, radius, strict=False)
        return any(inside[i] and inside[j] for i, j in self.lobes)

    def reach(self) -> float:
        """Distance from the node to the farthest corner of its area: two bands of half widths
        w1 and w2 crossing at angle t meet in a parallelogram within (w1 + w2) / sin t of the node."""
        out = 0.0
        for i, k in self.crossings:
            (ax, ay, _, la), (bx, by, _, lb) = self.arms[i], self.arms[k]
            out = max(out, (max(la) + max(lb)) / abs(ax * by - ay * bx))
        return out


class _Grid:
    """Items by the grid cells their bounding box touches, kept in the order they were added."""

    def __init__(self) -> None:
        self._cells: dict[tuple[int, int], list] = {}

    def add(self, item, xmin: float, ymin: float, xmax: float, ymax: float) -> None:
        for i in range(math.floor(xmin / GRID_CELL_M), math.floor(xmax / GRID_CELL_M) + 1):
            for j in range(math.floor(ymin / GRID_CELL_M), math.floor(ymax / GRID_CELL_M) + 1):
                self._cells.setdefault((i, j), []).append(item)

    def near(self, x: float, y: float) -> list:
        return self._cells.get((math.floor(x / GRID_CELL_M), math.floor(y / GRID_CELL_M)), [])


def _arm_nodes(graph: nx.MultiDiGraph, n: int) -> list[int]:
    return sorted(m for m in set(graph.predecessors(n)) | set(graph.successors(n)) if m != n)


def _street_pairs(graph: nx.MultiDiGraph) -> list[tuple[int, int]]:
    """Each street once, in the graph's edge order, seen from the first of its edges listed."""
    seen, out = set(), []
    for u, v in graph.edges():
        key = (min(u, v), max(u, v))
        if u != v and key not in seen:
            seen.add(key)
            out.append((u, v))
    return out


def _xy(graph: nx.MultiDiGraph, n: int) -> tuple[float, float]:
    return graph.nodes[n]["x"], graph.nodes[n]["y"]


def _street(graph: nx.MultiDiGraph, a: int, b: int) -> Street:
    (ax, ay), (bx, by) = _xy(graph, a), _xy(graph, b)
    length = math.hypot(bx - ax, by - ay)
    kerb = _sides(graph, a, b, kerb_offset)
    past = tuple(max(kerb) if len(_arm_nodes(graph, n)) == 1 else 0.0 for n in (a, b))
    return Street(a=a, b=b, ax=ax, ay=ay, ux=(bx - ax) / length, uy=(by - ay) / length, length=length,
                  kerb=kerb, line=_sides(graph, a, b, building_line_offset), past=past)


def _not_in_line(arms, i: int, j: int) -> bool:
    return abs(arms[i][0] * arms[j][1] - arms[i][1] * arms[j][0]) >= IN_LINE_SIN


def _outer_corners(arms) -> tuple[tuple[int, int], ...]:
    """Consecutive arms (counter-clockwise) more than 180 degrees apart, not in line."""
    if len(arms) < 2:
        return ()
    order = sorted(range(len(arms)), key=lambda i: math.atan2(arms[i][1], arms[i][0]))
    out = []
    for i, j in zip(order, order[1:] + order[:1]):
        gap = (math.atan2(arms[j][1], arms[j][0]) - math.atan2(arms[i][1], arms[i][0])) % (2 * math.pi)
        if gap > math.pi and _not_in_line(arms, i, j):
            out.append((i, j))
    return tuple(out)


def _node_area(graph: nx.MultiDiGraph, n: int) -> NodeArea:
    x, y = _xy(graph, n)
    arms = []
    for m in _arm_nodes(graph, n):
        mx, my = _xy(graph, m)
        d = math.hypot(mx - x, my - y)
        arms.append(((mx - x) / d, (my - y) / d, _sides(graph, n, m, kerb_offset),
                     _sides(graph, n, m, building_line_offset)))
    crossings = tuple((i, j) for i in range(len(arms)) for j in range(i + 1, len(arms)) if _not_in_line(arms, i, j))
    return NodeArea(node=n, x=x, y=y, junction=len(arms) >= 3, arms=tuple(arms), crossings=crossings,
                    lobes=_outer_corners(arms))


class RuleGeometry:
    """Where asphalt, crosswalks, junction boxes and building lines are, read from one world's
    road graph and walk network, with the rule tests that need only a point."""

    def __init__(self, graph: nx.MultiDiGraph, walk: WalkNetwork) -> None:
        self.streets = [_street(graph, a, b) for a, b in _street_pairs(graph)]
        self.crosswalk_along = {(cw.node, cw.arm): cw.along_m for cw in walk.crosswalks.values()}
        self.node_areas = [a for a in (_node_area(graph, n) for n in graph.nodes) if a.crossings]
        self._streets_near = _Grid()
        for s in self.streets:
            pad = max(s.line) + max(s.past)
            bx, by = s.ax + s.ux * s.length, s.ay + s.uy * s.length
            self._streets_near.add(s, min(s.ax, bx) - pad, min(s.ay, by) - pad, max(s.ax, bx) + pad, max(s.ay, by) + pad)
        self._nodes_near = _Grid()
        for area in self.node_areas:
            r = area.reach()
            self._nodes_near.add(area, area.x - r, area.y - r, area.x + r, area.y + r)

    @classmethod
    def of(cls, sim) -> RuleGeometry:
        return cls(sim.graph, sim.walk)

    def crosswalk_band(self, x: float, y: float) -> tuple[int, int] | None:
        """(intersection node, crossed arm) of the crosswalk whose asphalt the point is on."""
        for s in self._streets_near.near(x, y):
            along, lateral = s.frame(x, y)
            if abs(lateral) >= _side(s.kerb, lateral):
                continue
            for node, arm, d in ((s.a, s.b, along), (s.b, s.a, s.length - along)):
                centre = self.crosswalk_along.get((node, arm))
                if centre is not None and abs(d - centre) <= CROSSWALK_W / 2:
                    return node, arm
        return None

    def on_asphalt(self, x: float, y: float) -> bool:
        return any(s.on_asphalt(x, y) for s in self._streets_near.near(x, y)) or \
            any(a.on_asphalt(x, y) for a in self._nodes_near.near(x, y))

    def on_asphalt_outside_crosswalk(self, x: float, y: float) -> bool:
        # includes the junction boxes: no legal pedestrian spot lies inside one
        return self.on_asphalt(x, y) and self.crosswalk_band(x, y) is None

    def in_junction_box(self, x: float, y: float) -> bool:
        return self.on_asphalt(x, y) and any(a.in_box(x, y) for a in self._nodes_near.near(x, y))

    def past_building_line(self, x: float, y: float, radius: float = BODY_RADIUS_M) -> bool:
        """True if a body at x, y reaches past the building line of every street,
        i.e. into a block or off the map."""
        return not any(s.inside_building_line(x, y, radius) for s in self._streets_near.near(x, y)) and \
            not any(a.inside_building_line(x, y, radius) for a in self._nodes_near.near(x, y))

    def path_crosses_road(self, x0: float, y0: float, x1: float, y1: float) -> bool:
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / PATH_SAMPLE_M))
        return any(
            self.on_asphalt_outside_crosswalk(x0 + (x1 - x0) * i / steps, y0 + (y1 - y0) * i / steps)
            for i in range(1, steps)
        )

    def crossing_band(self, ped) -> tuple[int, int] | None:
        """The crosswalk a pedestrian is on, or has just stepped off (within STEPPING_OFF_M
        behind them): drivers wait until they are clear of the kerb, as the engine does."""
        band = self.crosswalk_band(ped.x, ped.y)
        if band is None:
            h = ped.heading
            band = self.crosswalk_band(ped.x - math.cos(h) * STEPPING_OFF_M, ped.y - math.sin(h) * STEPPING_OFF_M)
        return band

    def giving_way(self, car, peds_on_crosswalks) -> bool:
        """A pedestrian is on the crosswalk the car is about to drive over (under the next
        YIELD_AHEAD_M in front of its bumper)."""
        ux, uy = math.cos(car.heading), math.sin(car.heading)
        ahead = {self.crosswalk_band(car.x + ux * s / 2, car.y + uy * s / 2) for s in range(int(YIELD_AHEAD_M * 2) + 1)}
        ahead.discard(None)
        return any(self.crossing_band(p) in ahead for p in peds_on_crosswalks)


@cache
def two_blocks_geometry() -> RuleGeometry:
    """The two-block map's geometry, for the point tests below (signals do not move anything)."""
    road = build_two_blocks_graph()
    return RuleGeometry(road, build_walk_network(road, set()))


# point tests on the two-block map, for callers that do not hold a simulation
def crosswalk_band(x: float, y: float) -> tuple[int, int] | None:
    return two_blocks_geometry().crosswalk_band(x, y)


def on_asphalt_outside_crosswalk(x: float, y: float) -> bool:
    return two_blocks_geometry().on_asphalt_outside_crosswalk(x, y)


def in_junction_box(x: float, y: float) -> bool:
    return two_blocks_geometry().in_junction_box(x, y)


def past_building_line(x: float, y: float, radius: float = BODY_RADIUS_M) -> bool:
    return two_blocks_geometry().past_building_line(x, y, radius)


def path_crosses_road(x0: float, y0: float, x1: float, y1: float) -> bool:
    return two_blocks_geometry().path_crosses_road(x0, y0, x1, y1)


def body_points(x: float, y: float, heading: float, length: float) -> list[tuple[float, float]]:
    """Corners, edge midpoints and centre of a car body behind its front bumper."""
    c = body_corners(x, y, heading, length)
    mids = [((c[i][0] + c[(i + 1) % 4][0]) / 2, (c[i][1] + c[(i + 1) % 4][1]) / 2) for i in range(4)]
    centre = ((c[0][0] + c[2][0]) / 2, (c[0][1] + c[2][1]) / 2)
    return c + mids + [centre]


def _new_counts() -> dict:
    return {
        "R1_ped_on_road_ticks": 0,
        "R1b_ped_past_building_line_ticks": 0,
        "R1c_ped_path_across_road": 0,
        "R1d_ped_entered_crosswalk_without_walk": 0,
        "R2_ped_overlap_ticks": 0,
        "R3_stopped_past_line": 0,
        "R3_pushed_back": 0,
        "R5_car_stopped_on_crosswalk_or_junction": 0,
        "R6_car_overlap_ticks": 0,
    }


class _Tracker:
    """Counts the rules tick by tick; remembers what the previous tick looked like."""

    def __init__(self, sim) -> None:
        self.sim = sim
        self.geo = RuleGeometry.of(sim)
        self.v = _new_counts()
        self.walking_ticks = 0
        self.last: dict = {}
        self.prev_pos: dict[str, tuple[float, float]] = {}
        self.prev_band: dict[str, tuple[int, int] | None] = {}

    def tick(self) -> None:
        peds = [p for p in self.sim.pedestrians.values() if p.status in ON_FOOT]
        self._pedestrians(peds)
        self._pedestrian_overlaps(peds)
        bodies = [
            c for c in list(self.sim.cars.values()) + [u for u in self.sim.units.values() if not u.finished]
            if getattr(c, "status", "") != "crashed"
        ]
        self._stopped_in_the_way(bodies, peds)
        self._car_overlaps(bodies)
        self._red_lights()

    def _pedestrians(self, peds) -> None:
        geo, v = self.geo, self.v
        for p in peds:
            if p.status != "arrived":
                self.walking_ticks += 1
            if geo.on_asphalt_outside_crosswalk(p.x, p.y):
                v["R1_ped_on_road_ticks"] += 1
            if geo.past_building_line(p.x, p.y):
                v["R1b_ped_past_building_line_ticks"] += 1
            if p.id in self.prev_pos and geo.path_crosses_road(*self.prev_pos[p.id], p.x, p.y):
                v["R1c_ped_path_across_road"] += 1
            band = geo.crosswalk_band(p.x, p.y)
            if band and self.prev_band.get(p.id) is None and p.id in self.prev_band and not p.distracted:
                light = self.sim.traffic_lights.get(band[0])
                if light is not None and light.walk_state != WALK:
                    v["R1d_ped_entered_crosswalk_without_walk"] += 1
            self.prev_pos[p.id] = (p.x, p.y)
            self.prev_band[p.id] = band

    def _pedestrian_overlaps(self, peds) -> None:
        for i, p in enumerate(peds):
            for q in peds[i + 1:]:
                if math.hypot(p.x - q.x, p.y - q.y) < BODY_DIAMETER_M - 0.02:
                    self.v["R2_ped_overlap_ticks"] += 1

    def _stopped_in_the_way(self, bodies, peds) -> None:
        geo = self.geo
        on_crosswalks = [p for p in peds if p.status == "walking" and geo.crossing_band(p)]
        for c in bodies:
            if c.id in self.sim.units:
                continue  # R5 is about cars: an emergency vehicle stops at the scene, even in a junction
            if c.speed < 0.1 and any(
                geo.crosswalk_band(x, y) or geo.in_junction_box(x, y)
                for x, y in body_points(c.x, c.y, c.heading, c.params.length)
            ) and not geo.giving_way(c, on_crosswalks):
                self.v["R5_car_stopped_on_crosswalk_or_junction"] += 1

    def _car_overlaps(self, bodies) -> None:
        for i, a in enumerate(bodies):
            for b in bodies[i + 1:]:
                if abs(a.x - b.x) > 10 or abs(a.y - b.y) > 10:
                    continue
                if overlap_depth(body_corners(a.x, a.y, a.heading, a.params.length),
                                 body_corners(b.x, b.y, b.heading, b.params.length)) > 0.05:
                    self.v["R6_car_overlap_ticks"] += 1

    def _red_lights(self) -> None:
        sim, v = self.sim, self.v
        for c in sim.cars.values():
            if c.finished or c.status != "driving":
                self.last.pop(c.id, None)
                continue
            u, w = c.route_nodes[c.edge_index], c.route_nodes[c.edge_index + 1]
            key = (u, w, c.edge_index)
            if c.id in self.last and self.last[c.id][0] == key and c.dist_on_edge < self.last[c.id][1] - 1e-6:
                v["R3_pushed_back"] += 1
            self.last[c.id] = (key, c.dist_on_edge)
            light = sim.traffic_lights.get(w)
            crosswalk = self.geo.crosswalk_along.get((w, u))
            if light and crosswalk is not None and light.state_for_approach(u) == "red" and c.speed < 0.1:
                if sim.edge_length(u, w) - c.dist_on_edge < crosswalk + CROSSWALK_W / 2:
                    v["R3_stopped_past_line"] += 1

    def result(self) -> dict:
        return {**self.v, "walking_ticks": self.walking_ticks, "accidents": len(getattr(self.sim, "accidents", []))}


def run_movement_checks(seconds: float, scenario=None, **kw) -> dict:
    """Random traffic built from `kw` (build_simulation's arguments, `world` included), or a
    scripted twin.world.scenarios.Scenario."""
    if scenario is None:
        sim = build_simulation(**kw)
        advance = lambda: step(sim)  # noqa: E731
    else:
        sim, advance = scenario.sim, scenario.step
    tracker = _Tracker(sim)
    for _ in range(int(seconds / 0.1)):
        advance()
        tracker.tick()
    return tracker.result()


def run_forced_collision() -> str:
    """A pedestrian frozen in the middle of a lane, a car driving straight at it
    with pedestrian yielding switched off: must produce exactly one accident.
    On the two-block map: it tests accident detection, not the geometry."""
    sim = build_simulation(cars=0, pedestrians=1, runners=0)
    if not hasattr(sim, "accidents"):
        return "FAIL: Simulation has no accident detection (no .accidents)"
    car = sim.spawn_car(1, 3)  # along y=0, east
    car.yield_to_pedestrians = False
    ped = next(iter(sim.pedestrians.values()))
    ped.status, ped.finished, ped.loop = "walking", True, False  # frozen: not stepped by the sim
    ped.force.x, ped.force.y = 40.0, -2.5  # middle of the eastbound lane
    for _ in range(200):
        sim.tick(0.1)
        if sim.accidents:
            break
    if len(sim.accidents) != 1:
        return f"FAIL: expected 1 accident, got {len(sim.accidents)}"
    a = sim.accidents[0]
    flagged = a["car_id"] == car.id and a["pedestrian_id"] == ped.id and car.status == "crashed"
    in_state = any(x["id"] == a["id"] for x in sim.state()["accidents"])
    for _ in range(600):  # a minute on: nothing is dispatched, the accident stays open
        sim.tick(0.1)
    still_open = a["cleared_t"] is None and car.id in sim.cars and ped.id in sim.pedestrians
    cleared = still_open and sim.clear_accident(a["id"]) and car.id not in sim.cars and ped.id not in sim.pedestrians
    ok = flagged and in_state and cleared
    return ("PASS: " if ok else "FAIL: ") + f"flagged={flagged} in_state={in_state} cleared_by_call={cleared} {a}"


CONFIGS = (
    ("spike 5 cars / 5 peds", {"cars": 5, "pedestrians": 5, "runners": 2, "distracted": 1}),
    ("dense 15 cars / 25 peds", {"cars": 15, "pedestrians": 25, "runners": 5}),
)
SEEDS = (7, 11, 23)


def check(world: WorldSpec | None = None, seeds=SEEDS, seconds: float = 180.0, configs=CONFIGS,
          **traffic) -> list[tuple[str, int, dict]]:
    """(label, seed, counts) of every run on `world` (the two-block map by default). Traffic given
    as build_simulation arguments (cars=, pedestrians=, ...) replaces `configs` with that one."""
    if traffic:
        configs = ((f"{traffic.get('cars', 5)} cars / {traffic.get('pedestrians', 5)} peds", traffic),)
    return [(label, seed, run_movement_checks(seconds, seed=seed, world=world, **kw))
            for label, kw in configs for seed in seeds]


def main() -> None:
    failed = False
    for label, seed, r in check():
        bad = rule_violations(r)
        failed |= bool(bad)
        still_open = {k: r[k] for k in sorted(OPEN_RULES)}
        print(f"{label}, seed {seed}: {'PASS' if not bad else 'FAIL'} {r}  (open, not enforced: {still_open})")
    r4 = run_forced_collision()
    failed |= r4.startswith("FAIL")
    print("R4 forced car-pedestrian collision:", r4)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
