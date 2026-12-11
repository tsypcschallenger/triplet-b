"""Seeded scenarios: each Test Book scenario has a pinned seed, the same seed gives the same run, and the key
events of each pinned run are pinned here, so a change that alters a scenario fails loudly instead of quietly.

The runs go through the whole chain in one process (tests/incident_chain.py: the engine, the Twin's API, the mock
Guardian and the mock City Brain's auto rule), so dispatch and everything after it are covered too. On the real
stack the events up to the first partner action match these; after it, times shift with the partners' answers.

When a change to the engine moves a scenario on purpose, run it, check the new sequence still tells the scenario's
story (TESTBOOK.md), and update KEY_EVENTS in the same commit."""
import importlib.util
import sys
from pathlib import Path

import pytest

from twin.city.two_blocks import TwoBlocksCity
from twin.testbook import SCENARIOS
from twin.world.scenarios import default_seed

# the first time each key event happens in the pinned run of each scenario, in sim seconds
KEY_EVENTS = {
    "t1": [("incident", 48.7), ("unit_dispatched", 54.0), ("unit_arrived", 77.6), ("casualty_loaded", 110.5),
           ("scene_cleared", 119.7), ("casualty_delivered", 172.7), ("unit_back_at_station", 172.7)],
    "t2": [("incident", 49.7), ("unit_dispatched", 55.0), ("unit_arrived", 76.0), ("casualty_loaded", 112.5),
           ("scene_cleared", 121.9), ("casualty_delivered", 170.9), ("unit_back_at_station", 170.9)],
    "t3": [("fire_started", 10.1), ("smoke_detected", 13.2), ("unit_dispatched", 17.0), ("unit_arrived", 37.5),
           ("fire_extinguished", 41.5), ("scene_cleared", 41.5), ("unit_back_at_station", 144.8)],
    "t4": [("rain_started", 10.1), ("street_flooded", 52.1), ("incident", 94.1), ("unit_dispatched", 100.0),
           ("unit_arrived", 130.8), ("driver_rescued", 150.9), ("pedestrian_rescued", 171.1), ("scene_cleared", 270.4),
           ("unit_back_at_station", 312.5)],
}
KEY_KINDS = {kind for events in KEY_EVENTS.values() for kind, _ in events}


def _chain():
    if "incident_chain" not in sys.modules:
        spec = importlib.util.spec_from_file_location("incident_chain", Path(__file__).parent / "incident_chain.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules["incident_chain"] = module
        spec.loader.exec_module(module)
    return sys.modules["incident_chain"]


def _run(scenario_id: str, seed: int | None) -> list[tuple[str, float]]:
    """Every engine event of one run, as (kind, sim time), until every incident is closed or the time is up."""
    scenario = SCENARIOS[scenario_id]
    chain = _chain().ChainRun(scenario.engine_scenario, seed, record=False, auto=True)
    while chain.sim._sim_time < scenario.timeout_sim_s:
        chain.step()
        responses = chain.city.responses()
        if responses and all(r["phase"] == "closed" for r in responses):
            break
    return [(e["kind"], round(e["t"], 2)) for e in chain.sim.timeline]


def _key_events(events: list[tuple[str, float]]) -> list[tuple[str, float]]:
    firsts: dict[str, float] = {}
    for kind, t in events:
        if kind in KEY_KINDS and kind not in firsts:
            firsts[kind] = round(t, 1)
    return list(firsts.items())


@pytest.fixture(autouse=True)
def _chain_logs(monkeypatch, tmp_path):
    monkeypatch.setenv("TWIN_CHAIN_LOG_DIR", str(tmp_path))


def test_every_scenario_has_a_pinned_seed_equal_to_its_engine_default():
    """The pins are the seeds the engine scenarios were tuned with: a run with or without a seed is the same run."""
    assert set(KEY_EVENTS) == set(SCENARIOS)
    for scenario in SCENARIOS.values():
        assert isinstance(scenario.seed, int) and not isinstance(scenario.seed, bool)
        assert scenario.seed == default_seed(scenario.engine_scenario), scenario.id


def test_the_city_reports_the_seed_it_runs_with():
    city = TwoBlocksCity("flood")
    assert city.seed == default_seed("flood")
    city.reset("ped-hit", 11)
    assert city.seed == 11
    city.reset()   # a reset without a seed runs the scenario's default again
    assert city.seed == default_seed("ped-hit")


@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS))
def test_the_same_seed_gives_the_same_run(scenario_id):
    seed = SCENARIOS[scenario_id].seed
    first, second = _run(scenario_id, seed), _run(scenario_id, seed)
    assert first, "the run produced no events"
    assert first == second


@pytest.mark.parametrize("scenario_id", sorted(SCENARIOS))
def test_the_pinned_run_keeps_its_key_events(scenario_id):
    assert _key_events(_run(scenario_id, SCENARIOS[scenario_id].seed)) == KEY_EVENTS[scenario_id]
