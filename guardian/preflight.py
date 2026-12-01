"""Offline pre-integration configuration gate for Guardian."""
from pathlib import Path
from src.config import load_settings


def fail(msg):
    raise SystemExit("PRECHECK FAILED: " + msg)

s = load_settings()
if s.quarantine_threshold < 1:
    fail("QUARANTINE_THRESHOLD must be >= 1")
if s.ack_quarantine_threshold < 1:
    fail("ACK_QUARANTINE_THRESHOLD must be >= 1")
if s.clock_skew_s <= 0:
    fail("CLOCK_SKEW_S must be > 0")
if s.brain_protocol_enabled:
    if not s.mqtt_host:
        fail("MQTT_HOST is required with BRAIN_PROTOCOL_ENABLED=true")
    if not s.mqtt_tls:
        fail("MQTT_TLS must stay enabled for the Brain profile")
    if not s.mqtt_ca or not Path(s.mqtt_ca).is_file():
        fail("MQTT_CA_FILE must point to the triplet CA")
    if not s.mqtt_username:
        fail("MQTT_USERNAME is required")
    if not s.mqtt_password_file or not Path(s.mqtt_password_file).is_file():
        fail("MQTT_PASSWORD_FILE must exist")
    if not s.twin_guardian_key:
        fail("TWIN_GUARDIAN_KEY_FILE/key is required")
    if not s.guardian_brain_key:
        fail("GUARDIAN_BRAIN_KEY_FILE/key is required")
    if not s.sensor_limits_file or not Path(s.sensor_limits_file).is_file():
        fail("SENSOR_LIMITS_FILE must exist")
    if not s.topic_out_verdict.startswith("guardian/") or not s.topic_out_quarantine.startswith("guardian/"):
        fail("Brain-profile output topics must remain inside guardian/#")
print("PRECHECK OK: Guardian configuration is internally ready for integration testing.")
