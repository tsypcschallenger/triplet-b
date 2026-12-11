"""The city picker's API: find a city, build it from open data, list the built ones, and run one.

    POST /cities/search          {"query"} or {"centre": [lon, lat]}: where it is, its border and the detail window
    POST /cities/builds          a build request: 202 and a job (see city_builds.py)
    GET  /cities/builds/{id}     the job: queued | running (step, progress) | done (slug) | failed (step, error)
    GET  /cities                 the built cities (their packages), and the two-block map
    POST /cities/{slug}/load     run that city from now on (a new run); "two-blocks" is the hand-built map

Search, build and load need the operator key: search and build reach the open data services, whose
policies limit how often they are asked, and a load changes what every partner sees.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from fastapi import APIRouter, Header, HTTPException
from fastapi.concurrency import run_in_threadpool

from twin.city_builds import CityBuilds
from twin.citygen import package
from twin.citygen.builder import Request

TWO_BLOCKS = "two-blocks"
SEARCH_INTERVAL_S = 1.0     # Nominatim's usage policy: at most one request a second
WINDOW_KM2 = (0.25, 4.0)


class _Throttle:
    def __init__(self, interval_s: float) -> None:
        self.interval_s = interval_s
        self._last = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            pause = self._last + self.interval_s - time.monotonic()
            if pause > 0:
                time.sleep(pause)
            self._last = time.monotonic()


def _lonlat(value: Any, name: str) -> tuple[float, float] | None:
    if value is None:
        return None
    if (not isinstance(value, (list, tuple)) or len(value) != 2
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)):
        raise HTTPException(422, f"{name} must be [lon, lat]")
    lon, lat = float(value[0]), float(value[1])
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise HTTPException(422, f"{name} is off the globe: lon -180..180, lat -90..90")
    return lon, lat


def parse_request(body: dict) -> Request:
    query = body.get("query")
    if query is not None and (not isinstance(query, str) or not query.strip() or len(query) > 200):
        raise HTTPException(422, "query must be a place name of at most 200 characters")
    centre = _lonlat(body.get("centre"), "centre")
    if query is None and centre is None:
        raise HTTPException(422, "give a query (a place name) or a centre ([lon, lat])")
    window = body.get("window_km2", 1.0)
    if not isinstance(window, (int, float)) or isinstance(window, bool) or not WINDOW_KM2[0] <= window <= WINDOW_KM2[1]:
        raise HTTPException(422, f"window_km2 must be between {WINDOW_KM2[0]} and {WINDOW_KM2[1]}")
    border = body.get("border", "admin" if query else "box")
    if border not in ("admin", "box"):
        raise HTTPException(422, "border must be 'admin' or 'box'")
    box = body.get("box")
    if box is not None:
        if not isinstance(box, (list, tuple)) or len(box) != 4 or not all(isinstance(v, (int, float)) for v in box):
            raise HTTPException(422, "box must be [west, south, east, north] in degrees")
        box = tuple(float(v) for v in box)
    return Request(query=query.strip() if query else None, centre=centre, window_km2=float(window), border=border, box=box)


def _area_summary(area) -> dict[str, Any]:
    def ring(outline) -> list[list[float]]:
        return [[round(c, 6) for c in area.to_lonlat(x, y)] for x, y in outline]

    return {"name": area.name, "slug": area.slug, "centre": [area.origin_lon, area.origin_lat], "crs": area.crs,
            "border_kind": area.border_kind, "border": ring(area.border), "window": ring(area.window)}


def cities_router(builds: CityBuilds, load_world: Callable, require_operator: Callable[[str | None], None],
                  resolve: Callable | None = None) -> APIRouter:
    """`load_world(world)`: runs a WorldSpec from now on (async); `resolve`: area.resolve, swappable in tests."""
    from twin import live_messages  # noqa: PLC0415

    live = live_messages.from_env()   # off unless TWIN_LIVE_MESSAGES=1 and GROQ_API_KEY are set
    router = APIRouter()
    throttle = _Throttle(SEARCH_INTERVAL_S)

    def _resolve(*args, **kwargs):
        if resolve is not None:
            return resolve(*args, **kwargs)
        from twin.citygen.area import resolve as area_resolve  # noqa: PLC0415  (needs the city group)
        return area_resolve(*args, **kwargs)

    @router.post("/cities/search")
    async def search(body: dict, x_operator_key: str | None = Header(default=None)):
        require_operator(x_operator_key)
        req = parse_request(body)

        def run():
            throttle.wait()
            return _resolve(req.query, centre=req.centre, window_km2=req.window_km2, border=req.border, box=req.box)

        try:
            area = await run_in_threadpool(run)
        except ValueError as err:     # not found, or a window too small: the request's fault
            raise HTTPException(404, str(err))
        except Exception as err:      # noqa: BLE001  the geocoder itself failed
            raise HTTPException(502, f"geocoding failed: {err}")
        return _area_summary(area)

    @router.post("/cities/builds", status_code=202)
    async def build(body: dict, x_operator_key: str | None = Header(default=None)):
        require_operator(x_operator_key)
        return builds.submit(parse_request(body))

    @router.get("/cities/builds/{job_id}")
    def build_status(job_id: str):
        job = builds.get(job_id)
        if job is None:
            raise HTTPException(404, f"no build job {job_id!r}")
        return job

    @router.get("/cities")
    def cities():
        from twin.citygen.builder import BUILDER_VERSION  # noqa: PLC0415

        return {"cities": [{"slug": TWO_BLOCKS, "name": "two blocks (hand-built)", "geo": None}] + package.list_packages(),
                "builds": builds.list(), "builder_version": BUILDER_VERSION}

    @router.get("/cities/{slug}/profile")
    def profile(slug: str):
        """The citizen profile of a built city: aggregates only, with its source and date, or the labelled fallback."""
        from twin import profiles  # noqa: PLC0415
        try:
            return profiles.for_city(slug)
        except (FileNotFoundError, package.PackageError):
            raise HTTPException(404, f"no built city {slug!r}")

    @router.get("/cities/{slug}/messages/live")
    async def live_messages_for(slug: str):
        """Free play only: AI-written messages from the city's profile aggregates, labelled; an empty list when off, spent or failed."""
        from twin import profiles  # noqa: PLC0415
        try:
            profile = profiles.for_city(slug)
        except (FileNotFoundError, package.PackageError):
            raise HTTPException(404, f"no built city {slug!r}")
        return await run_in_threadpool(live.messages, slug, profile)

    @router.get("/live-messages/status")
    def live_messages_status(x_operator_key: str | None = Header(default=None)):
        require_operator(x_operator_key)
        return live.status()

    @router.post("/live-messages/kill")
    def live_messages_kill(x_operator_key: str | None = Header(default=None)):
        require_operator(x_operator_key)
        live.kill()
        return live.status()

    @router.post("/live-messages/revive")
    def live_messages_revive(x_operator_key: str | None = Header(default=None)):
        require_operator(x_operator_key)
        live.revive()
        return live.status()

    @router.post("/cities/{slug}/load")
    async def load(slug: str, body: dict | None = None, x_operator_key: str | None = Header(default=None)):
        require_operator(x_operator_key)
        scenario = (body or {}).get("scenario", "city")
        if slug == TWO_BLOCKS:
            from twin.world.map import two_blocks_world  # noqa: PLC0415
            world = two_blocks_world()
        else:
            try:
                world = await run_in_threadpool(package.load, slug)
            except package.PackageError as err:
                raise HTTPException(404, str(err))
        try:
            return await load_world(world, scenario)
        except ValueError as err:      # an unknown scenario, or one with no place in this city
            raise HTTPException(422, str(err))

    return router
