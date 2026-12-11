"""A driver looks where the car is going: it stops short of a wreck, a stopped car or a person that
its own body would run into along its path. A mixin of Simulation (sim.py), which wires it.

Car-following (IDM) only sees the car ahead in its own lane, and junction boxes only the vehicles
that hold them. Neither sees a wreck left standing in a junction, a car that stopped half way
through a turn, or a person standing at a corner that the turning car's body sweeps over (on a real
street the lanes are 3 m wide and the corner kerb is a metre from the car's flank). Such things used
to be driven into: the first crash, then a second car into the wreck of the first.

The path checked is where the car's body would really go: its own steering rolled forward along the
lane reference (turn curves included), because a car in a corner does not stay on the reference: its
rear swings inside it and its front wide of it, by a metre or more on a narrow street. The reference
alone finds nothing near the corner, so it only decides whether a roll-out is worth doing.
Moving traffic is not checked here: two cars that both brake for each other's body would hold each other for good, and junction boxes already keep
conflicting movements apart. Reckless drivers (scenarios) skip it, as they skip the rules it backs up.
"""
from __future__ import annotations

import copy
import math

from twin.engine.accidents import car_hits_pedestrian
from twin.engine import vehicle_dynamics as vd
from twin.engine.car_collisions import body_corners, overlap_depth
from twin.engine.idm import idm_acceleration
from twin.engine.models import Car
from twin.engine.social_force import BODY_RADIUS_M

SAMPLE_M = 1.0              # the reference is looked along every 2 m of this
MIN_LOOK_M = 6.0            # looking this far ahead even when standing still, so a car does not creep into it
LOOK_BRAKE_MS2 = 4.0        # stopping distance at this braking
STOP_SHORT_M = 1.0          # stops this far from the obstacle's body
STANDING_MS = 0.5           # slower than this counts as standing
PERSON_MARGIN_M = 0.35      # clearance kept from a person's body
ROLL_STEP_M = 0.75          # the roll-out of the car's steering advances this far at a time
ROLL_MIN_SPEED_MS = 1.5     # a standing car is checked as if it set off at this speed
NEAR_PATH_M = 4.5           # only something this close to the lane reference can be touched by a car on it
NEAR_EXTRA_M = 8.0          # obstacles farther than look + this are not considered


class BodyAvoidance:
    def _body_avoidance_accel(self, car) -> float:
        """Braking for the first standing body or person in the car's path; +inf if the path is clear."""
        if not isinstance(car, Car) or car.status != "driving" or not (car.respects_junctions and car.obeys_signals):
            return math.inf
        look = MIN_LOOK_M + car.speed * car.speed / (2.0 * LOOK_BRAKE_MS2)
        bodies = self._standing_bodies_ahead(car, look)
        people = self._people_ahead(car, look) if car.yield_to_pedestrians else []
        if not bodies and not people:
            return math.inf
        distance = self._first_contact(car, look, bodies, people)
        if distance is None:
            return math.inf
        return idm_acceleration(car.speed, 0.0, max(distance - STOP_SHORT_M, 0.01), car.params)

    def _standing_bodies_ahead(self, car, look: float) -> list[list[tuple[float, float]]]:
        """Corners of the wrecks and standing cars near the car, other than those in its own lane (IDM
        already follows them)."""
        route, i = car.route_nodes, car.edge_index
        own = {(route[i], route[i + 1], car.lane)}
        if i + 2 < len(route):
            own.add((route[i + 1], route[i + 2], car.lane))
        out = []
        for other in list(self.cars.values()) + list(self.units.values()):
            if other is car or other.finished or other.speed >= STANDING_MS:
                continue
            if getattr(other, "status", "driving") not in ("driving", "crashed", "cleaning", "on_scene"):
                continue
            if math.hypot(other.x - car.x, other.y - car.y) > look + NEAR_EXTRA_M:
                continue
            if self._in_lanes(other, own):
                continue
            out.append(body_corners(other.x, other.y, other.heading, other.params.length))
        return out

    @staticmethod
    def _in_lanes(vehicle, lanes: set[tuple[int, int, int]]) -> bool:
        r, j = vehicle.route_nodes, vehicle.edge_index
        return (r[j], r[j + 1], vehicle.lane) in lanes

    def _people_ahead(self, car, look: float) -> list[tuple[float, float]]:
        """Where the people near the car stand, except those on a crosswalk (drivers yield to them by
        the crosswalk rules, which also know who may step out)."""
        out = []
        reach = look + NEAR_EXTRA_M
        cx, cy = car.x, car.y
        for ped in self.pedestrians.values():
            # the cheap tests first: most people are far from the car, and the crosswalk lookup is the dear one
            dx = ped.x - cx
            dy = ped.y - cy
            if dx > reach or dx < -reach or dy > reach or dy < -reach:
                continue
            if math.hypot(dx, dy) > reach or ped.status in ("carried", "loaded") or self._on_crosswalk(ped):
                continue
            out.append((ped.x, ped.y))
        return out

    def _first_contact(self, car, look: float, bodies, people) -> float | None:
        """Metres ahead at which the car's body touches a body or a person, rolled out along its steering."""
        limit = min(look, self._distance_to_route_end(car))
        if not self._something_near_path(car, limit, [(c[0][0], c[0][1]) for c in bodies] + people):
            return None
        for d, (x, y, h) in self._rolled_out(car, limit):
            if self._touches(car, x, y, h, bodies, people):
                return d
        return None

    def _something_near_path(self, car, limit: float, points: list[tuple[float, float]]) -> bool:
        """A cheap look along the lane reference: is anything within NEAR_PATH_M of it?"""
        d = 0.0
        while d <= limit:
            x, y, _ = self._reference_ahead(car, d)
            if any(math.hypot(px - x, py - y) <= NEAR_PATH_M for px, py in points):
                return True
            d += 2.0 * SAMPLE_M
        return False

    def _rolled_out(self, car, limit: float):
        """(distance, pose) of the car's front as it would drive on from here with its own steering, at
        its speed (at least ROLL_MIN_SPEED_MS)."""
        ghost = copy.copy(car)   # steers and progresses without touching the real car
        spec = self._spec(car)
        speed = max(car.speed, ROLL_MIN_SPEED_MS)
        pose = (car.x, car.y, car.heading)
        d = 0.0
        while d < limit:
            wanted = self._steering_wish(ghost, pose, speed, spec)
            ghost.steer = vd.limit_steer(wanted, ghost.steer, speed, ROLL_STEP_M / speed, spec)
            pose = vd.advance(pose, ROLL_STEP_M, ghost.steer, spec)
            ghost.x, ghost.y, ghost.heading = pose
            rx, ry, rh = self._reference_ahead(ghost, ROLL_STEP_M)
            along_error = (pose[0] - rx) * math.cos(rh) + (pose[1] - ry) * math.sin(rh)
            ghost.dist_on_edge += ROLL_STEP_M + along_error
            d += ROLL_STEP_M
            yield d, pose

    @staticmethod
    def _touches(car, x: float, y: float, heading: float, bodies, people) -> bool:
        if bodies:
            mine = body_corners(x, y, heading, car.params.length)
            if any(overlap_depth(mine, corners) > 0.0 for corners in bodies):
                return True
        radius = BODY_RADIUS_M + PERSON_MARGIN_M
        return any(car_hits_pedestrian(x, y, heading, car.params.length, px, py, radius) for px, py in people)
