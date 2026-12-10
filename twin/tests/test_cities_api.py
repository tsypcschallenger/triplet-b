"""The city picker's API: search, build in the background, list, and load a built city into the running Twin."""
import time

import pytest
from fastapi.testclient import TestClient

from twin.city.two_blocks import TwoBlocksCity
from twin.city_builds import CityBuilds
from twin.citygen import package
from twin.citygen.types import Area
from twin.config import Settings
from twin.main import create_app
from twin.world.map import two_blocks_world
from twin.world.spec import GeoOrigin, WorldSpec, ZoneArea

OP = {"X-Operator-Key": "op"}
WINDOW = ((-20.0, -20.0), (180.0, -20.0), (180.0, 100.0), (-20.0, 100.0))


def _area(query, **kwargs) -> Area:
    if query == "Nowhere":
        raise ValueError("no place called Nowhere")
    return Area(name=query or "picked", slug="test-town-1km2", origin_lon=10.18, origin_lat=36.8, crs="EPSG:32632",
                window=WINDOW, border=WINDOW, border_kind="box", to_local=lambda lon, lat: (0.0, 0.0),
                to_lonlat=lambda x, y: (10.18 + x / 1e5, 36.8 + y / 1e5))


def _test_town() -> WorldSpec:
    base = two_blocks_world()
    zones = (ZoneArea(id="zone-r00-c00", name="west", outline=((-20, -20), (80, -20), (80, 100), (-20, 100)), exit=True,
                      adjacent=("zone-r00-c01",)),
             ZoneArea(id="zone-r00-c01", name="east", outline=((80, -20), (180, -20), (180, 100), (80, 100)), exit=True,
                      adjacent=("zone-r00-c00",)))
    return WorldSpec(name="Test town", graph=base.graph, buildings=base.buildings, stations=base.stations, drains=base.drains,
                     zones=zones, geo=GeoOrigin(lat=36.8, lon=10.18, crs="EPSG:32632"), attribution="© test data")


def _fake_build(request, progress):
    progress("streets", 0.3)
    if request.query == "Broken town":
        from twin.citygen.builder import BuildError
        raise BuildError("streets", "Overpass timed out")
    package.save(_test_town(), "test-town-1km2")
    return "test-town-1km2"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv(package.CITY_DIR_ENV, str(tmp_path))
    builds = CityBuilds(_fake_build)
    app = create_app(Settings(emit_enabled=False, operator_key="op"), TwoBlocksCity("city", seed=1), builds=builds,
                     resolve=_area)
    yield TestClient(app)
    builds.shutdown()


def _wait(client, job_id):
    for _ in range(200):
        job = client.get(f"/cities/builds/{job_id}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.02)
    raise AssertionError("the build never finished")


def test_search_gives_the_border_and_window_on_the_globe(client):
    r = client.post("/cities/search", json={"query": "Test town"}, headers=OP)
    assert r.status_code == 200
    body = r.json()
    assert body["slug"] == "test-town-1km2" and body["centre"] == [10.18, 36.8]
    assert len(body["window"]) == 4 and all(len(p) == 2 for p in body["window"])
    assert client.post("/cities/search", json={"query": "Nowhere"}, headers=OP).status_code == 404


def test_requests_are_checked_and_need_the_operator_key(client):
    assert client.post("/cities/search", json={"query": "Test town"}).status_code == 401
    assert client.post("/cities/builds", json={"query": "Test town"}).status_code == 401
    assert client.post("/cities/test-town-1km2/load").status_code == 401
    for bad in ({}, {"centre": [200, 0]}, {"query": "x", "window_km2": 50}, {"query": "x", "border": "moon"}):
        assert client.post("/cities/builds", json=bad, headers=OP).status_code == 422


def test_a_build_runs_in_the_background_and_its_city_is_listed(client):
    r = client.post("/cities/builds", json={"query": "Test town"}, headers=OP)
    assert r.status_code == 202
    job = _wait(client, r.json()["id"])
    assert job["status"] == "done" and job["slug"] == "test-town-1km2"
    slugs = [c["slug"] for c in client.get("/cities").json()["cities"]]
    assert slugs == ["two-blocks", "test-town-1km2"]


def test_a_failed_build_names_its_step(client):
    job = _wait(client, client.post("/cities/builds", json={"query": "Broken town"}, headers=OP).json()["id"])
    assert job["status"] == "failed" and job["failed_step"] == "streets" and "Overpass" in job["error"]


def test_loading_a_city_changes_the_map_and_the_zones_and_two_blocks_brings_it_back(client):
    _wait(client, client.post("/cities/builds", json={"query": "Test town"}, headers=OP).json()["id"])
    run_before = client.get("/live/status").json()["run_id"]
    r = client.post("/cities/test-town-1km2/load", headers=OP)
    assert r.status_code == 200 and r.json()["world"] == "Test town" and r.json()["run_id"] == run_before + 1
    m = client.get("/live/map").json()["map"]
    assert m["geo"] == {"lat": 36.8, "lon": 10.18, "crs": "EPSG:32632"} and m["attribution"] == "© test data"
    zone_ids = {z["zone_id"] for z in client.get("/zones").json()["zones"]}
    assert {"zone-r00-c00", "zone-r00-c01"} <= zone_ids and "zone-03" not in zone_ids
    assert client.post("/cities/two-blocks/load", headers=OP).status_code == 200
    assert "geo" not in client.get("/live/map").json()["map"]
    assert "zone-03" in {z["zone_id"] for z in client.get("/zones").json()["zones"]}


def test_an_unknown_city_or_a_scenario_with_no_place_there_is_refused_and_nothing_changes(client):
    assert client.post("/cities/nowhere-1km2/load", headers=OP).status_code == 404
    package.save(WorldSpec(name="no signals", graph=two_blocks_world().graph, stations=two_blocks_world().stations,
                           drains=two_blocks_world().drains, signalised_nodes=frozenset()), "no-signals")
    r = client.post("/cities/no-signals/load", json={"scenario": "ped-hit"}, headers=OP)
    assert r.status_code == 422
    assert client.get("/live/status").json()["world"] == "two-blocks"


def test_the_city_list_says_which_builder_version_is_current(client):
    from twin.citygen.builder import BUILDER_VERSION
    assert client.get("/cities").json()["builder_version"] == BUILDER_VERSION
