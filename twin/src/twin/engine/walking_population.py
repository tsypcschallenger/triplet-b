"""Who walks how: each pedestrian's own walking speed and preferred side of the walkway.

Speeds: Weidmann's free walking speed of adults, normal with mean 1.34 m/s and standard
deviation 0.26 m/s (U. Weidmann, Transporttechnik der Fussgaenger, 1993), cut to
0.8 to 1.9 m/s. A crowd of equal 1.4 m/s walkers moves in lock step and never overtakes.

Lanes: a preferred lateral position, as a fraction of the free half width of the walkway
(positive = right of the walking direction), with a slight keep-right bias. With every
goal on the centreline people walk in single file; with their own lane they use the
whole sidewalk, and faster walkers pass slower ones on the side.

Draws come from the simulation's own population generator, so they do not change what
the traffic of a seed does.
"""
from __future__ import annotations

import random

WEIDMANN_MEAN_MS = 1.34
WEIDMANN_SD_MS = 0.26
MIN_WALK_MS = 0.8
MAX_WALK_MS = 1.9

LANE_MEAN = 0.2       # fraction of the free half width: a slight keep-right
LANE_SD = 0.3
LANE_LIMIT = 0.6      # stays inside the soft edge of the walkway (social_force._edge_repulsion)


def draw_walking_speed(rng: random.Random) -> float:
    """A free walking speed in m/s, from the truncated normal (resampled, then clamped)."""
    for _ in range(20):
        speed = rng.gauss(WEIDMANN_MEAN_MS, WEIDMANN_SD_MS)
        if MIN_WALK_MS <= speed <= MAX_WALK_MS:
            return speed
    return min(MAX_WALK_MS, max(MIN_WALK_MS, WEIDMANN_MEAN_MS))


def draw_lane(rng: random.Random) -> float:
    """A preferred lateral position, as a fraction of the free half width, in [-0.6, 0.6]."""
    return clamp_lane(rng.gauss(LANE_MEAN, LANE_SD))


def clamp_lane(lane: float) -> float:
    return max(-LANE_LIMIT, min(LANE_LIMIT, lane))


def lane_goal(
    node_xy: tuple[float, float], from_xy: tuple[float, float], lane: float, free_half_width: float
) -> tuple[float, float]:
    """The point a pedestrian aims for on the way from `from_xy` to `node_xy`: the node, moved to
    their lane (right of the walking direction for a positive lane)."""
    dx, dy = node_xy[0] - from_xy[0], node_xy[1] - from_xy[1]
    length = (dx * dx + dy * dy) ** 0.5
    if length < 1e-6 or lane == 0.0:
        return node_xy
    ux, uy = dx / length, dy / length
    offset = lane * free_half_width
    return node_xy[0] + uy * offset, node_xy[1] - ux * offset  # (uy, -ux) points to the right
