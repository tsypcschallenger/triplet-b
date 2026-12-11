import pytest

from twin.world import crowd, scenarios
from twin.world.map import two_blocks_world
from twin.world.scenarios import CityParams
from twin.world.spec import GeoOrigin


def real(meta=None):
    base = two_blocks_world()
    return base.__class__(name="real", graph=base.graph, buildings=base.buildings, stations=base.stations, drains=base.drains,
                          geo=GeoOrigin(lat=36.8, lon=10.18, crs="EPSG:32632"), meta=meta or {})


def test_the_two_block_map_keeps_its_fixed_limits():
    world = two_blocks_world()
    assert crowd.crowd_for(world) is None and crowd.limits(world) == (47, 100)
    assert scenarios.default_params(world) == CityParams()
    with pytest.raises(ValueError, match="between 0 and 47"):
        scenarios.check_crowd(CityParams(cars=48), world)
    with pytest.raises(ValueError, match="between 0 and 100"):
        scenarios.check_crowd(CityParams(pedestrians=101), world)


def test_a_real_city_is_sized_from_its_residents():
    c = crowd.crowd_for(real({"population": {"residents": 6000, "year": 2020, "source": "GHS-POP R2023A"}}))
    assert c is not None and c.residents == 6000
    assert c.pedestrians == 150 and c.residents_per_pedestrian == 40.0   # 6000 residents / 40
    assert 0 < c.cars <= c.max_cars and c.max_pedestrians == crowd.PEDESTRIAN_LIMIT


def test_a_dense_city_is_held_at_what_the_engine_can_run_and_shows_the_ratio():
    c = crowd.crowd_for(real({"population": {"residents": 30000}}))
    assert c.pedestrians == crowd.PEDESTRIAN_LIMIT and c.residents_per_pedestrian == 30000 / crowd.PEDESTRIAN_LIMIT


def test_a_real_city_without_a_population_keeps_the_ordinary_defaults():
    c = crowd.crowd_for(real())
    assert c.residents is None and c.residents_per_pedestrian is None and c.pedestrians == 40


def test_the_most_cars_leave_a_fifth_of_the_spots_free():
    world = real()
    c = crowd.crowd_for(world)
    from twin.engine.parking import build_parking_spots
    bays = sum(len(s.spot_ids) for s in world.stations)
    assert c.max_cars == int((len(build_parking_spots(world.graph)) - bays) * crowd.CAR_SPOT_SHARE_MAX)


def test_a_real_city_takes_more_than_the_fixed_limits():
    world = real()
    scenarios.check_crowd(CityParams(cars=crowd.limits(world)[0], pedestrians=crowd.PEDESTRIAN_LIMIT), world)
    with pytest.raises(ValueError):
        scenarios.check_crowd(CityParams(pedestrians=crowd.PEDESTRIAN_LIMIT + 1), world)
