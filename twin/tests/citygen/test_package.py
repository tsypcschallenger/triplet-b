"""A city package saves a world and loads the same world back, which then runs the same."""
import json

import pytest

from twin.citygen import package
from twin.world import scenarios
from twin.world.map import two_blocks_world
from twin.world.scenario import DT
from twin.world.spec import GeoOrigin, WorldSpec, ZoneArea


def _world() -> WorldSpec:
    base = two_blocks_world()
    zone = ZoneArea(id="zone-r00-c00", name="all", outline=((-20, -20), (180, -20), (180, 100), (-20, 100)), exit=True,
                    adjacent=())
    return WorldSpec(name="saved", graph=base.graph, buildings=base.buildings, stations=base.stations, drains=base.drains,
                     signalised_nodes=frozenset({2, 5}), zones=(zone,), geo=GeoOrigin(lat=36.8, lon=10.18, crs="EPSG:32632"),
                     attribution="test data", meta={"window_km2": 1.0})


def test_a_saved_world_loads_back_the_same(tmp_path):
    world = _world()
    package.save(world, "saved-city", root=tmp_path)
    back = package.load("saved-city", root=tmp_path)
    for field in ("name", "buildings", "stations", "drains", "signalised_nodes", "zones", "geo", "attribution"):
        assert getattr(back, field) == getattr(world, field), field
    assert sorted(back.graph.nodes(data=True)) == sorted(world.graph.nodes(data=True))
    assert sorted(back.graph.edges(keys=True, data=True)) == sorted(world.graph.edges(keys=True, data=True))
    assert back.meta == world.meta


def test_a_reloaded_world_runs_exactly_like_the_original(tmp_path):
    world = _world()
    package.save(world, "saved-city", root=tmp_path)
    runs = []
    for w in (world, package.load("saved-city", root=tmp_path)):
        sc = scenarios.build("city", seed=2, world=w)
        for _ in range(int(30 / DT)):
            sc.step()
        runs.append(sorted((c.id, round(c.x, 6), round(c.y, 6)) for c in sc.sim.cars.values()))
    assert runs[0] == runs[1]


def test_the_list_shows_only_finished_packages(tmp_path):
    package.save(_world(), "done-city", root=tmp_path)
    (tmp_path / "half-built").mkdir()
    (tmp_path / "half-built" / package.WORLD_FILE).write_text("{}")
    listed = package.list_packages(root=tmp_path)
    assert [m["slug"] for m in listed] == ["done-city"]
    assert listed[0]["counts"]["buildings"] == 24 and listed[0]["attribution"] == "test data"


def test_bad_slugs_and_other_formats_are_refused(tmp_path):
    for slug in ("../etc", "A-City", "", "a/b"):
        with pytest.raises(package.PackageError):
            package.check_slug(slug)
    package.save(_world(), "old-city", root=tmp_path)
    path = tmp_path / "old-city" / package.WORLD_FILE
    data = json.loads(path.read_text())
    data["format"] = 0
    path.write_text(json.dumps(data))
    with pytest.raises(package.PackageError, match="format"):
        package.load("old-city", root=tmp_path)
    with pytest.raises(package.PackageError, match="no city package"):
        package.load("missing", root=tmp_path)


def test_what_a_building_is_and_the_ground_under_the_city_survive_saving(tmp_path):
    import dataclasses

    from twin.engine.buildings import Building
    from twin.world.spec import GroundArea
    world = _world()
    first = world.buildings[0]
    detailed = dataclasses.replace(first, kind="medical", name="Clinic", height_source="data", roof_shape="gabled",
                                   roof_colour="#aa3322", facade_colour="#ddd5c0")
    world = dataclasses.replace(world, buildings=(detailed, *world.buildings[1:]),
                                ground=(GroundArea(kind="park", outline=((0, 0), (10, 0), (10, 10)), name="Belvedere"),))
    package.save(world, "detailed", root=tmp_path)
    back = package.load("detailed", root=tmp_path)
    assert back.buildings[0] == detailed and isinstance(back.buildings[0], Building)
    assert back.buildings[1].kind is None
    assert back.ground == world.ground
    assert "kind" not in back.buildings[1].as_dict()      # an unknown stays out of the payload
    assert back.buildings[0].as_dict()["roof_colour"] == "#aa3322"


def test_a_package_saved_before_ground_existed_still_loads(tmp_path):
    package.save(_world(), "old", root=tmp_path)
    path = tmp_path / "old" / package.WORLD_FILE
    data = json.loads(path.read_text())
    del data["ground"]
    path.write_text(json.dumps(data))
    assert package.load("old", root=tmp_path).ground == ()
