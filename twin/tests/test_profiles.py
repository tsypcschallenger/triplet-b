"""Plan 7: a city's profile is aggregates only, loaded from its package, with a labelled synthetic fallback."""
import json

import pytest
from fastapi.testclient import TestClient

from twin import profiles
from twin.city.two_blocks import TwoBlocksCity
from twin.config import Settings
from twin.main import create_app

REAL = {
    "format": 1, "kind": "youtube_groq", "built_at": "2026-12-11",
    "source": {"label": "YouTube comments about traffic in Tunisia, labelled by Groq", "videos": 5, "comments_read": 500, "about_traffic": 120},
    "stances": {"violation_common": 80, "violation_rare": 20, "neutral": 15, "unclear": 5},
    "messages": [{"text": "Le feu rouge ici, personne ne l'attend.", "topic": "red_light"}],
}


def test_the_risk_can_only_err_low():
    few = profiles.risk_parameters(common=20, rare=5)               # under 30 stance comments: no nudge
    assert few["nudge_applied"] is False and few["risks"]["car_crash_risk"] == profiles.RANGES["car_crash_risk"][0]
    many = profiles.risk_parameters(common=400, rare=1)
    for name, (low, high) in profiles.RANGES.items():
        assert low <= many["risks"][name] <= high
    assert many["evidence_lower_bound"] < 400 / 401            # the lower end of the interval, not the raw share


def test_a_stance_split_the_other_way_gives_a_smaller_risk():
    assert profiles.risk_parameters(20, 60)["risks"]["ped_hit_risk"] < profiles.risk_parameters(60, 20)["risks"]["ped_hit_risk"]


def test_a_profile_file_is_aggregates_only(tmp_path):
    for bad in ({**REAL, "comments": ["x"]}, {**REAL, "author": "someone"},
                {**REAL, "messages": [{"text": "hi", "topic": "other", "author": "someone"}]}):
        with pytest.raises(profiles.ProfileError):
            profiles.validate(bad)
    with pytest.raises(profiles.ProfileError):
        profiles.validate({**REAL, "format": 2})
    with pytest.raises(profiles.ProfileError):                      # a message that is a long pasted comment
        profiles.validate({**REAL, "messages": [{"text": "x" * 400, "topic": "other"}]})
    profiles.validate(REAL)


def test_a_package_without_a_profile_gets_a_synthetic_one_and_says_so(tmp_path):
    (tmp_path / "town").mkdir()
    (tmp_path / "town" / "meta.json").write_text(json.dumps({"population": {"residents": 4326, "source": "GHS-POP R2023A"}}))
    p = profiles.for_city("town", tmp_path)
    assert p["kind"] == "synthetic" and p["messages"] == []
    assert "assumed" in p["source"]["label"]
    assert sum(r["count"] for r in p["roles"]) == 4326
    assert p["risk"]["nudge_applied"] is False


def test_a_real_profile_is_read_and_its_roles_are_counted_in_the_twin(tmp_path):
    (tmp_path / "town").mkdir()
    (tmp_path / "town" / "meta.json").write_text(json.dumps({"population": {"residents": 1000}}))
    (tmp_path / "town" / "profiles.json").write_text(json.dumps(REAL))
    p = profiles.for_city("town", tmp_path)
    assert p["kind"] == "youtube_groq" and p["built_at"] == "2026-12-11"
    assert p["risk"]["stance_comments"] == 100 and p["risk"]["nudge_applied"] is True
    assert p["messages"][0]["ai_generated"] is True
    assert sum(r["count"] for r in p["roles"]) == 1000


def test_a_broken_profile_falls_back_instead_of_breaking_the_city(tmp_path):
    (tmp_path / "town").mkdir()
    (tmp_path / "town" / "meta.json").write_text(json.dumps({"population": {"residents": 10}}))
    (tmp_path / "town" / "profiles.json").write_text("{not json")
    assert profiles.for_city("town", tmp_path)["kind"] == "synthetic"


def test_the_endpoint_serves_the_profile_of_a_package_and_refuses_the_rest(tmp_path, monkeypatch):
    monkeypatch.setenv("TWIN_CITY_DIR", str(tmp_path))
    (tmp_path / "town").mkdir()
    (tmp_path / "town" / "meta.json").write_text(json.dumps({"slug": "town", "population": {"residents": 100}}))
    client = TestClient(create_app(Settings(emit_enabled=False, operator_key="op"), TwoBlocksCity("city", seed=1)))
    assert client.get("/cities/town/profile").json()["kind"] == "synthetic"
    assert client.get("/cities/nowhere/profile").status_code == 404
    assert client.get("/cities/..%2Fx/profile").status_code in (404, 422)
    assert client.get("/cities/two-blocks/profile").status_code == 404      # the hand-built city has no population
