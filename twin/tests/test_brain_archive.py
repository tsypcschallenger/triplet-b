"""The City Brain's decisions kept by the Twin past the Brain's own cap (GET /brain/decisions)."""
import asyncio

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from twin.city.two_blocks import TwoBlocksCity
from twin.config import Settings
from twin.main import create_app
from twin.partners.brain_archive import BrainArchive

H = {"X-Operator-Key": "op"}


def _event(ts: str, kind: str = "response_plan_updated", **data) -> dict:
    return {"ts": ts, "kind": kind, "message": f"{kind} at {ts}", "data": data}


def test_only_decisions_are_kept_each_once_oldest_first():
    archive = BrainArchive("http://brain")
    batch = [_event("2026-12-11T10:00:02Z", decision_id="p2-a"), _event("2026-12-11T10:00:01Z", "incident_candidate"),
             _event("2026-12-11T10:00:03Z", "twin_connected"), _event("2026-12-11T10:00:04Z", "guardian_healthy")]
    assert archive.take(batch) == 2
    assert archive.take(batch) == 0                       # the next poll answers the same events
    kept = archive.page()["decisions"]
    assert [e["kind"] for e in kept] == ["incident_candidate", "response_plan_updated"]
    assert kept[1]["data"] == {"decision_id": "p2-a"}


def test_two_decisions_at_the_same_time_are_both_kept():
    archive = BrainArchive("http://brain")
    archive.take([_event("2026-12-11T10:00:00Z", decision_id="a"), _event("2026-12-11T10:00:00Z", decision_id="b")])
    assert archive.page()["kept"] == 2


def test_it_outlives_the_brains_own_window():
    """The Brain answers only its latest events; what scrolled out of them stays here."""
    archive = BrainArchive("http://brain")
    archive.take([_event(f"2026-12-11T10:00:{s:02d}Z", n=s) for s in range(0, 10)])
    archive.take([_event(f"2026-12-11T10:00:{s:02d}Z", n=s) for s in range(5, 15)])
    assert [e["data"]["n"] for e in archive.page(limit=100)["decisions"]] == list(range(15))


def test_it_is_bounded_and_says_how_many_it_let_go():
    archive = BrainArchive("http://brain", capacity=3)
    archive.take([_event(f"2026-12-11T10:00:{s:02d}Z", n=s) for s in range(5)])
    page = archive.page()
    assert [e["data"]["n"] for e in page["decisions"]] == [2, 3, 4] and page["dropped"] == 2
    archive.take([_event("2026-12-11T10:00:00Z", n=0)])   # let go already: not taken back
    assert archive.page()["kept"] == 3


def test_a_page_filters_by_time_and_kind():
    archive = BrainArchive("http://brain")
    archive.take([_event("2026-12-11T10:00:01Z", "incident_candidate"), _event("2026-12-11T10:00:02Z"),
                  _event("2026-12-11T10:00:03Z")])
    assert len(archive.page(since="2026-12-11T10:00:02Z")["decisions"]) == 2
    assert len(archive.page(kind="incident_candidate")["decisions"]) == 1
    assert len(archive.page(limit=1)["decisions"]) == 1


def _brain(events: list[dict]) -> FastAPI:
    app = FastAPI()

    @app.get("/events")
    def get_events(limit: int = 200):
        return {"events": events[-limit:]}

    return app


def test_it_polls_the_brain_and_reports_an_unreachable_one():
    archive = BrainArchive("http://brain")
    brain = _brain([_event("2026-12-11T10:00:01Z", "actuator_called")])

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=brain)) as client:
            await archive.poll(client)
        page = archive.page()
        assert page["kept"] == 1 and page["reachable"] is True and page["last_poll"]

        def down(request):
            raise httpx.ConnectError("refused")

        async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as client:
            await archive.poll(client)
        page = archive.page()
        assert page["kept"] == 1 and page["reachable"] is False and "ConnectError" in page["error"]

    asyncio.run(run())


def test_the_api_serves_the_archive_and_needs_a_brain():
    settings = Settings(emit_enabled=False, live=False, operator_key="op", brain_url="http://brain:8002")
    app = create_app(settings, TwoBlocksCity("ped-hit"))
    app.state.brain_archive.take([_event("2026-12-11T10:00:01Z", decision_id="p2-x")])
    api = TestClient(app)
    body = api.get("/brain/decisions", headers=H).json()
    assert [d["data"]["decision_id"] for d in body["decisions"]] == ["p2-x"]
    assert api.get("/brain/decisions").status_code == 401
    alone = TestClient(create_app(Settings(emit_enabled=False, live=False, operator_key="op"), TwoBlocksCity("ped-hit")))
    assert alone.get("/brain/decisions", headers=H).status_code == 404
