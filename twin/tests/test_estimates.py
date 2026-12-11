"""Forecast and risk: rule-based estimates, labelled, with their method (GET /estimates/forecast, /estimates/risk)."""
import pytest
from fastapi.testclient import TestClient

from twin.city.two_blocks import TwoBlocksCity
from twin.config import Settings
from twin.estimates import LABEL, MIN_POINTS, PROFILE_FILE, RISK_WEIGHTS, CongestionProfile, _line, forecast, risk
from twin.main import create_app
from twin.world.scenario import DT

H = {"X-Operator-Key": "op"}


def _points(scores, first_hour: int = 8) -> list[dict]:
    return [{"congestion_score": s, "city_hour": (first_hour + i) % 24} for i, s in enumerate(scores)]


def test_the_line_fits_a_trend():
    last, slope, spread = _line([0.1, 0.2, 0.3, 0.4])
    assert last == pytest.approx(0.4) and slope == pytest.approx(0.1) and spread == pytest.approx(0.0, abs=1e-12)


def test_no_forecast_without_enough_history():
    out = forecast(_points([0.3] * (MIN_POINTS - 1)), CongestionProfile(), "two blocks")
    assert out["available"] is False and out["forecast"] == [] and out["estimate"] is True and out["label"] == LABEL


def test_a_rising_trend_is_carried_on_and_banded():
    out = forecast(_points([0.1, 0.15, 0.22, 0.3, 0.33, 0.41]), CongestionProfile(), "two blocks")
    assert out["available"] and out["label"] == LABEL and out["method"]
    near, mid, far = out["forecast"]
    assert [f["horizon_h"] for f in out["forecast"]] == [1, 3, 6]
    assert near["congestion_score"] > 0.41 and near["profile"] is None
    for f in out["forecast"]:
        assert 0.0 <= f["low"] <= f["congestion_score"] <= f["high"] <= 1.0
    assert far["high"] - far["low"] >= near["high"] - near["low"]     # less sure further on


def test_far_ahead_the_citys_usual_hour_counts_more_than_the_trend():
    profile = CongestionProfile()
    for _ in range(4):
        profile.add("two blocks", 19, 0.9)                            # this city is busy at 19:00
    out = forecast(_points([0.2] * 6, first_hour=8), profile, "two blocks", horizons_h=(1, 6))
    near, far = out["forecast"]
    assert far["city_hour"] == 19 and far["profile"] == {"mean": 0.9, "points": 4}
    assert far["congestion_score"] > 0.6 and far["trend_weight"] < 0.5
    assert near["congestion_score"] == pytest.approx(0.2)              # 14:00 was never seen: the trend alone


def test_the_profile_is_per_city_wraps_the_day_and_is_saved(tmp_path):
    profile = CongestionProfile(str(tmp_path))
    profile.add("a", 23, 0.4)
    profile.add("a", 23, 0.6)
    assert profile.at("a", 47) == {"mean": pytest.approx(0.5), "std": pytest.approx(0.1), "points": 2}
    assert profile.at("b", 23) is None
    assert CongestionProfile(str(tmp_path)).at("a", 23)["points"] == 2 and (tmp_path / PROFILE_FILE).exists()


def _zone(zone_id, incidents=0, depth=0.0, congestion=None, sensors=0, distrusted=0):
    return {"zone_id": zone_id, "open_incidents": incidents, "flood_depth_m": depth, "congestion": congestion,
            "sensors": sensors, "distrusted": distrusted}


def test_risk_is_the_weighted_sum_of_its_parts_highest_first():
    assert sum(RISK_WEIGHTS.values()) == pytest.approx(1.0)
    out = risk([_zone("quiet"), _zone("busy", incidents=1, depth=0.6, congestion=0.5, sensors=4, distrusted=1)])
    assert out["estimate"] is True and out["label"] == LABEL and out["weights"] == RISK_WEIGHTS
    busy, quiet = out["zones"]
    assert quiet["zone_id"] == "quiet" and quiet["risk"] == 0.0
    assert busy["parts"] == {"incidents": 0.5, "flood": 1.0, "congestion": 0.5, "distrust": 0.25}
    assert busy["risk"] == pytest.approx(0.4 * 0.5 + 0.25 * 1.0 + 0.2 * 0.5 + 0.15 * 0.25, abs=1e-3)


def _run(city, seconds: float) -> None:
    for _ in range(int(seconds / DT)):
        city.step(city.dt)


def test_a_flooded_street_raises_the_risk_of_the_zone_that_hosts_it():
    city = TwoBlocksCity("flood")
    _run(city, 120.0)
    zones = {z["zone_id"]: z for z in city.risk_inputs({})}
    flooded = [z for z in zones.values() if z["flood_depth_m"] > 0.05]
    assert flooded, zones
    assert max(risk(list(zones.values()))["zones"], key=lambda r: r["risk"])["inputs"]["flood_depth_m"] > 0.05


def test_an_open_incident_is_counted_in_its_zone():
    city = TwoBlocksCity("ped-hit")
    _run(city, 70.0)
    assert sum(z["open_incidents"] for z in city.risk_inputs({})) == 1


def test_distrusted_sensors_count_in_their_zone_and_its_drains():
    city = TwoBlocksCity("flood")
    host = city.risk_inputs({})[0]["zone_id"]
    zones = city.risk_inputs({host: (4, 1)})
    assert next(z for z in zones if z["zone_id"] == host)["distrusted"] == 1


def test_the_api_serves_both_estimates_to_the_operator(tmp_path):
    city = TwoBlocksCity("city", seed=7)
    app = create_app(Settings(emit_enabled=False, operator_key="op", log_dir=str(tmp_path)), city)
    for _ in range(int(7 * 60 / city.dt)):        # seven simulated minutes: seven hours of the city clock
        app.state.live.tick()
    api = TestClient(app)
    fc = api.get("/estimates/forecast", headers=H).json()
    assert fc["available"] is True and fc["label"] == LABEL and len(fc["forecast"]) == 3
    points = app.state.live.history.points
    assert [p["city_hour"] for p in points] == list(range(8, 8 + len(points)))   # a point per city hour from 08:00
    assert len(points) >= 6 and fc["from_city_hour"] == points[-1]["city_hour"]
    rk = api.get("/estimates/risk", headers=H).json()
    assert rk["label"] == LABEL and {z["zone_id"] for z in rk["zones"]} == set(city.zoning.area_ids())
    assert api.get("/estimates/forecast").status_code == 401 and api.get("/estimates/risk").status_code == 401
    assert (tmp_path / PROFILE_FILE).exists()
