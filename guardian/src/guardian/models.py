"""Request bodies the Guardian accepts, as strict pydantic models, and the reading envelope's field list.

A reading itself is NOT parsed with pydantic on the way in: every dict must still get a verdict, even a
malformed one, so detect/schema.py checks it field by field and turns each defect into a reason. The
`Envelope` model below documents the exact shape (extra="forbid") and is used by tests and tools.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ENVELOPE_FIELDS = ("contract_version", "sensor_id", "sensor_type", "zone_id", "timestamp", "sequence_no", "value",
                   "sequence_reset", "hmac")
VERDICT_STATUSES = ("trusted", "untrusted", "unknown")
BRAIN_ACTIONS = ("dispatch_unit", "recall_unit", "broadcast_alert", "set_pump_state", "set_barrier_state")
CONTAINMENT_ACTIONS = ("quarantine_device", "isolate_sensor", "clear_quarantine")


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    contract_version: Literal["1.0"]
    sensor_id: str = Field(min_length=1, max_length=128)
    sensor_type: str
    zone_id: str
    timestamp: str
    sequence_no: int
    value: dict[str, Any]
    sequence_reset: bool
    hmac: str


class VerdictRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    sensor_id: str = Field(min_length=1, max_length=128)
    sequence_no: int | None = None


class ActuatorCall(BaseModel):
    """The City Brain's call, audited before it is forwarded. Unknown extra fields are ignored, not trusted."""
    model_config = ConfigDict(extra="ignore")
    call_id: str = Field(min_length=1, max_length=128)
    actuator_id: str | None = Field(default=None, max_length=128)
    action: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    zone_id: str | None = Field(default=None, max_length=64)
    requesting_layer: Literal["brain", "city_brain"]
    trust_ref: str | None = Field(default=None, max_length=64)
    justification: str | None = Field(default=None, max_length=1000)
    incident_id: str | None = Field(default=None, max_length=128)


class TrustRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    trust: bool
    reason: str = Field(default="operator decision", max_length=300)


class DeviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str
    reason: str = Field(default="operator decision", min_length=1, max_length=300)
