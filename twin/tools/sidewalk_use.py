"""How pedestrians use the sidewalk: the width they spread over, and how often they overtake.

For every walking pedestrian on a sidewalk segment, each tick:
  mean |offset|   mean distance from the sidewalk centreline (m); single file is about 0
  wide share      share of ticks more than WIDE_M from the centreline
  overtakes       a pedestrian passing another who walks the same segment the same way
                  (their order along it swaps while both are on it)
  min gap         the smallest centre distance between two pedestrians (bodies are 0.6 m)
Usage (from twin/): uv run python -m tools.sidewalk_use [seed ...]
"""
from __future__ import annotations

import math
import sys

from twin.world import scenarios
from twin.world.scenarios import CityParams

WIDE_M = 0.5


def measure(seed: int = 7, seconds: float = 240.0, pedestrians: int = 40) -> dict:
    params = CityParams(cars=10, pedestrians=pedestrians).clean()
    sc = scenarios.build("city", seed, params)
    sim = sc.sim
    offsets: list[float] = []
    order: dict[tuple[str, str, tuple[int, int]], bool] = {}
    overtakes = 0
    min_gap = math.inf
    for _ in range(round(seconds / 0.1)):
        sc.step()
        on_segment: dict[tuple[int, int], list[tuple[str, float]]] = {}
        walkers = [p for p in sim.pedestrians.values() if p.status == "walking" and not p.finished]
        for ped in walkers:
            frame = sim._walkway_frame(ped)
            if frame is None:
                continue
            a, b = ped.route_nodes[ped.edge_index - 1], ped.route_nodes[ped.edge_index]
            if sim.walk.crosswalk_between(a, b) is not None:
                continue
            ax, ay, ux, uy, _, _ = frame
            along = (ped.x - ax) * ux + (ped.y - ay) * uy
            offsets.append(abs(-(ped.x - ax) * uy + (ped.y - ay) * ux))
            on_segment.setdefault((a, b), []).append((ped.id, along))
        for segment, peds in on_segment.items():
            for i, (p, pa) in enumerate(peds):
                for q, qa in peds[i + 1:]:
                    key = (min(p, q), max(p, q), segment)
                    ahead = (pa > qa) if p < q else (qa > pa)
                    if key in order and order[key] != ahead:
                        overtakes += 1
                    order[key] = ahead
        bodies = list(sim.pedestrians.values())
        for i, p in enumerate(bodies):
            for q in bodies[i + 1:]:
                if abs(p.x - q.x) < 1 and abs(p.y - q.y) < 1:
                    min_gap = min(min_gap, math.hypot(p.x - q.x, p.y - q.y))
    return {
        "mean_abs_offset_m": round(sum(offsets) / max(1, len(offsets)), 3),
        "wide_share": round(sum(o > WIDE_M for o in offsets) / max(1, len(offsets)), 3),
        "overtakes": overtakes,
        "min_gap_m": round(min_gap, 3),
    }


if __name__ == "__main__":
    for seed in [int(s) for s in sys.argv[1:]] or [7, 11, 23]:
        print(f"seed {seed}", measure(seed))
