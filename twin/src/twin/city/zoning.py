"""Zones: which zone_id a point of the city is filed under (docs/data-dictionary.md section 6).

The city source (city/engine_city.py) asks a `Zoning` and never looks at the map's shape itself.
Two zonings:
  TwoBlockZoning  the two-block map's: one zone per block plus one for the streets, exactly as before.
  PolygonZoning   a generated city's: the zone areas of its world spec (a grid over the window), found
                  with a spatial index.
A street drain's water level has a small zone of its own (drain_zone), hosted by an area zone: the streets
zone on two blocks, the area the drain stands in elsewhere.
"""
from __future__ import annotations

from typing import Any, Protocol

import networkx as nx
from shapely import STRtree
from shapely.geometry import Point, Polygon

from twin.engine.street_profile import kerb_offset
from twin.world.spec import ZoneArea


class Zoning(Protocol):
    def area_ids(self) -> list[str]:
        """The area zones, in order (not the drain zones)."""

    def describe(self, zone_id: str) -> dict[str, Any]:
        """An area zone's name, exit flag and bounds_m (x_min, x_max, y_min, y_max)."""

    def adjacent(self, zone_id: str) -> list[str]:
        """The area zones next to an area zone."""

    def zone_of(self, x: float, y: float) -> str:
        """The area zone of a point."""

    def call_zone(self, category: str, x: float, y: float) -> str:
        """The zone the call centre files a call about (x, y) under."""

    def host_zone(self, x: float, y: float) -> str:
        """The area zone a street drain at (x, y) belongs to: its drain zone is next to it, and its rain gauge in it."""

    def pole_camera_zones(self) -> tuple[str, ...]:
        """Zones with a pole camera that watches for smoke only (no road in view)."""


def drain_zone(flood_zone_id: str) -> str:
    """The zone of a street's drain: `dip-2-3` -> `zone-dip-2-3`."""
    return f"zone-{flood_zone_id}"


# ---- the two-block map --------------------------------------------------------------------

# `exit`: a road leaves the map from this zone (the streets ring the two blocks)
TWO_BLOCK_ZONES = {
    "zone-01": {"name": "block A", "exit": False, "bounds_m": {"x_min": 0.0, "x_max": 80.0, "y_min": 0.0, "y_max": 80.0}},
    "zone-02": {"name": "block B", "exit": False, "bounds_m": {"x_min": 80.0, "x_max": 160.0, "y_min": 0.0, "y_max": 80.0}},
    "zone-03": {"name": "streets", "exit": True, "bounds_m": {"x_min": -20.0, "x_max": 180.0, "y_min": -20.0, "y_max": 100.0}},
}
TWO_BLOCK_ADJACENT = {"zone-01": ["zone-02", "zone-03"], "zone-02": ["zone-01", "zone-03"], "zone-03": ["zone-01", "zone-02"]}
STREETS_ZONE = "zone-03"
BLOCK_CAMERA_ZONES = ("zone-01", "zone-02")


class TwoBlockZoning:
    """One zone per block plus one for the streets. A point on the asphalt, or outside the two blocks (the outer
    sidewalks, the stations), is in zone-03; a point on a block's sidewalk or in its buildings is in that block's zone."""
    FLOOD_CALL_STREET_M = 15.0   # a flood call placed this close to a street is about that street

    def __init__(self, graph: nx.MultiDiGraph) -> None:
        self._kerb = kerb_offset(graph, 1, 2)

    def area_ids(self) -> list[str]:
        return list(TWO_BLOCK_ZONES)

    def describe(self, zone_id: str) -> dict[str, Any]:
        return dict(TWO_BLOCK_ZONES[zone_id])

    def adjacent(self, zone_id: str) -> list[str]:
        return list(TWO_BLOCK_ADJACENT[zone_id])

    def zone_of(self, x: float, y: float) -> str:
        k = self._kerb
        on_asphalt = abs(y) <= k or abs(y - 80.0) <= k or abs(x) <= k or abs(x - 80.0) <= k or abs(x - 160.0) <= k
        if on_asphalt or not (0.0 < y < 80.0 and 0.0 < x < 160.0):
            return STREETS_ZONE
        return "zone-01" if x < 80.0 else "zone-02"

    def call_zone(self, category: str, x: float, y: float) -> str:
        """A flood is on a street: a caller on the sidewalk beside it, a few metres off the kerb in the reported place,
        is talking about the street (the Guardian doubts a flood call from a block, which has no water). Anything else
        is filed where it was said."""
        zone = self.zone_of(x, y)
        if category != "flood" or zone == STREETS_ZONE:
            return zone
        near = self._kerb + self.FLOOD_CALL_STREET_M
        if min(abs(y), abs(y - 80.0), abs(x), abs(x - 80.0), abs(x - 160.0)) <= near:
            return STREETS_ZONE
        return zone

    def host_zone(self, x: float, y: float) -> str:
        return STREETS_ZONE   # one cloud over the streets: every gauge in the streets zone

    def pole_camera_zones(self) -> tuple[str, ...]:
        return BLOCK_CAMERA_ZONES


# ---- a generated city ---------------------------------------------------------------------

class PolygonZoning:
    """The zone areas of a generated city (a grid over its window, each cell covering streets and buildings alike).
    A point outside every area (beyond the window's edge) is filed under the nearest one."""

    def __init__(self, areas: tuple[ZoneArea, ...]) -> None:
        if not areas:
            raise ValueError("a polygon zoning needs at least one zone")
        self._areas = {a.id: a for a in areas}
        self._order = [a.id for a in areas]
        self._polygons = [Polygon(a.outline) for a in areas]
        self._tree = STRtree(self._polygons)

    def area_ids(self) -> list[str]:
        return list(self._order)

    def describe(self, zone_id: str) -> dict[str, Any]:
        area = self._areas[zone_id]
        x_min, y_min, x_max, y_max = self._polygons[self._order.index(zone_id)].bounds
        return {"name": area.name, "exit": area.exit,
                "bounds_m": {"x_min": round(x_min, 1), "x_max": round(x_max, 1), "y_min": round(y_min, 1), "y_max": round(y_max, 1)}}

    def adjacent(self, zone_id: str) -> list[str]:
        return list(self._areas[zone_id].adjacent)

    def zone_of(self, x: float, y: float) -> str:
        p = Point(x, y)
        inside = self._tree.query(p, predicate="covers")
        if len(inside):
            return self._order[int(min(inside))]   # on a shared side: the first listed
        return self._order[int(self._tree.nearest(p))]

    def call_zone(self, category: str, x: float, y: float) -> str:
        return self.zone_of(x, y)   # a zone holds its streets too: a flood call is filed where it was said

    def host_zone(self, x: float, y: float) -> str:
        return self.zone_of(x, y)

    def pole_camera_zones(self) -> tuple[str, ...]:
        return ()
