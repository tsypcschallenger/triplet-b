"""Live citizen messages (plan 7.4): off unless asked for, rate limited, cached, budgeted, killable, labelled, and silent on failure."""
from twin.live_messages import LiveMessages

PROFILE = {"kind": "ai_labelled", "stances": {"violation_common": 40, "violation_rare": 0}, "messages": []}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(ask=None, **kw):
    calls = []

    def default_ask(profile):
        calls.append(profile)
        return ["The crossing is dangerous at night."]

    clock = Clock()
    live = LiveMessages(ask or default_ask, enabled=kw.pop("enabled", True), per_minute=kw.pop("per_minute", 2),
                        daily_budget=kw.pop("daily_budget", 5), cache_s=kw.pop("cache_s", 60), clock=clock, **kw)
    return live, calls, clock


def test_it_is_off_unless_enabled_and_asks_nothing():
    live, calls, _ = make(enabled=False)
    assert live.messages("tunis", PROFILE) == {"messages": [], "state": "off"}
    assert not calls


def test_a_message_is_labelled_ai_generated():
    live, _, _ = make()
    out = live.messages("tunis", PROFILE)
    assert out["state"] == "live" and out["messages"] == [{"text": "The crossing is dangerous at night.", "ai_generated": True, "live": True}]


def test_a_repeat_inside_the_cache_window_costs_nothing():
    live, calls, clock = make()
    live.messages("tunis", PROFILE)
    clock.t += 30
    assert live.messages("tunis", PROFILE)["state"] == "cached" and len(calls) == 1
    clock.t += 31
    assert live.messages("tunis", PROFILE)["state"] == "live" and len(calls) == 2


def test_the_rate_limit_and_the_daily_budget_stop_new_calls():
    live, calls, clock = make(cache_s=0, per_minute=2, daily_budget=3)
    states = [live.messages(f"c{i}", PROFILE)["state"] for i in range(3)]
    assert states == ["live", "live", "rate_limited"] and len(calls) == 2
    clock.t += 61
    assert live.messages("c9", PROFILE)["state"] == "live"          # third call of the day
    clock.t += 61
    assert live.messages("c10", PROFILE) == {"messages": [], "state": "budget_spent"}
    clock.t += 86400
    assert live.messages("c11", PROFILE)["state"] == "live"          # a new day


def test_the_kill_switch_stops_it_at_once_and_can_be_lifted():
    live, calls, _ = make(cache_s=0)
    live.kill()
    assert live.messages("tunis", PROFILE) == {"messages": [], "state": "killed"} and not calls
    live.revive()
    assert live.messages("tunis", PROFILE)["state"] == "live"


def test_a_failed_call_shows_nothing_and_keeps_no_message():
    def broken(profile):
        raise RuntimeError("groq: HTTP 500")
    live, _, _ = make(broken)
    out = live.messages("tunis", PROFILE)
    assert out == {"messages": [], "state": "unavailable"} and "500" not in str(out)


def test_only_aggregates_reach_the_model_and_messages_are_cleaned():
    seen = []
    live, _, _ = make(lambda p: seen.append(p) or ["  ok  ", "", "x" * 500, 7])
    out = live.messages("tunis", {**PROFILE, "residents": 100, "source": {"label": "s"}, "secret_user": "someone"})
    assert [m["text"] for m in out["messages"]] == ["ok", "x" * 200]
    assert "secret_user" not in seen[0] and "stances" in seen[0]


def _client(tmp_path, monkeypatch, on=True):
    import json

    from fastapi.testclient import TestClient

    from twin import live_messages
    from twin.city.two_blocks import TwoBlocksCity
    from twin.config import Settings
    from twin.main import create_app
    monkeypatch.setenv("TWIN_CITY_DIR", str(tmp_path))
    monkeypatch.setenv("GROQ_API_KEY", "test-key-not-real")
    monkeypatch.setenv("TWIN_LIVE_MESSAGES", "1" if on else "0")
    monkeypatch.setattr(live_messages, "groq_ask", lambda key: (lambda profile: ["Slow down near the school."]))
    (tmp_path / "town").mkdir()
    (tmp_path / "town" / "meta.json").write_text(json.dumps({"slug": "town", "population": {"residents": 100}}))
    return TestClient(create_app(Settings(emit_enabled=False, operator_key="op"), TwoBlocksCity("city", seed=1)))


def test_the_route_serves_labelled_messages_and_the_kill_switch_needs_the_operator_key(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    body = client.get("/cities/town/messages/live").json()
    assert body["state"] == "live" and body["messages"][0]["ai_generated"] is True
    assert client.post("/live-messages/kill").status_code in (401, 403)
    assert client.post("/live-messages/kill", headers={"X-Operator-Key": "op"}).json()["killed"] is True
    assert client.get("/cities/town/messages/live").json() == {"messages": [], "state": "killed"}
    assert "test-key-not-real" not in client.get("/live-messages/status", headers={"X-Operator-Key": "op"}).text
    assert client.get("/cities/nowhere/messages/live").status_code == 404


def test_the_route_is_silent_when_switched_off(tmp_path, monkeypatch):
    assert _client(tmp_path, monkeypatch, on=False).get("/cities/town/messages/live").json() == {"messages": [], "state": "off"}
