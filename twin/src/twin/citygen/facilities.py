"""Emergency stations of a generated city: the real ones from the open data, and the missing kinds placed.

    place(graph, buildings, places, window=None) -> ([Station], [RawPlace placed])

A station is a bay in front of a building, reserved for its vehicle (engine/stations.py). A real hospital,
police or fire station gets the free parking bay nearest to it. The engine needs every kind at least once
(an ambulance, a police car and a fire truck to dispatch), so a city whose data lacks one gets it placed
where it serves the most floor area within a response radius (greedy maximal coverage), in front of a
building on a street with a free bay. Every placed station is also returned as a RawPlace with source
"placed", so the build record says it was invented.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import networkx as nx
import numpy as np
from shapely import STRtree
from shapely.geometry import Point, Polygon

from twin.citygen.types import Outline, RawPlace
from twin.engine.buildings import Building
from twin.engine.parking import ParkingSpot, build_parking_spots, spot_world_xy
from twin.engine.stations import STATION_UNIT, Station

KINDS = tuple(STATION_UNIT)                   # hospital, police_station, fire_station: in this order
DUPLICATE_M = 150.0                           # two places of one kind this close are one station mapped twice
COVER_RADIUS_M = 500.0                        # a placed station serves the floor area within this distance
MAX_BAY_M = 200.0                             # a real station with no free bay this close cannot have one
FLOOR_M = 3.2
KIND_LABEL = {"hospital": "Hospital", "police_station": "Police station", "fire_station": "Fire station"}


@dataclass(frozen=True)
class _Bay:
    spot: ParkingSpot
    x: float
    y: float


def place(graph: nx.MultiDiGraph, buildings: list[Building], places: list[RawPlace],
          window: Outline | None = None) -> tuple[list[Station], list[RawPlace]]:
    """The stations of the city: the real ones of `places` (inside `window` when given), then one of every kind
    still missing, placed. Returns the stations (ids by kind, numbered from the south) and the places put there."""
    bays = _bays(graph)
    taken: set[str] = set()
    sites: list[tuple[str, RawPlace, _Bay]] = []
    for kind, place_ in real_stations(places, window):
        bay = _nearest_free(bays, taken, place_.x, place_.y, MAX_BAY_M)
        if bay is not None:
            taken.add(bay.spot.id)
            sites.append((kind, place_, bay))
    placed: list[RawPlace] = []
    used_buildings = {_nearest_building(buildings, p.x, p.y) for _, p, _ in sites} - {None}
    for kind in KINDS:
        if any(k == kind for k, _, _ in sites):
            continue
        site = coverage_site(graph, buildings, bays, taken, used_buildings)
        if site is None:
            continue
        building, bay = site
        taken.add(bay.spot.id)
        used_buildings.add(building.id)
        new = RawPlace(x=building.front[0], y=building.front[1], category=kind, source="placed", source_id=building.id)
        placed.append(new)
        sites.append((kind, new, bay))
    return _stations(sites), placed


# ---- the real stations --------------------------------------------------------------------------------

def real_stations(places: list[RawPlace], window: Outline | None = None) -> list[tuple[str, RawPlace]]:
    """The places that are stations, inside the window, one per station: of places of one kind closer than
    DUPLICATE_M (the same station as a point and as a building, or in both sources), the named one is kept,
    then the one listed first."""
    area = Polygon(window) if window else None
    found = [p for p in places if p.category in STATION_UNIT and (area is None or area.covers(Point(p.x, p.y)))]
    found.sort(key=lambda p: (p.name is None, p.source != "osm", p.source_id or "", p.y, p.x))
    kept: list[RawPlace] = []
    for p in found:
        if not any(k.category == p.category and math.hypot(k.x - p.x, k.y - p.y) < DUPLICATE_M for k in kept):
            kept.append(p)
    return [(p.category, p) for p in kept]


# ---- bays --------------------------------------------------------------------------------------------

def _bays(graph: nx.MultiDiGraph) -> list[_Bay]:
    """Every parking spot the engine will make (same ids), with where it is."""
    out = []
    for spot in build_parking_spots(graph).values():
        x, y, _ = spot_world_xy(graph, spot, 0.0)
        out.append(_Bay(spot, x, y))
    return out


def _nearest_free(bays: list[_Bay], taken: set[str], x: float, y: float, max_m: float = math.inf) -> _Bay | None:
    best = None
    for bay in bays:
        if bay.spot.id in taken:
            continue
        d = math.hypot(bay.x - x, bay.y - y)
        if d <= max_m and (best is None or (d, bay.spot.id) < best[0]):
            best = ((d, bay.spot.id), bay)
    return best[1] if best else None


def _nearest_building(buildings: list[Building], x: float, y: float) -> str | None:
    if not buildings:
        return None
    return min(buildings, key=lambda b: (math.hypot(b.x - x, b.y - y), b.id)).id


# ---- placing a missing kind ------------------------------------------------------------------------------

def floor_area(b: Building) -> float:
    """Footprint area x floors: how many people a building holds, roughly."""
    return b.polygon.area * max(1.0, b.height / FLOOR_M)


def coverage_site(graph: nx.MultiDiGraph, buildings: list[Building], bays: list[_Bay], taken: set[str],
                  used: set[str]) -> tuple[Building, _Bay] | None:
    """The building front, on a street with a free bay and not already a station, with the most floor area within
    COVER_RADIUS_M; the bay is the free one nearest that front. With nothing to serve yet (each kind is placed once,
    so nothing is covered), greedy maximal coverage is the single best site."""
    free_streets = {(min(b.spot.edge), max(b.spot.edge)) for b in bays if b.spot.id not in taken}
    candidates = sorted((b for b in buildings if b.street in free_streets and b.id not in used), key=lambda b: b.id)
    if not candidates:
        return None
    demand = np.array([floor_area(b) for b in buildings])
    tree = STRtree([Point(b.x, b.y) for b in buildings])
    cand_idx, demand_idx = tree.query([Point(*c.front) for c in candidates], predicate="dwithin", distance=COVER_RADIUS_M)
    served = np.bincount(cand_idx, weights=demand[demand_idx], minlength=len(candidates))
    best = max(range(len(candidates)), key=lambda i: round(float(served[i]), 3))   # max keeps the first (lowest id) of equals
    building = candidates[best]
    street_bays = [b for b in bays if b.spot.id not in taken and (min(b.spot.edge), max(b.spot.edge)) == building.street]
    bay = min(street_bays, key=lambda b: (math.hypot(b.x - building.front[0], b.y - building.front[1]), b.spot.id))
    return building, bay


# ---- the stations --------------------------------------------------------------------------------------

def station_id(kind: str, n: int) -> str:
    """`hospital-1`, `police-station-1`, `fire-station-1`: readable, and already in the form the service's actuator
    ids use (city/base.station_actuator_id turns it into `dispatch-police-station-1`)."""
    return f"{kind.replace('_', '-')}-{n}"


def _stations(sites: list[tuple[str, RawPlace, _Bay]]) -> list[Station]:
    out = []
    for kind in KINDS:
        mine = sorted((s for s in sites if s[0] == kind), key=lambda s: (round(s[2].y, 1), round(s[2].x, 1), s[2].spot.id))
        for n, (_, p, bay) in enumerate(mine, start=1):
            label = p.name or f"{KIND_LABEL[kind]} {n}"
            out.append(Station(id=station_id(kind, n), kind=kind, label=label, spot_ids=(bay.spot.id,)))
    return out
