"""The Guardian's verdicts counted by sensor type and minute (GET /guardian/stats)."""
from fastapi.testclient import TestClient

from test_connection import H, _emit, _twin
from twin.verdict_stats import BUCKET_S, KEEP_S, VerdictStats


class Clock:
    def __init__(self, t: float = 1_800_000_000.0) -> None:   # on a minute boundary
        self.t = t

    def __call__(self) -> float:
        return self.t


def _verdicts(stats, sensor_type: str, *statuses: str) -> None:
    stats.record("guardian", [{"sensor_type": sensor_type}] * len(statuses), [{"verdict": {"status": s}} for s in statuses])


def test_verdicts_are_counted_by_sensor_type_and_status():
    stats = VerdictStats(clock=Clock())
    _verdicts(stats, "traffic_camera", "trusted", "trusted", "suspicious")
    _verdicts(stats, "emergency_call", "trusted")
    s = stats.summary(3600)
    assert s["by_type"] == {"traffic_camera": {"trusted": 2, "suspicious": 1, "total": 3},
                            "emergency_call": {"trusted": 1, "total": 1}}
    assert s["totals"] == {"trusted": 3, "suspicious": 1, "total": 4}
    assert s["over_time"] == [{"t": "2027-01-15T08:00:00Z", "trusted": 3, "suspicious": 1}]


def test_errors_and_failed_batches_are_not_verdicts():
    stats = VerdictStats(clock=Clock())
    stats.record("guardian", [{"sensor_type": "traffic_camera"}], [{"error": {"error": "schema_invalid"}}])
    stats.record("guardian", [{"sensor_type": "traffic_camera"}], failure="ConnectError")
    assert stats.summary(3600)["totals"] == {"total": 0}


def test_the_window_keeps_only_its_minutes():
    clock = Clock()
    stats = VerdictStats(clock=clock)
    _verdicts(stats, "traffic_camera", "trusted")
    clock.t += 10 * BUCKET_S
    _verdicts(stats, "traffic_camera", "untrusted")
    assert stats.summary(5 * BUCKET_S)["totals"] == {"untrusted": 1, "total": 1}
    assert stats.summary(3600)["totals"] == {"trusted": 1, "untrusted": 1, "total": 2}
    assert len(stats.summary(3600)["over_time"]) == 2      # only minutes with verdicts


def test_it_says_when_it_has_not_recorded_the_whole_window():
    clock = Clock()
    stats = VerdictStats(clock=clock)
    clock.t += 600
    s = stats.summary(3600)
    assert s["covers_window"] is False and s["since"] == "2027-01-15T08:00:00Z"
    clock.t += 3600
    assert stats.summary(3600)["covers_window"] is True


def test_old_minutes_are_dropped():
    clock = Clock()
    stats = VerdictStats(clock=clock)
    _verdicts(stats, "traffic_camera", "trusted")
    clock.t += KEEP_S + 2 * BUCKET_S
    _verdicts(stats, "traffic_camera", "trusted")
    assert len(stats._buckets) == 1


def test_the_api_counts_the_verdicts_of_our_pushes():
    twin = _twin()
    _emit(twin, ticks=2)
    api = TestClient(twin)
    s = api.get("/guardian/stats?window=3600", headers=H).json()
    sent = api.get("/outbox?limit=1000", headers=H).json()["messages"]
    assert s["totals"]["total"] == len(sent) > 0
    assert set(s["by_type"]) == {m["sensor_type"] for m in sent}
    assert api.get("/guardian/stats?window=10", headers=H).status_code == 422
    assert api.get("/guardian/stats").status_code == 401
