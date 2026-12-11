"""The first acceptance criterion: honest Twin output (T1-T4, recorded from the real Twin with
tools/record_honest.py) replayed in order gives ZERO untrusted verdicts, no containment, threat GREEN."""
import json
from pathlib import Path

import pytest

from tools.replay import load, replay

FIXTURES = Path(__file__).parent / "fixtures"
KEY = "dev-only-twin-secret"     # the root compose's TWIN_HMAC_SECRET the fixtures were signed with
TOPOLOGY = json.loads((FIXTURES / "topology.json").read_text())


@pytest.mark.parametrize("scenario", ["t1", "t2", "t3", "t4"])
def test_honest_run_is_fully_trusted(scenario):
    rows = load(FIXTURES / f"honest_{scenario}.ndjson")
    assert len(rows) > 100
    g, verdicts = replay(rows, KEY, TOPOLOGY)
    untrusted = [(v["reading_ref"], v["reasons"]) for v in verdicts if v["status"] != "trusted"]
    assert untrusted == []
    assert not g.containment.contained and not g.containment.queue
    assert g.threat.level == "GREEN"
    assert min(v["trust_score"] for v in verdicts) >= 0.9


def test_all_four_runs_back_to_back_like_one_twin_process():
    rows = [r for s in ("t1", "t2", "t3", "t4") for r in load(FIXTURES / f"honest_{s}.ndjson")]
    rows.sort(key=lambda r: r["received_at"])
    _, verdicts = replay(rows, KEY, TOPOLOGY)
    assert [v for v in verdicts if v["status"] != "trusted"] == []


def test_fixtures_cover_the_types_the_twin_sends():
    kinds = {r["reading"]["sensor_type"] for s in ("t1", "t2", "t3", "t4") for r in load(FIXTURES / f"honest_{s}.ndjson")}
    assert {"traffic_camera", "air_quality", "rain_gauge", "water_level", "flow_meter", "emergency_call", "unit_status"} <= kinds
