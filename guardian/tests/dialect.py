"""An INDEPENDENT reference implementation of the Twin's Guardian dialect (twin/src/twin/partners/guardian_dialect.py),
copied by logic, not imported: the Guardian must never depend on Twin code. Builds signed envelopes exactly as the
Twin does, so tests can speak to the Guardian like the Twin."""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any

KEY = "dev-only-hmac-key"


def sign(envelope: dict[str, Any], key: str = KEY) -> str:
    body = {k: v for k, v in envelope.items() if k != "hmac"}
    payload = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hmac.new(key.encode(), payload, hashlib.sha256).hexdigest()


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Dialect:
    """Remembers which sensors it has sent (sequence_reset on the first) and their sequence numbers."""

    def __init__(self, key: str = KEY) -> None:
        self.key = key
        self.sent: set[str] = set()
        self.seq: dict[str, int] = {}

    def envelope(self, sensor_id: str, sensor_type: str, zone_id: str, value: dict[str, Any], ts: float,
                 sequence_no: int | None = None, reset: bool | None = None) -> dict[str, Any]:
        if sequence_no is None:
            sequence_no = self.seq[sensor_id] = self.seq.get(sensor_id, 0) + 1
        env = {"contract_version": "1.0", "sensor_id": sensor_id, "sensor_type": sensor_type, "zone_id": zone_id,
               "timestamp": iso(ts), "sequence_no": sequence_no, "value": value,
               "sequence_reset": (sensor_id not in self.sent) if reset is None else reset}
        env["hmac"] = sign(env, self.key)
        self.sent.add(sensor_id)
        return env


# honest values for each type, as the Twin would send them
HONEST = {
    "traffic_camera": ("cam-n2", "zone-03", {"vehicle_count": 4, "avg_speed_kmh": 24.3, "congestion_score": 0.21}),
    "air_quality": ("aq-zone-01", "zone-01", {"aqi": 32.0, "smoke": False}),
    "rain_gauge": ("rain-dip-2-3", "zone-03", {"rainfall_mm_h": 0.0}),
    "water_level": ("wl-dip-2-3", "zone-dip-2-3", {"level_m": 0.0}),
    "flow_meter": ("flow-dip-2-3", "zone-dip-2-3", {"flow_rate_m3s": 0.0}),
    "emergency_call": ("caller-ped3", "zone-03", {"call_id": "call-0001", "incident_type": "medical", "caller_id": "ped3"}),
    "cctv_anomaly": ("cam-n2-cctv", "zone-03", {"anomaly_type": "collision", "confidence": 0.9}),
    "building_fire": ("fire-bld-01-03", "zone-01", {"building_id": "bld-01-03", "smoke_detected": True, "temp_c": 96.0, "co2_ppm": 1336.0}),
    "unit_status": ("unit-amb1", "zone-03", {"unit_id": "amb1", "incident_id": "inc-0001", "state": "en_route"}),
}
