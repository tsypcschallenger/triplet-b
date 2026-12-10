"""Sanity stats next to check_rules.py: are people and cars still getting places?
The rules could all pass in a frozen city; this shows crossings, waits and trips.
Usage (from twin/): uv run python -m tools.liveness
From Python, on any world: measure(world=..., seconds=60.0, cars=3, pedestrians=6)
"""
from __future__ import annotations

from twin.world.scenario import build_simulation, step
from twin.world.spec import WorldSpec

CONFIGS = (
    ("spike 5/5 + 1 distracted", {"cars": 5, "pedestrians": 5, "runners": 2, "distracted": 1}),
    ("dense 15/25", {"cars": 15, "pedestrians": 25, "runners": 5}),
    ("dense 15/25 + 5 distracted", {"cars": 15, "pedestrians": 25, "runners": 5, "distracted": 5}),
)


class _Liveness:
    """Counts crossings, trips, waits and car speeds tick by tick."""

    def __init__(self, sim) -> None:
        self.sim = sim
        self.crossings = self.ped_trips = self.car_trips = 0
        self.wait_start: dict[str, float] = {}
        self.waits: list[float] = []
        self.car_speed: list[float] = []
        self.prev_status: dict[str, str] = {}
        self.on_cw: dict[str, str | None] = {}

    def tick(self) -> None:
        t = self.sim._sim_time
        for p in self.sim.pedestrians.values():
            self._pedestrian(p, t)
        for c in self.sim.cars.values():
            if self.prev_status.get(c.id) == "driving" and c.status in ("parking", "parked", "unparked"):
                self.car_trips += 1
            if c.status == "driving":
                self.car_speed.append(c.speed)
            self.prev_status[c.id] = c.status

    def _pedestrian(self, p, t: float) -> None:
        s = p.status
        if s == "waiting" and p.id not in self.wait_start:
            self.wait_start[p.id] = t
        if s != "waiting" and p.id in self.wait_start:
            self.waits.append(t - self.wait_start.pop(p.id))
        if self.prev_status.get(p.id) == "walking" and s == "arrived":
            self.ped_trips += 1
        cw = None
        if p.edge_index > 0 and s == "walking":
            cw = self.sim.walk.crosswalk_between(p.route_nodes[p.edge_index - 1], p.route_nodes[p.edge_index])
        if cw and self.on_cw.get(p.id) != cw.id:
            self.crossings += 1
        self.on_cw[p.id] = cw.id if cw else None
        self.prev_status[p.id] = s

    def result(self) -> dict:
        sim, still = self.sim, list(self.wait_start.values())
        return {
            "crossings": self.crossings, "ped_trips": self.ped_trips, "car_trips": self.car_trips,
            "mean_car_speed_ms": sum(self.car_speed) / max(len(self.car_speed), 1),
            "waits": len(self.waits), "mean_wait_s": sum(self.waits) / max(len(self.waits), 1),
            "max_wait_s": max(self.waits, default=0), "still_waiting": len(still),
            "longest_still_waiting_s": sim._sim_time - min(still, default=sim._sim_time),
            "accidents": len(sim.accidents), "cars_left": len(sim.cars), "peds_left": len(sim.pedestrians),
        }


def measure(seconds: float = 300, world: WorldSpec | None = None, **kw) -> dict:
    """Liveness of one run of build_simulation(**kw) on `world` (the two-block map by default)."""
    sim = build_simulation(world=world, **kw)
    live = _Liveness(sim)
    for _ in range(int(seconds / 0.1)):
        step(sim)
        live.tick()
    return live.result()


def describe(label: str, r: dict) -> str:
    return (f"{label}: crossings {r['crossings']}, ped trips {r['ped_trips']}, car trips {r['car_trips']}, "
            f"mean car speed {r['mean_car_speed_ms']:.1f} m/s, "
            f"waits n={r['waits']} mean {r['mean_wait_s']:.1f}s max {r['max_wait_s']:.1f}s, "
            f"still waiting {r['still_waiting']} (longest {r['longest_still_waiting_s']:.0f}s), "
            f"accidents {r['accidents']}, cars left {r['cars_left']}, peds left {r['peds_left']}")


def run(label: str, seconds: float = 300, world: WorldSpec | None = None, **kw) -> None:
    print(describe(label, measure(seconds, world=world, **kw)))


def main(world: WorldSpec | None = None) -> None:
    for label, kw in CONFIGS:
        run(label, world=world, **kw)


if __name__ == "__main__":
    main()
