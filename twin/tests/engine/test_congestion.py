"""Congestion: per street segment a camera sees, how full it is times how slow, and the camera's worst segment.
A free road reads low and a jam high, in the engine and on /live/status."""
import pytest
from fastapi.testclient import TestClient

from twin.city.two_blocks import TwoBlocksCity
from twin.config import Settings
from twin.engine import cameras as cams
from twin.main import create_app
from twin.world import scenarios
from twin.world.scenario import DT
from twin.world.scenarios import CityParams

FREE_FLOW = 10.0


def _vehicles(n: int, speed: float, edge=(1, 2), capacity: float = 6.0) -> list[dict]:
    return [{"edge": edge, "speed": speed, "free_flow_ms": FREE_FLOW, "capacity": capacity} for _ in range(n)]


def test_an_empty_view_is_not_congested():
    assert cams.congestion([]) == 0.0


def test_a_full_standing_queue_is_fully_congested():
    assert cams.congestion(_vehicles(6, 0.0)) == 1.0


def test_a_lone_car_waiting_is_barely_congested():
    """A car at a red light is not a jam: one car of the six the segment holds."""
    assert cams.congestion(_vehicles(1, 0.0)) == pytest.approx(1 / 6)


def test_a_full_road_moving_at_free_flow_is_not_congested():
    assert cams.congestion(_vehicles(6, FREE_FLOW)) == 0.0


def test_half_full_at_half_speed_is_a_quarter():
    assert cams.congestion(_vehicles(3, FREE_FLOW / 2)) == pytest.approx(0.25)


def test_the_worst_segment_in_view_counts():
    jam, free = _vehicles(6, 0.0, edge=(1, 2)), _vehicles(1, FREE_FLOW, edge=(2, 3))
    assert cams.congestion(jam + free) == 1.0


def test_capacity_is_the_lanes_over_the_part_of_the_segment_in_view():
    assert cams.segment_capacity(1, 30.0) == pytest.approx(30.0 / cams.VEHICLE_SPACING_M)
    assert cams.segment_capacity(2, 500.0) == pytest.approx(2 * cams.CAMERA_RANGE_M / cams.VEHICLE_SPACING_M)


def _mean_congestion(cars: int, seconds: float = 120.0) -> float:
    sc = scenarios.build("city", seed=7, params=CityParams(cars=cars, pedestrians=0).clean())
    samples = []
    for _ in range(int(seconds / DT)):
        sc.step()
        samples += [cam.congestion for cam in sc.sim.cameras]
    return sum(samples) / len(samples)


def test_a_free_road_reads_low_and_a_jam_high():
    free, busy, jammed = _mean_congestion(1), _mean_congestion(20), _mean_congestion(47)   # 47: as many as the map holds
    assert free < 0.1
    assert jammed > 0.5
    assert free < busy < jammed


def test_live_status_reports_the_traffic():
    city = TwoBlocksCity("city", seed=7, params=CityParams(cars=20, pedestrians=0).clean())
    client = TestClient(create_app(Settings(live=True, emit_enabled=False, brain_api_key="k"), city))
    for _ in range(300):
        city.step(city.dt)
    traffic = client.get("/live/status").json()["traffic"]
    cameras = {cam.id: cam.congestion for cam in city.sim.cameras}
    assert set(traffic["cameras"]) == set(cameras) and cameras
    assert traffic["congestion_score"] == pytest.approx(sum(cameras.values()) / len(cameras), abs=1e-3)
    assert 0.0 <= traffic["congestion_score"] <= 1.0
    assert traffic["cars_on_road"] > 0 and traffic["avg_speed_kmh"] > 0


def test_the_camera_reading_carries_the_cameras_congestion():
    city = TwoBlocksCity("city", seed=7, params=CityParams(cars=20, pedestrians=0).clean())
    for _ in range(300):
        city.step(city.dt)
    readings = {r["sensor_id"]: r["value"] for r in city.sensor_readings() if r["type"] == "traffic_camera"}
    for cam in city.sim.cameras:
        assert readings[cam.id]["congestion_score"] == round(cam.congestion, 2)
