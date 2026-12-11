"""The outbox (GET /outbox): every signed message sent to the Guardian with its answer, signatures as fingerprints."""
from fastapi.testclient import TestClient

from test_connection import H, _emit, _twin
from twin.outbox import FINGERPRINT_CHARS, Outbox

ENVELOPE = {"contract_version": "1.0", "sensor_id": "cam-n2", "sensor_type": "traffic_camera", "zone_id": "z1",
            "timestamp": "2026-12-11T10:00:00Z", "sequence_no": 4, "value": {"vehicle_count": 3}, "hmac": "ab" * 32}


def test_a_message_keeps_what_was_sent_and_only_a_fingerprint_of_its_signature():
    box = Outbox()
    box.record("guardian", [ENVELOPE], [{"verdict": {"status": "trusted", "verdict_id": "verdict-00001"}}])
    (m,) = box.page()["messages"]
    assert "hmac" not in m and m["hmac_fingerprint"] == ENVELOPE["hmac"][:FINGERPRINT_CHARS]
    assert ENVELOPE["hmac"] not in str(m)
    assert m["sensor_id"] == "cam-n2" and m["sequence_no"] == 4 and m["value"] == {"vehicle_count": 3} and m["to"] == "guardian"
    assert m["outcome"] == {"status": "verdict", "trust": "trusted", "verdict_id": "verdict-00001"}


def test_each_outcome_is_told_apart():
    box = Outbox()
    box.record("guardian", [ENVELOPE, ENVELOPE], [{"error": {"error": "schema_invalid", "message": "no"}}])
    box.record("guardian", [ENVELOPE], failure="ConnectError: down")
    newest, no_answer, refused = box.page()["messages"]
    assert refused["outcome"] == {"status": "refused", "error": "schema_invalid", "message": "no"}
    assert no_answer["outcome"] == {"status": "no_answer"}
    assert newest["outcome"] == {"status": "not_delivered", "error": "ConnectError: down"}


def test_it_is_bounded_newest_first_and_can_be_polled():
    box = Outbox(capacity=3)
    for _ in range(5):
        box.record("guardian", [ENVELOPE])
    page = box.page()
    assert [m["n"] for m in page["messages"]] == [5, 4, 3] and page["latest"] == 5 and page["capacity"] == 3
    assert [m["n"] for m in box.page(limit=1)["messages"]] == [5]
    assert [m["n"] for m in box.page(after=4)["messages"]] == [5]
    assert box.page(after=5)["messages"] == []


def test_the_api_serves_what_was_sent_to_the_guardian():
    twin = _twin()
    _emit(twin, ticks=2)
    api = TestClient(twin)
    page = api.get("/outbox?limit=1000", headers=H).json()
    messages = page["messages"]
    assert messages and all(m["to"] == "guardian" and len(m["hmac_fingerprint"]) == FINGERPRINT_CHARS for m in messages)
    assert all(m["outcome"]["status"] == "verdict" and m["outcome"]["trust"] for m in messages)
    assert page["latest"] == len(messages)
    assert api.get("/outbox").status_code == 401


def test_an_unreachable_guardian_shows_as_not_delivered():
    twin = _twin(guardian_host="nowhere")
    _emit(twin, ticks=1)
    messages = TestClient(twin).get("/outbox", headers=H).json()["messages"]
    assert messages and all(m["outcome"]["status"] == "not_delivered" for m in messages)
