"""Zones of a generated city: polygons from its world spec, and everything the city source files under them."""
from twin.city.engine_city import EngineCity
from twin.city.zoning import PolygonZoning, drain_zone
from twin.world.map import STATIONS, two_blocks_world
from twin.world.spec import WorldSpec, ZoneArea

WEST = ZoneArea(id="zone-r00-c00", name="west", outline=((-20, -20), (80, -20), (80, 100), (-20, 100)), exit=True,
                adjacent=("zone-r00-c01",))
EAST = ZoneArea(id="zone-r00-c01", name="east", outline=((80, -20), (180, -20), (180, 100), (80, 100)), exit=True,
                adjacent=("zone-r00-c00",))


def test_a_point_is_in_the_zone_that_covers_it_and_outside_the_map_in_the_nearest():
    zoning = PolygonZoning((WEST, EAST))
    assert zoning.zone_of(10.0, 10.0) == "zone-r00-c00"
    assert zoning.zone_of(150.0, 10.0) == "zone-r00-c01"
    assert zoning.zone_of(80.0, 10.0) == "zone-r00-c00"       # on the shared side: the first listed
    assert zoning.zone_of(500.0, 10.0) == "zone-r00-c01"      # off the map
    assert zoning.describe("zone-r00-c01")["bounds_m"] == {"x_min": 80.0, "x_max": 180.0, "y_min": -20.0, "y_max": 100.0}
    assert zoning.pole_camera_zones() == ()


def _city() -> EngineCity:
    base = two_blocks_world()
    world = WorldSpec(name="test-grid", graph=base.graph, buildings=base.buildings, stations=tuple(STATIONS),
                      drains=base.drains, zones=(WEST, EAST))
    return EngineCity("city", seed=1, world=world)


def test_the_city_files_every_sensor_under_its_own_zones():
    city = _city()
    areas = {"zone-r00-c00", "zone-r00-c01"}
    drains = {drain_zone(fz.id) for fz in city.sim.flood_zones}
    sensor_zones = {s["zone_id"] for s in city.sensors()}
    assert sensor_zones <= areas | drains
    assert {s["sensor_id"] for s in city.sensors() if s["type"] == "air_quality"} == {"aq-zone-r00-c00", "aq-zone-r00-c01"}
    assert not [s for s in city.sensors() if s["sensor_id"].startswith("cam-zone")]   # no pole cameras


def test_each_drain_hangs_off_the_zone_it_stands_in():
    city = _city()
    zones = {z["zone_id"]: z for z in city.zones()}
    for fz in city.sim.flood_zones:
        host = "zone-r00-c00" if fz.centre_xy[0] <= 80.0 else "zone-r00-c01"
        entry = zones[drain_zone(fz.id)]
        assert entry["adjacent"][0] == host
        assert drain_zone(fz.id) in zones[host]["adjacent"]
    for reading in city.sensor_readings():
        assert reading["zone_id"] in zones


def test_readings_run_on_a_generated_world():
    city = _city()
    for _ in range(20):
        city.step(1.0)
    readings = city.sensor_readings()
    assert {r["type"] for r in readings} >= {"traffic_camera", "air_quality", "rainfall", "water_level"}
