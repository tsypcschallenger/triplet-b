"""/responses tells the Brain whether an incident has an open accident (wrecks), so it does not ask to close a street around nothing."""
from types import SimpleNamespace

from twin.city.engine_city import EngineCity


def rows(responses, open_accidents):
    sim = SimpleNamespace(responses=responses, _open_accident=lambda aid: {"id": aid} if aid in open_accidents else None)
    return EngineCity.responses(SimpleNamespace(sim=sim))


def test_a_response_with_an_open_accident_has_a_wreck():
    out = rows({"a": {"incident_id": "inc-1", "phase": "dispatched", "units": {}, "accident_id": "acc-1"}}, {"acc-1"})
    assert out[0]["has_wreck"] is True


def test_a_pedestrian_hit_or_a_cleared_accident_has_none():
    out = rows({"a": {"incident_id": "inc-1", "phase": "dispatched", "units": {}, "accident_id": None},
                "b": {"incident_id": "inc-2", "phase": "treating", "units": {}, "accident_id": "acc-9"}}, set())
    assert [r["has_wreck"] for r in out] == [False, False]
