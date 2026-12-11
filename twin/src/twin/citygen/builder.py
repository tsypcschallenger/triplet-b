"""Build a city: run the steps in types.py in order, report progress, and save the result as a city package.

Every step is a plain function, looked up by name in a dict of steps, so a test can swap any of them
(no network in tests).
The fetchers are the only steps that touch the network. Overture is the first source for buildings and OSM
fills in where it has none; when Overture cannot be reached the city is built from OSM alone and the
package says so, since a city with fewer buildings is better than no city.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Callable

from twin.citygen.types import Area, Progress, RawBuilding, RawPlace, RawPopulation
from twin.world.spec import GeoOrigin, WorldSpec

log = logging.getLogger(__name__)

ATTRIBUTION_OSM = "© OpenStreetMap contributors (ODbL)"
ATTRIBUTION_OVERTURE = "Overture Maps Foundation"
ATTRIBUTION_POPULATION = "European Commission, Joint Research Centre (GHS-POP R2023A, CC BY 4.0)"
# Raise it when a build gains something a city built earlier lacks: the picker then rebuilds that city instead of
# reusing it. 1: streets and buildings; 2: building kinds and names, ground cover, street names; 3: residents.
BUILDER_VERSION = 3
MIN_MAPPED_SIGNALS = 2   # fewer in the data and its signals are not mapped: the engine's own rule places them


class BuildError(RuntimeError):
    """A city that could not be built, with the step that failed."""

    def __init__(self, step: str, message: str) -> None:
        super().__init__(f"{step}: {message}")
        self.step = step


@dataclass(frozen=True)
class Request:
    query: str | None = None
    centre: tuple[float, float] | None = None    # lon, lat
    window_km2: float = 1.0
    border: str = "admin"                         # admin | box
    box: tuple[float, float, float, float] | None = None


Steps = dict[str, Callable]


def default_steps() -> Steps:
    # imported here so the service starts (and the two-block map runs) without the city group installed
    from twin.citygen import area, buildings, drains, enrich, facilities, ground, roads, zones  # noqa: PLC0415
    from twin.citygen.fetch import ground as ground_fetch, osm, overture, population  # noqa: PLC0415
    return {
        "resolve": area.resolve, "streets": osm.streets, "osm_buildings": osm.buildings, "osm_places": osm.places,
        "overture_buildings": overture.buildings, "overture_places": overture.places, "ground_fetch": ground_fetch.ground, "ground": ground.fit, "population": population.population,
        "roads": roads.fit,
        "buildings": buildings.fit, "kinds": enrich.infer_kinds, "facilities": facilities.place, "zones": zones.grid, "drains": drains.place,
    }


# the share of the build each step usually takes, for a progress bar that moves evenly
_WEIGHTS = (("area", 0.05), ("streets", 0.22), ("buildings data", 0.22), ("places", 0.06), ("ground", 0.07), ("population", 0.03), ("roads", 0.1),
            ("buildings", 0.1), ("facilities", 0.05), ("zones and drains", 0.05), ("saving", 0.05))


class _Tracker:
    def __init__(self, progress: Progress | None) -> None:
        self.progress = progress or (lambda step, done: None)
        self.done = 0.0
        self.timings: dict[str, float] = {}

    def run(self, step: str, fn: Callable[[], Any]) -> Any:
        weight = dict(_WEIGHTS)[step]
        self.progress(step, round(self.done, 3))
        started = time.monotonic()
        try:
            result = fn()
        except BuildError:
            raise
        except Exception as err:  # noqa: BLE001  every failure of a step is reported as that step's
            log.exception("city build failed at %s", step)
            raise BuildError(step, str(err) or type(err).__name__) from err
        self.timings[step] = round(time.monotonic() - started, 2)
        self.done += weight
        return result


def _buildings_data(steps: Steps, area: Area, notes: list[str]) -> tuple[list[RawBuilding], list[str]]:
    sources = []
    try:
        overture = steps["overture_buildings"](area)
        sources.append("overture")
    except Exception as err:  # noqa: BLE001  Overture down: OSM alone
        log.warning("Overture buildings unavailable, using OSM only: %s", err)
        notes.append(f"Overture buildings unavailable ({type(err).__name__}); built from OSM only")
        overture = []
    osm = steps["osm_buildings"](area)
    sources.append("osm")
    return overture + osm, sources


def _places_data(steps: Steps, area: Area, notes: list[str]) -> list[RawPlace]:
    places = steps["osm_places"](area)
    try:
        places += steps["overture_places"](area)
    except Exception as err:  # noqa: BLE001  places from OSM are enough to run
        log.warning("Overture places unavailable: %s", err)
        notes.append(f"Overture places unavailable ({type(err).__name__})")
    return places


def _ground_data(steps: Steps, area: Area, notes: list[str]) -> tuple:
    """The ground under the city. Parks and water are a nicety, so a failure leaves the city without them and says so."""
    try:
        return tuple(steps["ground"](steps["ground_fetch"](area), area.window))
    except Exception as err:  # noqa: BLE001  a city on flat ground is better than no city
        log.warning("ground unavailable: %s", err)
        notes.append(f"land use and water unavailable ({type(err).__name__}: {err})")
        return ()


def _population_data(steps: Steps, area: Area, notes: list[str]) -> RawPopulation | None:
    """The residents of the window. A nicety like the ground: without it the city has no real population and says so."""
    try:
        return steps["population"](area)
    except Exception as err:  # noqa: BLE001  a city with no population figure is better than no city
        log.warning("population unavailable: %s", err)
        notes.append(f"residents unavailable ({type(err).__name__}: {err})")
        return None


def build(request: Request, progress: Progress | None = None, steps: Steps | None = None) -> WorldSpec:
    """Build the city a request names. Raises BuildError naming the step that failed."""
    steps = steps or default_steps()
    track = _Tracker(progress)
    notes: list[str] = []
    area: Area = track.run("area", lambda: steps["resolve"](request.query, centre=request.centre,
                                                         window_km2=request.window_km2, border=request.border, box=request.box))
    raw_streets = track.run("streets", lambda: steps["streets"](area))
    raw_buildings, sources = track.run("buildings data", lambda: _buildings_data(steps, area, notes))
    raw_places = track.run("places", lambda: _places_data(steps, area, notes))
    ground = track.run("ground", lambda: _ground_data(steps, area, notes))
    residents = track.run("population", lambda: _population_data(steps, area, notes))
    graph, signals = track.run("roads", lambda: steps["roads"](raw_streets, area.window, [b.outline for b in raw_buildings]))
    if graph.number_of_edges() == 0:
        raise BuildError("roads", "no drivable streets in this window")
    buildings = track.run("buildings", lambda: steps["kinds"](steps["buildings"](raw_buildings, graph, area.window), raw_places, ground))
    stations, places = track.run("facilities", lambda: steps["facilities"](graph, buildings, raw_places, area.window))
    zones, drains = track.run("zones and drains", lambda: _zones_and_drains(steps, area, graph))
    if len(signals) < MIN_MAPPED_SIGNALS:
        notes.append(f"OpenStreetMap maps {len(signals)} traffic signals here: lights are at every junction of three or more streets instead")
        signals = None
    attribution = ATTRIBUTION_OSM + (", " + ATTRIBUTION_OVERTURE if "overture" in sources else "")
    if residents:
        attribution += ", " + ATTRIBUTION_POPULATION
    world = WorldSpec(
        name=area.name, graph=graph, buildings=tuple(buildings), stations=tuple(stations), drains=tuple(drains),
        signalised_nodes=None if signals is None else frozenset(signals), zones=tuple(zones), ground=ground,
        geo=GeoOrigin(lat=area.origin_lat, lon=area.origin_lon, crs=area.crs), attribution=attribution,
        meta={"builder_version": BUILDER_VERSION, "slug": area.slug, "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
              "request": {"query": request.query, "centre": request.centre, "window_km2": request.window_km2,
                          "border": request.border, "box": request.box},
              "population": None if residents is None else {"residents": residents.total, "year": residents.year, "source": residents.source},
              "border_kind": area.border_kind, "building_sources": sources, "notes": notes,
              "places": [{"x": round(p.x, 1), "y": round(p.y, 1), "category": p.category, "name": p.name,
                          "source": p.source} for p in places],
              "timings_s": track.timings})
    return world


def _zones_and_drains(steps: Steps, area: Area, graph) -> tuple[tuple, tuple]:
    zones = steps["zones"](area.window, graph)
    return zones, steps["drains"](graph, zones)


def build_and_save(request: Request, progress: Progress | None = None, steps: Steps | None = None, root=None) -> str:
    """Build a city and save it as a package; returns its slug."""
    from twin.citygen import package  # noqa: PLC0415

    world = build(request, progress, steps)
    slug = world.meta["slug"]
    tracker = _Tracker(progress)
    tracker.done = 1.0 - dict(_WEIGHTS)["saving"]
    tracker.run("saving", lambda: package.save(world, slug, root=root))
    if progress:
        progress("done", 1.0)
    return slug
