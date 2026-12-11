"""Connection metrics (GET /connection): round trips, reachability and throughput of the links to the partners."""
import asyncio

import httpx
from fastapi.testclient import TestClient

from conftest import ALL_TYPES, load_mock
from twin.city.two_blocks import TwoBlocksCity
from twin.config import Settings
from twin.connection import PULL_SILENCE_S, ConnectionMetrics
from twin.main import create_app

OPERATOR = "op"
H = {"X-Operator-Key": OPERATOR}


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_a_push_link_reports_its_round_trips_over_the_window():
    clock = Clock()
    m = ConnectionMetrics(window_s=60.0, clock=clock)
    g = m.links["guardian"]
    assert g.as_dict(60.0)["reachable"] is None and g.as_dict(60.0)["round_trip_ms"] is None
    for ms in (10.0, 20.0, 30.0, 40.0):
        g.succeeded(ms, count=30)
    out = m.as_dict()["links"]["guardian"]
    assert out["reachable"] is True and out["last_success"]
    assert out["round_trip_ms"] == {"count": 4, "mean": 25.0, "p50": 30.0, "p95": 40.0, "max": 40.0}
    assert out["messages_per_s"] == 2.0          # 120 readings in 60 s
    clock.t += 61.0                              # the window moved on
    out = m.as_dict()["links"]["guardian"]
    assert out["round_trip_ms"] is None and out["messages_per_s"] == 0.0 and out["reachable"] is True


def test_a_failure_makes_a_link_unreachable_until_it_answers_again():
    m = ConnectionMetrics(clock=Clock())
    g = m.links["guardian"]
    g.succeeded(5.0)
    g.failed("ConnectError: down")
    out = g.as_dict(60.0)
    assert out["reachable"] is False and out["last_error"]["error"] == "ConnectError: down" and out["last_success"]
    g.succeeded(6.0)
    assert g.as_dict(60.0)["reachable"] is True


def test_a_refusal_is_an_answer_the_partner_is_reachable():
    m = ConnectionMetrics(clock=Clock())
    t = m.links["brain_timeline"]
    t.failed("HTTP 422: bad event", answered_in_ms=7.0)
    out = t.as_dict(60.0)
    assert out["reachable"] is True and out["last_error"]["error"].startswith("HTTP 422") and out["round_trip_ms"]["count"] == 1


def test_a_pull_link_is_reachable_while_the_brain_keeps_pulling():
    clock = Clock()
    m = ConnectionMetrics(clock=clock)
    pull = m.links["brain_pull"]
    pull.succeeded(count=120)
    out = pull.as_dict(60.0)
    assert out["reachable"] is True and out["round_trip_ms"] is None and out["messages_per_s"] == 2.0
    clock.t += PULL_SILENCE_S + 1
    assert pull.as_dict(60.0)["reachable"] is False


def test_the_twin_counts_the_readings_it_produces():
    clock = Clock()
    m = ConnectionMetrics(window_s=10.0, clock=clock)
    for _ in range(5):
        m.produced(20)
    assert m.as_dict()["readings_per_s"] == 10.0


class Router(httpx.AsyncBaseTransport):
    def __init__(self, apps):
        self.transports = {host: httpx.ASGITransport(app=app) for host, app in apps.items()}

    async def handle_async_request(self, request):
        if request.url.host not in self.transports:
            raise httpx.ConnectError(f"{request.url.host} is down")
        return await self.transports[request.url.host].handle_async_request(request)


def _twin(guardian_host: str = "guardian"):
    settings = Settings(hmac_key="h", brain_api_key="b", operator_key=OPERATOR, live=False,
                        guardian_url=f"http://{guardian_host}:8001", guardian_ingest_url=f"http://{guardian_host}:8001/v1/readings",
                        guardian_extended_types=ALL_TYPES)
    return create_app(settings, TwoBlocksCity("ped-hit"))


def _emit(twin, ticks: int = 3) -> None:
    guardian = load_mock("guardian", "connection_guardian")

    async def run():
        async with httpx.AsyncClient(transport=Router({"guardian": guardian.app})) as client:
            twin.state.emitter.client = client
            for _ in range(ticks):
                await twin.state.emitter.tick()

    asyncio.run(run())


def test_the_api_reports_the_guardian_round_trip_and_the_brains_pulls():
    twin = _twin()
    _emit(twin)
    api = TestClient(twin)
    assert api.get("/readings?cursor=0&limit=50").status_code == 200   # the City Brain pulls
    body = api.get("/connection", headers=H).json()
    g, pull, timeline = body["links"]["guardian"], body["links"]["brain_pull"], body["links"]["brain_timeline"]
    assert g["configured"] and g["reachable"] is True and g["round_trip_ms"]["count"] == 3 and g["messages_per_s"] > 0
    assert pull["reachable"] is True and pull["messages_per_s"] > 0
    assert timeline["configured"] is False and timeline["reachable"] is None
    assert body["readings_per_s"] > 0


def test_the_api_reports_a_guardian_that_cannot_be_reached():
    twin = _twin(guardian_host="nowhere")
    _emit(twin, ticks=1)
    g = TestClient(twin).get("/connection", headers=H).json()["links"]["guardian"]
    assert g["reachable"] is False and "ConnectError" in g["last_error"]["error"] and g["last_success"] is None


def test_the_connection_needs_the_operator_key():
    assert TestClient(_twin()).get("/connection").status_code == 401
