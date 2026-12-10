"""The city source on the two-block map: the engine city (city/engine_city.py) with its default world.

Kept as its own name because the service, the tests and the scenario runs start the two-block city by it.
"""
from __future__ import annotations

from twin.city.engine_city import EngineCity, caller_sensor_id
from twin.city.zoning import drain_zone

__all__ = ["TwoBlocksCity", "caller_sensor_id", "drain_zone"]


class TwoBlocksCity(EngineCity):
    def __init__(self, scenario: str = "city", seed: int | None = None, params=None, decision: str = "random") -> None:
        super().__init__(scenario, seed, params, decision=decision)
