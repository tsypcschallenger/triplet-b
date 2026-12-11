"""G1-G7 in-process: the scenario code itself (guardian/scenarios/g*.py) on a fake clock, with the stub Twin and an
honest feed running alongside. Asserts the scenario's checks, the containment calls the stub Twin received, and that
no honest reading was flagged."""
from __future__ import annotations

import importlib
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import OPS, TWIN_KEY_HEADER, Feed, wait_for
from dialect import KEY
from guardian.main import create_app
from scenarios.target import Check


class InProcessTarget:
    """The scenario interface on a TestClient: sleeping advances the fake clock in 1 s steps, feeding honest readings."""

    def __init__(self, client: TestClient, guardian, twin, clock, feed: Feed) -> None:
        self.c, self.g, self.twin, self.clock, self.feed, self.key = client, guardian, twin, clock, feed, KEY
        self._events: list[dict[str, Any]] = []
        self.honest_verdicts: list[dict[str, Any]] = []
        guardian.bus.listeners.append(self._events.append)

    def now(self) -> float:
        return self.clock.t

    def tick(self) -> None:
        self.feed.skip = {s for s, *_ in [(p[1],) for p in Feed.PERIODIC]
                          if any(s == d or s.startswith(d + "-") or s == "flow-" + d.removeprefix("wl-") for d in self.twin.blocked)}
        readings = self.feed.due()      # like the Twin: a contained sensor's readings are not sent
        if readings:
            results = self.c.post("/v1/readings", json=readings, headers=TWIN_KEY_HEADER).json()["results"]
            self.honest_verdicts += [r["verdict"] for r in results]
        self.g.liveness_tick()

    def sleep(self, seconds: float) -> None:
        steps = max(1, int(round(seconds)))
        for _ in range(steps):
            self.clock.t += seconds / steps
            self.tick()

    def post(self, readings, attack=True):
        headers = {**TWIN_KEY_HEADER, **({"X-Guardian-Eval": "attack:test"} if attack else {})}
        return self.c.post("/v1/readings", json=readings, headers=headers).json()["results"]

    def brain(self, call):
        return self.c.post("/v1/actuator-calls", json=call).json()

    def verdict(self, sensor_id, sequence_no=None):
        return self.c.post("/v1/verdicts/request", json={"sensor_id": sensor_id, "sequence_no": sequence_no}).json()

    def sensors(self):
        return {r["sensor_id"]: r for r in self.c.get("/api/sensors", headers=OPS).json()["sensors"]}

    def readings(self, limit=300):
        return self.c.get(f"/api/readings?limit={limit}", headers=OPS).json()["items"]

    def threat(self):
        return self.c.get("/api/threat", headers=OPS).json()

    def op_action(self, sensor_id, action, reason):
        return self.c.post(f"/api/sensors/{sensor_id}/actions", json={"action": action, "reason": reason}, headers=OPS).json()

    def twin_sensor_ids(self):
        return {x["id"] for x in self.twin.topology["sensors"]}

    def twin_quarantine(self):
        wait_for(lambda: not self.g.containment.queue, 2.0)
        return dict(self.twin.blocked)

    def events(self):
        return list(self._events)


@pytest.fixture
def target(guardian, twin, clock, dialect):
    with TestClient(create_app(guardian.settings, guardian=guardian)) as c:
        t = InProcessTarget(c, guardian, twin, clock, Feed(dialect, clock))
        t.sleep(12)                  # every honest sensor has reported once or twice
        yield t


@pytest.mark.parametrize("sid", ["g1", "g2", "g3", "g4", "g5", "g6", "g7"])
def test_scenario(sid, target, twin):
    module = importlib.import_module(f"scenarios.{sid}")
    lines: list[str] = []
    check = Check(lines.append)
    module.run(target, check)
    assert check.passed, "\n".join(lines)
    assert len(target.honest_verdicts) > 20
    assert [(v["reading_ref"], v["reasons"]) for v in target.honest_verdicts if v["status"] != "trusted"] == []
    m = target.c.get("/api/metrics", headers=OPS).json()
    assert m["false_positive"]["flagged"] == 0 and m["false_positive"]["rate"] == 0.0, m["false_positive"]
    if sid == "g4":                # silence: no attack reading at all
        assert m["detection"]["attacks"] == 0
    else:
        assert m["detection"]["rate"] == 1.0 and m["time_to_detect"]["n"] == 1, m["detection"]


def test_g1_sends_the_isolate_call_shape_the_twin_expects(target, twin):
    importlib.import_module("scenarios.g1").run(target, Check(lambda _: None))
    (call,) = [c for c in twin.actions("isolate_sensor") if c["params"]["device_id"] == "wl-dip-2-3"]
    assert call["requesting_layer"] == "guardian" and call["trust_ref"] is None and call["actuator_id"] == "wl-dip-2-3"
    assert set(call) >= {"call_id", "actuator_id", "action", "params", "zone_id", "requesting_layer", "trust_ref", "justification", "incident_id"}


def test_g7_denied_calls_never_reach_the_twin(target, twin):
    importlib.import_module("scenarios.g7").run(target, Check(lambda _: None))
    forwarded = {c["call_id"] for c in twin.calls if c.get("requesting_layer") == "brain"}
    assert not any(cid.endswith(("-missing", "-unknown", "-untrusted", "-quarantined", "-expired")) for cid in forwarded)
    assert any(cid.endswith("-legit") for cid in forwarded)
    assert sum(1 for c in twin.calls if c.get("call_id", "").endswith("-legit")) == 1


def test_metrics_measure_time_to_contain_and_reset(target, twin):
    importlib.import_module("scenarios.g1").run(target, Check(lambda _: None))
    m = target.c.get("/api/metrics", headers=OPS).json()
    ttc = m["time_to_contain"]
    assert ttc["n"] >= 1 and ttc["recent"][-1]["device_id"] or ttc["recent"][0]["device_id"]
    assert any(r["device_id"] == "wl-dip-2-3" for r in ttc["recent"])
    assert all(r["total_ms"] >= 0 and r["total_ms"] == round(r["decide_ms"] + r["deliver_ms"], 1) for r in ttc["recent"])
    assert target.c.get("/api/metrics").status_code == 401
    after = target.c.post("/api/metrics/reset", headers=OPS).json()
    assert after["detection"]["attacks"] == 0 and after["time_to_contain"]["n"] == 0


def test_eval_label_never_changes_a_verdict(target):
    from tools.attack_injector import Attacker
    honest = next(x["reading"] for x in target.readings() if x["verdict"]["status"] == "trusted" and x["reading"].get("sensor_type") == "rain_gauge")
    labelled = target.post([Attacker.replay(honest)])[0]["verdict"]
    plain = target.post([Attacker.replay(honest)], attack=False)[0]["verdict"]
    assert labelled["status"] == plain["status"] == "untrusted"
    assert [r.split(":")[0] for r in labelled["reasons"]] == [r.split(":")[0] for r in plain["reasons"]]
    m = target.c.get("/api/metrics", headers=OPS).json()
    assert m["detection"]["attack_readings"] == 1 and m["detection"]["rate"] == 1.0
    assert m["false_positive"]["flagged"] == 1          # the unlabelled replay counts against the Guardian: no label, no excuse
