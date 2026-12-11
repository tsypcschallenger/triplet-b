"""The builder runs the steps in order, reports progress, falls back to OSM, and names the step that failed."""
import pytest

from twin.citygen import builder, package
from twin.citygen.types import Area, RawBuilding, RawPlace, RawPopulation, RawStreets
from twin.world.map import two_blocks_world

WINDOW = ((-20.0, -20.0), (180.0, -20.0), (180.0, 100.0), (-20.0, 100.0))


def _area(*_a, **_k) -> Area:
    return Area(name="Test town", slug="test-town-1km2", origin_lon=10.18, origin_lat=36.8, crs="EPSG:32632",
                window=WINDOW, border=WINDOW, border_kind="box", to_local=lambda lon, lat: (0.0, 0.0),
                to_lonlat=lambda x, y: (10.18, 36.8))


def _steps(**overrides):
    base = two_blocks_world()
    calls = []

    def step(name, result):
        def fn(*args, **kwargs):
            calls.append(name)
            return result(*args) if callable(result) else result
        return fn

    steps = {
        "resolve": step("resolve", _area),
        "streets": step("streets", RawStreets(graph=base.graph)),
        "overture_buildings": step("overture_buildings", [RawBuilding(outline=((0, 0), (5, 0), (5, 5)), source="overture")]),
        "osm_buildings": step("osm_buildings", [RawBuilding(outline=((9, 0), (14, 0), (14, 5)), source="osm")]),
        "osm_places": step("osm_places", [RawPlace(x=10, y=10, category="hospital", source="osm")]),
        "overture_places": step("overture_places", []),
        "ground_fetch": step("ground_fetch", []),
        "ground": step("ground", ()),
        "population": step("population", RawPopulation(total=7886, year=2020, source="GHS-POP R2023A", cells=121)),
        "roads": step("roads", (base.graph, {2, 5})),
        "buildings": step("buildings", list(base.buildings)),
        "kinds": step("kinds", lambda buildings, places, ground: buildings),
        "facilities": step("facilities", (list(base.stations), [RawPlace(x=10, y=10, category="hospital")])),
        "zones": step("zones", ()),
        "drains": step("drains", base.drains),
    }
    steps.update(overrides)
    return steps, calls


def test_a_build_runs_every_step_in_order_and_reports_progress():
    steps, calls = _steps()
    seen = []
    world = builder.build(builder.Request(query="Test town"), progress=lambda step, done: seen.append((step, done)), steps=steps)
    assert calls == ["resolve", "streets", "overture_buildings", "osm_buildings", "osm_places", "overture_places",
                     "ground_fetch", "ground", "population", "roads", "buildings", "kinds", "facilities", "zones", "drains"]
    assert [d for _, d in seen] == sorted(d for _, d in seen)        # progress only goes forward
    assert world.signalised_nodes == frozenset({2, 5}) and len(world.buildings) == 24
    assert world.geo.lat == 36.8 and "Overture" in world.attribution and "OpenStreetMap" in world.attribution
    assert world.meta["slug"] == "test-town-1km2" and world.meta["building_sources"] == ["overture", "osm"]


def test_without_overture_the_city_is_built_from_osm_alone_and_says_so():
    def down(*_):
        raise ConnectionError("no route to host")
    steps, _ = _steps(overture_buildings=down, overture_places=down)
    world = builder.build(builder.Request(query="Test town"), steps=steps)
    assert world.meta["building_sources"] == ["osm"]
    assert "Overture" not in world.attribution
    assert any("Overture buildings unavailable" in n for n in world.meta["notes"])


def test_a_failed_step_is_named():
    def broken(*_):
        raise TimeoutError("Overpass timed out")
    steps, _ = _steps(streets=broken)
    with pytest.raises(builder.BuildError) as err:
        builder.build(builder.Request(query="Test town"), steps=steps)
    assert err.value.step == "streets" and "Overpass timed out" in str(err.value)


def test_build_and_save_writes_a_package_that_loads(tmp_path):
    steps, _ = _steps()
    done = []
    slug = builder.build_and_save(builder.Request(query="Test town"), progress=lambda s, d: done.append(s), steps=steps,
                                  root=tmp_path)
    assert slug == "test-town-1km2" and done[-1] == "done"
    assert package.load(slug, root=tmp_path).name == "Test town"


def test_a_city_whose_data_maps_no_signals_gets_the_engines_default_lights():
    steps, _ = _steps(roads=lambda *a: (two_blocks_world().graph, set()))
    world = builder.build(builder.Request(query="Test town"), steps=steps)
    assert world.signalised_nodes is None
    assert any("traffic signals" in n for n in world.meta["notes"])


def test_the_ground_is_fetched_fitted_and_put_in_the_world():
    from twin.citygen.types import RawGround
    from twin.world.spec import GroundArea
    piece = RawGround(outline=((0, 0), (40, 0), (40, 40), (0, 40)), kind="park")
    seen = {}

    def fit(raw, window):
        seen["raw"], seen["window"] = raw, window
        return [GroundArea(kind="park", outline=piece.outline)]
    steps, _ = _steps(ground_fetch=lambda area: [piece], ground=fit)
    world = builder.build(builder.Request(query="Test town"), steps=steps)
    assert seen["raw"] == [piece] and seen["window"] == WINDOW
    assert [g.kind for g in world.ground] == ["park"]


def test_a_ground_failure_leaves_the_city_without_ground_and_says_so():
    def down(_area):
        raise ConnectionError("no route to host")
    steps, _ = _steps(ground_fetch=down)
    world = builder.build(builder.Request(query="Test town"), steps=steps)
    assert world.ground == () and any("land use and water unavailable" in n for n in world.meta["notes"])


def test_the_residents_of_the_window_are_kept_in_the_world_and_credited():
    steps, _ = _steps()
    world = builder.build(builder.Request(query="Test town"), steps=steps)
    assert world.meta["population"] == {"residents": 7886, "year": 2020, "source": "GHS-POP R2023A"}
    assert "GHS-POP" in world.attribution


def test_a_population_failure_leaves_the_city_without_residents_and_says_so():
    def down(*_):
        raise RuntimeError("no network")
    steps, _ = _steps(population=down)
    world = builder.build(builder.Request(query="Test town"), steps=steps)
    assert world.meta["population"] is None and "GHS-POP" not in world.attribution
    assert any("residents unavailable" in n for n in world.meta["notes"])


def test_the_progress_weights_sum_to_one_and_name_the_ground_step():
    assert abs(sum(w for _, w in builder._WEIGHTS) - 1.0) < 1e-9
    steps, _ = _steps()
    seen = []
    builder.build(builder.Request(query="Test town"), progress=lambda s, d: seen.append(s), steps=steps)
    assert seen.index("places") + 1 == seen.index("ground") and seen.index("ground") + 1 == seen.index("population") and seen.index("population") + 1 == seen.index("roads")
