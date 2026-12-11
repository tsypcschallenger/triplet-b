"""The data the city builder passes between its steps.

    area.resolve        -> Area                    where the city is, its border, the window simulated in detail
    fetch.osm / overture -> RawStreets, [RawBuilding], [RawPlace]   open data, in the area's local metres
    roads.fit            -> nx.MultiDiGraph        streets the engine can drive and walk (straight edges, widths)
    buildings.fit        -> [Building]             outlines clear of the streets, facing one
    facilities.place     -> [Station], [RawPlace]  hospitals, police and fire stations in the window, with their bays
    zones.grid           -> [ZoneArea]
    drains.place         -> [Drain]
    fetch.population     -> RawPopulation          residents of the window, from the GHSL population grid
    builder.build        -> WorldSpec, saved as a city package (package.py)

Coordinates: every step after `area` works in local metres, x east and y north, with (0, 0) at the
centre of the detail window (Area.origin). Area.to_local / to_lonlat convert.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import networkx as nx

Point = tuple[float, float]
Outline = tuple[Point, ...]          # a polygon's corners, without the closing point


@dataclass(frozen=True)
class Area:
    name: str                         # what the user asked for, e.g. "Tunis, Tunisia"
    slug: str                         # file-safe id of the city package, e.g. "tunis-tunisia-36.8008-10.1800-1km2"
    origin_lon: float                 # the window's centre: local (0, 0)
    origin_lat: float
    crs: str                          # the projected CRS the local metres come from, e.g. "EPSG:32632"
    window: Outline                   # the detail window, local metres (a square clipped to the border)
    border: Outline                   # the city's border, local metres (administrative or the drawn box)
    border_kind: str                  # "admin" | "box"
    to_local: Callable[[float, float], Point] = field(compare=False, repr=False)    # (lon, lat) -> (x, y)
    to_lonlat: Callable[[float, float], Point] = field(compare=False, repr=False)   # (x, y) -> (lon, lat)


@dataclass
class RawStreets:
    """The drivable streets of the window and a margin around it, as OSMnx gives them, already in local metres.

    graph: nx.MultiDiGraph; nodes have x, y (local metres) and OSM tags they carry; edges have length, highway,
    lanes, oneway, maxspeed, width, name, the OSM tags OSMnx keeps, and `geometry` (a shapely LineString in local
    metres) when the street is curved. signals: the node ids OSM tags highway=traffic_signals (or that sit within
    a few metres of such a node)."""
    graph: nx.MultiDiGraph
    signals: set[int] = field(default_factory=set)


@dataclass(frozen=True)
class RawBuilding:
    outline: Outline                  # local metres
    source: str                       # "overture" | "osm"
    height_m: float | None = None
    floors: int | None = None
    kind: str | None = None           # Overture class / OSM building=* value, e.g. "residential", "hospital"
    name: str | None = None
    source_id: str | None = None      # Overture GERS id or OSM "way/123"
    roof_shape: str | None = None
    roof_color: str | None = None     # "#rrggbb"
    facade_color: str | None = None


@dataclass(frozen=True)
class RawGround:
    """A piece of the ground that is not a street or a building: water, a park, a wood, farmland, an area of one use."""
    outline: Outline                  # local metres
    kind: str                         # one of twin.world.spec.GROUND_KINDS
    name: str | None = None


@dataclass(frozen=True)
class RawPlace:
    """A point of interest: an emergency station, or somewhere people go."""
    x: float
    y: float
    category: str                     # hospital | police_station | fire_station | shop | food | school | park | ...
    name: str | None = None
    source: str = ""                  # "osm" | "overture" | "placed" (put there by facilities.place when the city had none)
    source_id: str | None = None


@dataclass(frozen=True)
class RawPopulation:
    """How many people live in the window, from a population grid."""
    total: float                      # residents in the window, overlap-weighted over the grid cells it touches
    year: int                         # the grid's epoch
    source: str                       # e.g. "GHS-POP R2023A"
    cells: int                        # grid cells that overlap the window


Progress = Callable[[str, float], None]   # (step name, fraction done 0..1)
