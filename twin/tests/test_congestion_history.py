"""The congestion history: one point per simulated minute, a bounded ring, reset on a new run, saved to a file."""
import json

from fastapi.testclient import TestClient

from twin.city.two_blocks import TwoBlocksCity
from twin.config import Settings
from twin.congestion_history import FILE_NAME, CongestionHistory
from twin.main import create_app
from twin.world.scenarios import CityParams


def _feed(history, minutes: int, score=lambda minute: 0.5, run=("a", 1), per_minute: int = 6) -> None:
    """`per_minute` ticks in each simulated minute, then the first tick of the next one closes the last."""
    for minute in range(minutes):
        for i in range(per_minute):
            history.observe(*run, minute * 60.0 + i * 10.0, score(minute))
    history.observe(*run, minutes * 60.0, None)


def test_one_point_per_minute_the_mean_of_its_ticks():
    h = CongestionHistory()
    for i, score in enumerate((0.1, 0.2, 0.3, 0.6)):
        h.observe("a", 1, i * 15.0, score)
    assert h.as_dict()["points"] == []        # the minute is still open
    h.observe("a", 1, 61.0, 0.9)
    (point,) = h.as_dict()["points"]
    assert point["minute"] == 0 and point["sim_time_s"] == 0.0 and point["congestion_score"] == 0.3
    assert point["ts"] and h.as_dict()["since"] == point["ts"]


def test_the_ring_keeps_only_the_last_points():
    h = CongestionHistory(capacity=5)
    _feed(h, 8, score=lambda m: m / 10)
    points = h.as_dict()["points"]
    assert [p["minute"] for p in points] == [3, 4, 5, 6, 7]
    assert h.as_dict()["capacity"] == 5


def test_a_new_run_or_a_new_twin_starts_again():
    h = CongestionHistory()
    _feed(h, 3)
    assert len(h.as_dict()["points"]) == 3
    h.observe("a", 2, 0.0, 0.4)
    assert h.as_dict()["points"] == [] and h.as_dict()["run_id"] == 2
    _feed(h, 2, run=("a", 2))
    h.observe("b", 2, 0.0, 0.4)               # same run number, another Twin process
    assert h.as_dict()["points"] == [] and h.as_dict()["instance"] == "b"


def test_a_tick_without_a_score_records_nothing():
    h = CongestionHistory()
    for i in range(10):
        h.observe("a", 1, i * 10.0, None)
    h.observe("a", 1, 200.0, None)
    assert h.as_dict()["points"] == [] and h.as_dict()["since"] is None


def test_it_is_saved_and_read_back_after_a_restart(tmp_path):
    h = CongestionHistory(str(tmp_path))
    _feed(h, 4, score=lambda m: 0.25)
    saved = json.loads((tmp_path / FILE_NAME).read_text())
    assert len(saved["points"]) == 4 and not list(tmp_path.glob("*.tmp"))
    again = CongestionHistory(str(tmp_path))
    assert again.as_dict() == h.as_dict()
    again.observe("new-process", 1, 0.0, 0.5)    # the new run's first tick replaces it
    assert again.as_dict()["points"] == []


def test_an_unreadable_file_is_ignored(tmp_path):
    (tmp_path / FILE_NAME).write_text("{not json")
    assert CongestionHistory(str(tmp_path)).as_dict()["points"] == []


def test_the_live_clock_records_it_and_the_api_serves_it(tmp_path):
    city = TwoBlocksCity("city", seed=7, params=CityParams(cars=20, pedestrians=0).clean())
    app = create_app(Settings(live=True, emit_enabled=False, brain_api_key="k", log_dir=str(tmp_path)), city)
    runner = app.state.live
    for _ in range(int(130 / city.dt)):       # a little over two simulated minutes
        runner.tick()
    body = TestClient(app).get("/live/congestion").json()
    assert body["run_id"] == city.run_id and body["instance"] == runner.instance and body["interval_s"] == 60.0
    assert [p["minute"] for p in body["points"]] == [0, 1]
    assert all(0.0 <= p["congestion_score"] <= 1.0 for p in body["points"])
    assert (tmp_path / FILE_NAME).exists()
