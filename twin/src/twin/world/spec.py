"""What a city is made of, before anything moves: its streets, buildings, stations, drains and signals.

A `WorldSpec` is plain data. The two-block map is one (world/map.py, `two_blocks_world`); a real city
built from open data is another (twin/citygen, loaded from a city package). `scenario.build_simulation`
turns either into a running Simulation, so the engine, the scenarios and the service do not care which.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx

from twin.engine.buildings import Building
from twin.engine.flood import FloodZone
from twin.engine.stations import Station
from twin.engine.street_profile import kerb_offset, sidewalk_width


@dataclass(frozen=True)
class Drain:
    """A storm drain at the low point of a street, with the dip where rain collects and its pump."""
    id: str                       # the flood zone's id, e.g. dip-2-3
    street: tuple[int, int]       # u, v: the dip runs along this street
    centre_s: float               # the low point, metres from u
    half_length_m: float
    dip_depth_m: float
    catchment_m2: float           # the area that drains into it
    pump_id: str


@dataclass(frozen=True)
class ZoneArea:
    """A zone of a generated city: an area every sensor and actuator in it is filed under."""
    id: str                                   # e.g. zone-r02-c03
    name: str
    outline: tuple[tuple[float, float], ...]  # polygon, metres
    exit: bool                                # a road leaves the map from this zone
    adjacent: tuple[str, ...]                 # zones sharing a side with it


# what covers the ground between the streets and buildings, drawn flat by the viewers
GROUND_KINDS = ("water", "park", "wood", "grass", "farmland", "sand", "residential", "commercial", "industrial",
                "institutional", "other")


@dataclass(frozen=True)
class GroundArea:
    kind: str                                  # one of GROUND_KINDS
    outline: tuple[tuple[float, float], ...]   # polygon, metres, without the closing point
    name: str | None = None


@dataclass(frozen=True)
class GeoOrigin:
    """Where the map's x = 0, y = 0 is on Earth, and the projection its metres are in."""
    lat: float
    lon: float
    crs: str                      # e.g. EPSG:32632, the local UTM zone


@dataclass(frozen=True)
class WorldSpec:
    name: str
    graph: nx.MultiDiGraph        # never changed by a simulation: each gets its own copy
    buildings: tuple[Building, ...] = ()
    stations: tuple[Station, ...] = ()
    drains: tuple[Drain, ...] = ()
    signalised_nodes: frozenset[int] | None = None   # None: every junction three streets drive into
    zones: tuple[ZoneArea, ...] = ()   # empty: the two-block map's own zoning (city/zoning.py)
    ground: tuple[GroundArea, ...] = ()   # water, parks and land use under the city; empty: plain ground
    geo: GeoOrigin | None = None
    attribution: str = ""          # whose data the city is made from, shown by the viewers
    meta: dict = field(default_factory=dict, compare=False)   # build parameters and sources, for the record

    def flood_zones(self, graph: nx.MultiDiGraph) -> list[FloodZone]:
        """One dry flood zone per drain, on `graph` (the simulation's copy). Rain is what fills them."""
        zones = []
        for d in self.drains:
            u, v = d.street
            a, b = graph.nodes[u], graph.nodes[v]
            zones.append(FloodZone(
                id=d.id, street=(u, v), ax=a["x"], ay=a["y"], bx=b["x"], by=b["y"], centre_s=d.centre_s,
                half_length_m=d.half_length_m, dip_depth_m=d.dip_depth_m, road_half_width_m=kerb_offset(graph, u, v),
                sidewalk_width_m=sidewalk_width(graph, u, v), catchment_m2=d.catchment_m2, pump_id=d.pump_id))
        return zones
