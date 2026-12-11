"""How many cars and pedestrians a city holds, from the people who really live in it.

A real city (one with a geo origin) is sized from its residents: the GHS-POP grid's count for the detail window
(citygen/fetch/population.py). The engine cannot run thousands of people in real time, so each simulated
pedestrian stands for several residents; `residents_per_pedestrian` is that ratio, shown to the user.
The two-block map is not a real place and keeps its fixed limits (world/scenarios.py).

Constants, and where they come from:
  RESIDENTS_PER_PEDESTRIAN  an assumption: one simulated pedestrian per 40 residents, so that a dense centre of
                            about 8000 residents gets 200 walkers and room above.
  PEDESTRIAN_LIMIT          measured on 1 km2 of Tunis after the pedestrian grids (ped_neighbours.py, ped_separation.py,
                            body_avoidance.py): 400 pedestrians with 100 cars take 65 ms a tick and with 200 cars 83 ms,
                            inside the 100 ms budget; 800 take 115 ms. On 0.45 km2 of Tunis with 112 cars (the most its
                            parking bays allow) 500 take a median 24 ms, worst 62 ms, and 600 take 34 ms, worst 65 ms.
                            500 on 1 km2 lies between the 400 and 800 measurements, about 80 ms, and was not measured there.
  CARS_PER_PEDESTRIAN       an assumption (no sourced vehicles-per-person figure is used yet).
  CAR_SPOT_SHARE_*          cars start parked and need a free spot to leave from, so the maximum leaves a fifth free.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from twin.engine.parking import build_parking_spots
from twin.world.spec import WorldSpec

RESIDENTS_PER_PEDESTRIAN = 40
PEDESTRIAN_LIMIT = 500
CARS_PER_PEDESTRIAN = 0.5
CAR_SPOT_SHARE_DEFAULT = 0.4
CAR_SPOT_SHARE_MAX = 0.8
TWO_BLOCK_CARS = 47
TWO_BLOCK_PEDESTRIANS = 100


@dataclass(frozen=True)
class Crowd:
    cars: int                          # the default number of cars
    pedestrians: int                   # the default number of pedestrians
    max_cars: int
    max_pedestrians: int
    residents: int | None = None       # the window's residents, when known
    residents_per_pedestrian: float | None = None

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


def is_real(world: WorldSpec) -> bool:
    return world.geo is not None


def crowd_for(world: WorldSpec) -> Crowd | None:
    """The default and the largest crowd of a real city, or None for the two-block map (it keeps its own limits)."""
    if not is_real(world):
        return None
    spots = len(build_parking_spots(world.graph)) - sum(len(s.spot_ids) for s in world.stations)
    max_cars = max(0, math.floor(spots * CAR_SPOT_SHARE_MAX))
    population = (world.meta or {}).get("population")
    residents = int(population["residents"]) if population and population.get("residents") else None
    if residents:
        pedestrians = min(PEDESTRIAN_LIMIT, max(1, round(residents / RESIDENTS_PER_PEDESTRIAN)))
        cars = min(max_cars, round(pedestrians * CARS_PER_PEDESTRIAN), math.floor(spots * CAR_SPOT_SHARE_DEFAULT))
        return Crowd(cars, pedestrians, max_cars, PEDESTRIAN_LIMIT, residents, round(residents / pedestrians, 1))
    return Crowd(min(20, max_cars), min(40, PEDESTRIAN_LIMIT), max_cars, PEDESTRIAN_LIMIT)


def limits(world: WorldSpec) -> tuple[int, int]:
    """The most cars and the most pedestrians the world takes."""
    crowd = crowd_for(world)
    return (TWO_BLOCK_CARS, TWO_BLOCK_PEDESTRIANS) if crowd is None else (crowd.max_cars, crowd.max_pedestrians)
