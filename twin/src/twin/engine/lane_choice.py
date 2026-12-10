"""Getting into the right lane before a turn. A mixin of Simulation (sim.py), which wires it.

MOBIL changes lanes for speed and knows nothing of the route, so a car could turn right from the
left lane across the right one, and two lanes could reach a street that has fewer lanes side by side.
From LANE_CHOICE_LOOKAHEAD_M before the node, a car that is not in the lane its next turn needs moves
one lane toward it, when the gap in that lane is safe, and stays out of the lanes that lead away.
Lane 0 is the rightmost: a right turn wants it, a left turn the leftmost, and a car going on wants
a lane that continues on the next street (at most as many lanes as it has).
"""
from __future__ import annotations

import math

from twin.engine.idm import idm_acceleration
from twin.engine.mobil import MOBILParams

LANE_CHOICE_LOOKAHEAD_M = 70.0
NO_CHANGE_NEAR_NODE_M = 12.0   # closer than this to the node it is already in the turn
TURN_MIN_DEG = 35.0            # a bend gentler than this is going on
MIN_GAP_AHEAD_M = 4.0           # room in front of it in the lane it moves to
MIN_GAP_BEHIND_M = 3.0          # and behind (bumper to bumper), beyond what the follower's braking needs


class LaneChoice:
    def _preferred_lane(self, car, u: int, v: int, num_lanes: int) -> int | None:
        """The lane the car's next turn needs, or None if any lane will do (or no turn is ahead)."""
        route, i = car.route_nodes, car.edge_index
        if i + 2 >= len(route) or num_lanes < 2:
            return None
        if self.edge_length(u, v) - car.dist_on_edge > LANE_CHOICE_LOOKAHEAD_M:
            return None
        turn = self._turn_degrees(u, v, route[i + 2])
        out_lanes = self.edge_lanes(v, route[i + 2])
        if turn <= -TURN_MIN_DEG:
            return 0
        if turn >= TURN_MIN_DEG:
            return num_lanes - 1
        return min(car.lane, out_lanes - 1) if out_lanes < num_lanes else None

    def _turn_degrees(self, a: int, b: int, c: int) -> float:
        """Signed turn a -> b -> c in degrees: positive to the left, negative to the right."""
        n = self.graph.nodes
        d0 = (n[b]["x"] - n[a]["x"], n[b]["y"] - n[a]["y"])
        d1 = (n[c]["x"] - n[b]["x"], n[c]["y"] - n[b]["y"])
        return math.degrees(math.atan2(d0[0] * d1[1] - d0[1] * d1[0], d0[0] * d1[0] + d0[1] * d1[1]))

    def _move_toward_turn_lane(self, groups, car, u: int, v: int, num_lanes: int) -> bool:
        """One lane toward the one the next turn needs, if it is safe to. True if the car moved."""
        wanted = self._preferred_lane(car, u, v, num_lanes)
        if wanted is None or wanted == car.lane or self.edge_length(u, v) - car.dist_on_edge < NO_CHANGE_NEAR_NODE_M:
            return False
        target = car.lane + (1 if wanted > car.lane else -1)
        if not self._room_in_lane(groups, car, u, v, target):
            return False
        old = groups.get((u, v, car.lane), [])
        if car in old:
            old.remove(car)
        car.lane = target
        car.last_lane_change_time = self._sim_time
        group = groups.setdefault((u, v, target), [])
        group.append(car)
        group.sort(key=lambda c: c.dist_on_edge, reverse=True)
        return True

    def _room_in_lane(self, groups, car, u: int, v: int, lane: int) -> bool:
        """The lane has a gap for the car: room ahead, and the car behind need not brake hard."""
        others = groups.get((u, v, lane), [])
        ahead = [c for c in others if c.dist_on_edge > car.dist_on_edge]
        behind = [c for c in others if c.dist_on_edge <= car.dist_on_edge]
        if ahead:
            lead = ahead[-1]
            if lead.dist_on_edge - car.dist_on_edge - lead.params.length < MIN_GAP_AHEAD_M:
                return False
        if behind:
            follower = behind[0]
            gap = car.dist_on_edge - follower.dist_on_edge - car.params.length
            if gap < MIN_GAP_BEHIND_M:
                return False
            if idm_acceleration(follower.speed, car.speed, gap, follower.params) < -MOBILParams.safe_braking:
                return False
        return True

    def _lane_leads_away(self, car, u: int, v: int, num_lanes: int, target: int) -> bool:
        """Moving to `target` would take the car further from the lane its next turn needs."""
        wanted = self._preferred_lane(car, u, v, num_lanes)
        return wanted is not None and abs(target - wanted) > abs(car.lane - wanted)
