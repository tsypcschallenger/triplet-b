"""The Brain's chosen responses go to the Guardian's audit, and from there to the Twin: only when switched on, only what
the Brain itself chose, and only on a trusted verdict. The Guardian still audits and the Twin still enforces."""
import asyncio
import json
from copy import deepcopy

import httpx

from civis_brain.guardian_dispatch import GuardianDispatcher, call_key
from civis_brain.phase2_app import create_app, poll_twin

from .test_phase2 import KEY, NOW, page, runtime, signed


def decision(status="candidate_only"):
    """A real decision of the adapter (medical collision, inc-7) with its first response set to `status`."""
    state = runtime(__import__("pathlib").Path(__import__("tempfile").mkdtemp()))
    state.accept_page(page(signed("caller-12", "emergency_call", {"category": "medical", "incident_id": "inc-7"}),
                           signed("cam-3", "cctv_anomaly", {"anomaly_type": "collision", "incident_id": "inc-7"})), now=NOW)
    found = deepcopy(state.report()["incidents"][0])
    found["responses"][0]["status"] = status
    return found


class Guardian:
    """A Guardian that answers /v1/verdicts/request and /v1/actuator-calls, and remembers what it was sent."""

    def __init__(self, verdict="trusted", answers=None):
        self.verdict, self.answers, self.calls, self.asked = verdict, list(answers or [{"status": "ok", "audit": {"decision": "allowed"}}]), [], []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.headers["x-api-key"] == "brain-key"
        if request.url.path == "/v1/verdicts/request":
            self.asked.append(body)
            return httpx.Response(200, json={"status": self.verdict, "verdict_id": "verdict-9"})
        self.calls.append(body)
        return httpx.Response(200, json=self.answers[min(len(self.calls), len(self.answers)) - 1])


def dispatcher(guardian, events):
    client = httpx.AsyncClient(transport=httpx.MockTransport(guardian.handler), base_url="http://guardian")
    return GuardianDispatcher(client, "brain-key", lambda kind, message, **fields: events.append((kind, fields)))


def test_a_chosen_response_is_sent_with_the_guardians_own_trusted_verdict():
    guardian, events = Guardian(), []
    sent = asyncio.run(dispatcher(guardian, events).run_once([decision()]))
    assert sent == 1
    call, = guardian.calls
    assert (call["action"], call["actuator_id"], call["requesting_layer"], call["trust_ref"], call["incident_id"]) == \
        ("dispatch_unit", "station-ambulance", "brain", "verdict-9", "inc-7")
    assert guardian.asked and set(guardian.asked[0]) == {"sensor_id", "sequence_no"}
    kinds = [k for k, _ in events]
    assert "actuator_called" in kinds
    assert dict(events)["actuator_called"]["outcome"] == "ok"


def test_a_response_the_brain_only_deferred_is_never_sent():
    guardian = Guardian()
    assert asyncio.run(dispatcher(guardian, []).run_once([decision("deferred")])) == 0
    assert not guardian.calls and not guardian.asked


def test_without_a_trusted_verdict_nothing_is_sent_and_the_response_stays_a_candidate():
    guardian, events = Guardian(verdict="untrusted"), []
    assert asyncio.run(dispatcher(guardian, events).run_once([decision()])) == 0
    assert not guardian.calls and not any(k == "actuator_called" for k, _ in events)


def test_a_call_is_sent_once_and_a_refusal_is_final_but_a_down_twin_is_retried():
    async def go(answers):
        guardian = Guardian(answers=answers)
        d = dispatcher(guardian, [])
        for _ in range(5):
            await d.run_once([decision()])
        return guardian.calls
    assert len(asyncio.run(go([{"status": "ok"}]))) == 1
    assert len(asyncio.run(go([{"status": "rejected", "reason": "no_open_accident_at_incident"}]))) == 1
    retried = asyncio.run(go([{"status": "rejected", "reason": "twin_unreachable"}]))
    assert len(retried) == 3 and len({c["call_id"] for c in retried}) == 3     # a replay would be answered from memory


def test_the_call_id_is_stable_per_decision_action_and_target():
    d = decision()
    assert call_key(d["decision_id"], d["responses"][0]) == call_key(d["decision_id"], deepcopy(d["responses"][0]))
    other = deepcopy(d["responses"][0])
    other["params"]["unit_type"] = "police"
    assert call_key(d["decision_id"], other) != call_key(d["decision_id"], d["responses"][0])


def test_a_reported_incident_is_announced_to_the_twins_test_book(tmp_path):
    state = runtime(tmp_path)
    state.accept_page(page(signed("caller-12", "emergency_call", {"category": "medical", "incident_id": "inc-7"})), now=NOW)
    reported = [e for e in state.events if e["kind"] == "incident_reported"]
    assert len(reported) == 1 and reported[0]["data"]["incident_id"] == "inc-7"


def _app(tmp_path, monkeypatch, **env):
    monkeypatch.setenv("TWIN_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("TWIN_HMAC_SECRET", KEY)
    monkeypatch.setenv("BRAIN_SCENARIO_KEY", "local-scenario")
    monkeypatch.setenv("CIVIS_LOG_DIR", str(tmp_path))
    for name in ("CIVIS_PHASE2_EXECUTE", "CIVIS_GUARDIAN_URL", "CIVIS_GUARDIAN_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return create_app()


def test_execution_is_off_unless_it_is_asked_for_and_fully_configured(tmp_path, monkeypatch):
    for env in ({}, {"CIVIS_PHASE2_EXECUTE": "1"}, {"CIVIS_PHASE2_EXECUTE": "1", "CIVIS_GUARDIAN_URL": "http://g"},
                {"CIVIS_GUARDIAN_URL": "http://g", "CIVIS_GUARDIAN_API_KEY": "k"}):
        state = _app(tmp_path, monkeypatch, **env).state.phase2
        assert state.actuation_enabled is False and state.report(NOW)["actuation_enabled"] is False
    app = _app(tmp_path, monkeypatch, CIVIS_PHASE2_EXECUTE="1", CIVIS_GUARDIAN_URL="http://g", CIVIS_GUARDIAN_API_KEY="k")
    report = app.state.phase2.report(NOW)
    assert report["actuation_enabled"] is True and "GUARDIAN_EXACT_APPROVAL_UNAVAILABLE" not in report["blockers"]


def test_the_twins_topology_is_read_again_so_a_new_city_is_not_planned_with_the_old_one():
    topologies = [{"contract_version": "2026-09-17", "zones": [{"id": f"zone-{n}"}], "facilities": [], "sensors": []} for n in (1, 2, 3)]
    served = {"topology": 0}

    def handler(request):
        if request.url.path == "/topology":
            body = topologies[min(served["topology"], 2)]
            served["topology"] += 1
            return httpx.Response(200, json=body)
        if request.url.path == "/capabilities":
            return httpx.Response(200, json={"dispatch_unit": "x"})
        return httpx.Response(200, json={"readings": [], "stream_id": "twin-a", "next_cursor": 0})

    async def go():
        state = runtime(__import__("pathlib").Path(__import__("tempfile").mkdtemp()))
        state.topology = {}
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            task = asyncio.create_task(poll_twin(state, client, "http://twin", discovery_refresh_s=0.0))
            await asyncio.sleep(1.3)
            task.cancel()
        return state

    state = asyncio.run(go())
    assert served["topology"] >= 3 and state.topology["zones"][0]["id"] in {"zone-2", "zone-3"}


def _police_state(tmp_path, feedback):
    state = runtime(tmp_path)
    state.actions["set_barrier_state"] = "listed"
    state.units = []
    state.snapshot_time = NOW
    state.twin_run = state.twin_run if hasattr(state, "twin_run") else None
    state.accept_page(page(signed("caller-12", "emergency_call", {"category": "police", "incident_id": "inc-7"}),
                           signed("cam-3", "cctv_anomaly", {"anomaly_type": "collision", "incident_id": "inc-7"})), now=NOW)
    state.feedback = feedback
    return state


def _barrier(state):
    return next(r for r in state.report(NOW)["incidents"][0]["responses"] if r["action"] == "set_barrier_state")


def test_a_barrier_waits_until_the_twin_confirms_a_wreck_at_the_incident(tmp_path):
    none_yet = _barrier(_police_state(tmp_path, {}))
    assert none_yet["status"] == "deferred" and "WRECK_UNCONFIRMED" in none_yet["reason_codes"]
    hit = _barrier(_police_state(tmp_path, {"inc-7": {"incident_id": "inc-7", "phase": "dispatched", "has_wreck": False}}))
    assert hit["status"] == "deferred" and "WRECK_UNCONFIRMED" in hit["reason_codes"]
    older_twin = _barrier(_police_state(tmp_path, {"inc-7": {"incident_id": "inc-7", "phase": "dispatched"}}))
    assert older_twin["status"] == "deferred"


def test_a_barrier_is_a_candidate_once_the_twin_confirms_a_wreck(tmp_path):
    crash = _barrier(_police_state(tmp_path, {"inc-7": {"incident_id": "inc-7", "phase": "dispatched", "has_wreck": True}}))
    assert "WRECK_UNCONFIRMED" not in crash["reason_codes"]
