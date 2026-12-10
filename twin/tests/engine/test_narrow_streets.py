"""Cars on real-width streets: 3 m lanes, 1.5 m sidewalks, no parking lane. The two-block map's 5 m lanes
hide how a car really sweeps a corner (its front swings about a metre wide of the lane, its rear and
flank cut the corner), so these cases run on a small grid of streets with the real widths."""
import math

import networkx as nx

from tools.check_rules import RuleGeometry
from twin.engine.car_collisions import body_corners
from twin.engine.routing import build_turn_graph, route_between
from twin.world.scenario import build_simulation, step
from twin.world.spec import WorldSpec

SPACING = 80.0
LANE_M = 3.0
CAR_HALF_WIDTH_M = 1.0


def grid_world(lanes: int = 1, lane_w: float = LANE_M, lanes_on: dict | None = None) -> tuple[WorldSpec, dict]:
    """A 3 x 3 grid of two-way streets (node ids 1..9, row by row from y = 0), no signals. `lanes_on`:
    lanes per direction of single streets, {(u, v): n}."""
    g = nx.MultiDiGraph(crs="local-metres")
    ids = {(r, c): r * 3 + c + 1 for r in range(3) for c in range(3)}
    for (r, c), n in ids.items():
        g.add_node(n, x=c * SPACING, y=r * SPACING)
    for (r, c), n in ids.items():
        for dr, dc in ((0, 1), (1, 0)):
            if (r + dr, c + dc) in ids:
                m = ids[(r + dr, c + dc)]
                for u, v in ((n, m), (m, n)):
                    g.add_edge(u, v, length=SPACING, lanes=(lanes_on or {}).get((u, v), lanes), oneway=False,
                               highway="residential", speed_kph=40.0, travel_time=SPACING / (40.0 / 3.6),
                               lane_width_m=lane_w, parking_lane_m=0.0, sidewalk_m=1.5)
    return WorldSpec(name="grid", graph=g, signalised_nodes=frozenset()), ids


def drive(world: WorldSpec, route: list[int], lane: int = 0, seconds: float = 40.0, observe=None):
    """One car on `route` from 30 m before the end of its first street; `observe(sim, car)` every tick."""
    sim = build_simulation(cars=0, pedestrians=0, runners=0, seed=1, world=world)
    car = sim.spawn_car(route[0], route[-1], car_id="c")
    car.route_nodes, car.lane = list(route), lane
    car.dist_on_edge = SPACING - 30.0
    sim._place_on_route(car)
    for _ in range(int(seconds / 0.1)):
        step(sim)
        if car.finished:
            break
        if observe:
            observe(sim, car)
    return sim, car


def test_a_right_turn_on_3_m_lanes_stays_off_the_opposite_lane_and_the_corner():
    """The body must not reach the opposite lane's car (its near flank is 0.5 m past the centre line) nor
    sweep far over the kerb corner where people walk (sidewalk 1.5 m: a body 0.5 m over it hits one)."""
    world, ids = grid_world()
    geo = RuleGeometry(world.graph, build_simulation(cars=0, pedestrians=0, seed=1, world=world).walk)
    worst = {"left": -9.0, "kerb": 0.0}

    def watch(sim, car):
        r, i = car.route_nodes, car.edge_index
        corners = body_corners(car.x, car.y, car.heading, car.params.length)
        if i > 0:
            lx, ly, ux, uy = sim._lane_xy(r[i], r[i + 1], 0, car.dist_on_edge)
            worst["left"] = max(worst["left"], max((q[0] - lx) * -uy + (q[1] - ly) * ux for q in corners))
        node = sim.graph.nodes[r[1]]
        for q in corners:
            if not geo.on_asphalt(*q):
                # distance into the sidewalk block at the corner, from the kerb lines (3 m from the centre lines)
                worst["kerb"] = max(worst["kerb"], min(abs(q[0] - node["x"]), abs(q[1] - node["y"])) - LANE_M)

    drive(world, [ids[(1, 0)], ids[(1, 1)], ids[(0, 1)]], observe=watch)
    assert worst["left"] <= LANE_M / 2 + 0.5, worst     # opposite lane's car starts 0.5 m past the centre line
    assert worst["kerb"] <= 0.5, worst


def test_a_car_does_not_run_into_a_wreck_left_standing_in_a_junction():
    world, ids = grid_world()
    sim = build_simulation(cars=0, pedestrians=0, runners=0, seed=1, world=world)
    wreck = sim.spawn_car(ids[(0, 1)], ids[(2, 1)], car_id="wreck")        # north along x = 80 ...
    wreck.route_nodes, wreck.lane = [ids[(0, 1)], ids[(1, 1)], ids[(2, 1)]], 0
    wreck.dist_on_edge = SPACING - 0.5                                      # ... stopped in the middle of the junction
    sim._place_on_route(wreck)
    wreck.status, wreck.speed = "crashed", 0.0
    car = sim.spawn_car(ids[(1, 0)], ids[(1, 2)], car_id="c")             # east along y = 80, across its body
    car.route_nodes, car.lane, car.dist_on_edge = [ids[(1, 0)], ids[(1, 1)], ids[(1, 2)]], 0, SPACING - 40.0
    sim._place_on_route(car)
    for _ in range(600):
        step(sim)
    assert sim.accidents == []
    assert car.edge_index == 0 and car.dist_on_edge < SPACING   # waits before the junction, for the wreck to be cleared


def test_a_car_waits_for_a_person_standing_where_its_turn_sweeps_the_corner():
    world, ids = grid_world()
    sim = build_simulation(cars=0, pedestrians=1, runners=0, seed=1, world=world)
    ped = next(iter(sim.pedestrians.values()))
    ped.status, ped.finished, ped.loop = "walking", True, False          # frozen: not stepped by the sim
    node = sim.graph.nodes[ids[(1, 1)]]
    ped.force.x, ped.force.y = node["x"] - 4.0, node["y"] - 4.0           # the sidewalk corner a right turn cuts
    ped.force.vx = ped.force.vy = 0.0
    car = sim.spawn_car(ids[(1, 0)], ids[(0, 1)], car_id="c")
    car.route_nodes, car.lane, car.dist_on_edge = [ids[(1, 0)], ids[(1, 1)], ids[(0, 1)]], 0, SPACING - 30.0
    sim._place_on_route(car)
    for _ in range(500):
        step(sim)
    assert sim.accidents == []


def test_a_car_in_the_wrong_lane_moves_over_before_a_right_turn():
    world, ids = grid_world(lanes=2, lane_w=3.5)
    seen = {}

    def watch(sim, car):
        if car.edge_index == 0:
            seen["lane"] = car.lane

    drive(world, [ids[(1, 0)], ids[(1, 1)], ids[(0, 1)]], lane=1, observe=watch)
    assert seen["lane"] == 0


def test_two_lanes_reaching_a_one_lane_street_do_not_meet_inside_the_junction():
    # the street east of the middle junction has one lane: the cars in lanes 0 and 1 of the street
    # from the west both go on east, and one of them must wait for the other
    world, ids = grid_world(lanes=2, lane_w=3.5, lanes_on={(5, 6): 1})
    sim = build_simulation(cars=0, pedestrians=0, runners=0, seed=1, world=world)
    for name, lane, back in (("a", 0, 36.0), ("b", 1, 38.0)):
        car = sim.spawn_car(4, 6, car_id=name)
        car.route_nodes, car.lane, car.dist_on_edge = [4, 5, 6], lane, SPACING - back
        car.speed = 6.0
        sim._place_on_route(car)
    for _ in range(600):
        step(sim)
    assert sim.accidents == []


def test_a_hairpin_turn_costs_more_than_a_way_round():
    """A Y junction taken the wrong way round (a turn of about 140 degrees) is a route of last resort."""
    g = nx.MultiDiGraph()
    for n, (x, y) in {1: (0.0, 0.0), 2: (100.0, 0.0), 3: (20.0, 67.0), 4: (100.0, 30.0), 5: (0.0, 30.0)}.items():
        g.add_node(n, x=x, y=y)
    for u, v in ((1, 2), (2, 3), (2, 4), (4, 5), (5, 1)):    # 1 -> 2 then back to 3 is a hairpin; 2 -> 4 -> 5 -> 1 is the way round
        g.add_edge(u, v, length=100.0, travel_time=10.0)
    turns = build_turn_graph(g)
    assert turns[(1, 2)][(2, 3)]["weight"] > 100.0   # hairpin: 10 s + the penalty
    assert turns[(1, 2)][(2, 4)]["weight"] == 10.0
    assert route_between(turns, (1, 2), 10.0, (4, 5), 10.0, 5.0) == [1, 2, 4, 5]


def test_the_corner_turn_zone_follows_the_street_width():
    from twin.engine.turn_paths import TURN_ZONE_M, turn_zone

    assert turn_zone(80.0, 80.0) == TURN_ZONE_M                       # the two-block map's kerb 8 m: unchanged
    assert turn_zone(80.0, 80.0, square_reach=4.5) == 4.5             # 3 m lanes
    assert turn_zone(80.0, 80.0, square_reach=1.0) == 3.0             # never tighter than a car can follow
    assert math.isclose(turn_zone(10.0, 80.0, square_reach=4.5), 4.5)
