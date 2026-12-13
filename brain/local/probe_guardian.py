"""Relay one verified live Twin water sample through Guardian's native Docker interfaces."""

import hashlib
import hmac
import json
import math
import os
import time
from datetime import UTC, datetime

import httpx
import paho.mqtt.publish as mqtt
from src.core.events import VerdictSigner, canonical_json, sign_event
from src.core.security import issue_tool_token


def current_water_sample(twin, key):
    cursor = 0
    for _ in range(60):
        response = twin.get("/readings", params={"cursor": cursor, "limit": 1000})
        response.raise_for_status()
        page = response.json()
        cursor = page["next_cursor"]
        if len(page["readings"]) == 1000:
            continue

        for row in reversed(page["readings"]):
            if row["type"] != "water_level" or row["contract_version"] != "2026-09-17":
                continue
            age = datetime.now(UTC) - datetime.fromisoformat(row["timestamp"])
            if not -2 <= age.total_seconds() <= 15:
                continue
            level = row["value"]["level_m"]
            if type(level) not in (int, float) or not math.isfinite(level):
                continue
            body = canonical_json({k: v for k, v in row.items() if k != "provenance"})
            expected = hmac.new(key.encode(), body.encode(), hashlib.sha256).hexdigest()
            provenance = row["provenance"]
            if provenance["signed_by"] != "twin" or not hmac.compare_digest(expected, provenance["hmac"]):
                raise RuntimeError("The Twin water sample signature failed verification")
            return page["stream_id"], row, level
        time.sleep(0.5)

    raise RuntimeError("No fresh Twin water sample arrived")


def main():
    with httpx.Client(base_url=os.environ["TWIN_BASE_URL"], timeout=4, trust_env=False) as twin:
        stream, row, level = current_water_sample(twin, os.environ["TWIN_FEED_VERIFICATION_KEY"])
    sensor, seq = row["sensor_id"], row["sequence_no"]
    reading_id = hashlib.sha256(canonical_json([stream, sensor, seq]).encode()).hexdigest()
    device = f"{stream}.{sensor}"
    event = sign_event({
        "schema_version": "1.0", "event_id": reading_id, "device_id": device, "seq": seq,
        "sensor_type": "water_level", "value": level, "unit": "m", "ts": row["timestamp"],
    }, os.environ["TWIN_EVENT_HMAC_KEY"])
    mqtt.single(f"twin/events/{device}", canonical_json(event), qos=1,
                hostname=os.environ["MQTT_HOST"], port=int(os.environ["MQTT_PORT"]))

    secret = os.environ["GUARDIAN_JWT_KEYS"].removeprefix("brain=")
    tool = "get_trust_verdict"
    with httpx.Client(base_url=f"http://127.0.0.1:{os.environ['API_PORT']}", timeout=3) as guardian:
        key = guardian.get("/.well-known/guardian-verdict-key").raise_for_status().text
        for _ in range(20):
            token = issue_tool_token(secret, "brain", tool, subject="civis-diagnostic")
            response = guardian.post("/rpc", headers={"Authorization": f"Bearer {token}"}, json={
                "jsonrpc": "2.0", "id": 1, "method": tool, "params": {"event_id": reading_id},
            }).raise_for_status().json()
            verdict = response.get("result")
            if verdict is not None:
                if verdict["event_id"] != reading_id or not VerdictSigner.verify(verdict, key):
                    raise RuntimeError("Guardian verdict identity or signature failed verification")
                print(json.dumps({"mode": "local_mqtt_diagnostic", "stream_id": stream, "sensor_id": sensor,
                                  "sequence_no": seq, "reading_id": reading_id, "guardian_verdict": verdict["verdict"],
                                  "score": verdict["trust_score"], "signature_verified": True}))
                return
            if response.get("error", {}).get("code") != -32004:
                raise RuntimeError(f"Guardian RPC failed: {response['error']['message']}")
            time.sleep(0.3)
    raise RuntimeError("Guardian did not return a verdict for that reading")


if __name__ == "__main__":
    main()
