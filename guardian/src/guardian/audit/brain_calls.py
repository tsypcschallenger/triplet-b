"""The audit of the City Brain's actuator calls (POST /v1/actuator-calls) before they reach the Twin.

Checks, in order; the first hard failure denies the call and nothing reaches the Twin:
  1. schema and action (dispatch_unit, recall_unit, broadcast_alert, set_pump_state, set_barrier_state)
  2. trust_ref: present, known, `trusted`, not older than GUARDIAN_TRUST_REF_GRACE_S (tighter under RED)
  3. the sensor behind trust_ref is not contained (under RED: it must also be HEALTHY)
  4. dispatch_unit: the target station is not quarantined; set_pump_state on: the latest trusted level makes a
     pump plausible (warn, deny with GUARDIAN_STRICT_PUMP_CHECK=1)
  5. rate limits per action and per zone, per minute; a station flooded with dispatches far over its limit is
     quarantined (GUARDIAN_QUARANTINE_ABUSED_STATION)
  6. idempotency: the same call_id gets the first answer back; the same call_id with another body is denied
Allowed calls are forwarded unchanged to POST {TWIN_URL}/tools/{action} (requesting_layer "brain") and the
Twin's answer is returned as it is, plus an additive `audit` block.
"""
from __future__ import annotations

import hashlib
import json
from collections import deque
from typing import Any, Callable

from guardian.models import BRAIN_ACTIONS, ActuatorCall
from guardian.trust.state import BoundedMap
from guardian.twin_client import TwinUnreachable

RATE_KEYS = {"dispatch_unit": "dispatch_per_min", "recall_unit": "recall_per_min", "broadcast_alert": "broadcast_per_min",
             "set_pump_state": "pump_per_min", "set_barrier_state": "barrier_per_min"}


class BrainCallAudit:
    def __init__(self, guardian: Any) -> None:
        self.g = guardian
        self.answers: BoundedMap = BoundedMap(5000)              # call_id -> (body digest, answer)
        self.history: deque[tuple[float, str, str | None, str | None]] = deque(maxlen=5000)   # (ts, action, zone, station)
        self.records: deque[dict[str, Any]] = deque(maxlen=500)
        self.attempts: deque[tuple[float, str, str | None]] = deque(maxlen=5000)   # every audited call that got to the rate check

    def _deny(self, checks: list[dict[str, Any]], code: str, message: str) -> None:
        checks.append({"check": code, "ok": False, "detail": message})

    async def handle(self, raw: Any) -> dict[str, Any]:
        g, now = self.g, self.g.clock()
        checks: list[dict[str, Any]] = []
        try:
            call = ActuatorCall.model_validate(raw)
        except Exception as exc:   # noqa: BLE001 - pydantic's ValidationError; message only, no trace
            msg = str(exc).splitlines()[0][:200] if str(exc) else "invalid call"
            return self._finish(None, raw, checks + [{"check": "schema", "ok": False, "detail": msg}], "schema_invalid", msg, now)
        digest = hashlib.sha256(json.dumps(call.model_dump(), sort_keys=True, default=str).encode()).hexdigest()
        if call.call_id in self.answers:
            first_digest, answer = self.answers[call.call_id]
            if first_digest == digest:
                return {**answer, "audit": {**answer.get("audit", {}), "replayed": True}}
            return self._finish(call, raw, [{"check": "idempotency", "ok": False, "detail": "call_id reused with another body"}],
                                "call_id_conflict", "call_id already used for a different call", now, remember=False)
        checks.append({"check": "schema", "ok": True})
        denial = self._audit(call, checks, now)
        if denial:
            return self._finish(call, raw, checks, denial[0], denial[1], now, digest=digest)
        forward = {"call_id": call.call_id, "actuator_id": call.actuator_id, "action": call.action, "params": call.params,
                   "zone_id": call.zone_id, "requesting_layer": "brain", "trust_ref": call.trust_ref,
                   "justification": call.justification, "incident_id": call.incident_id}
        self.history.append((now, call.action, call.zone_id, self._station(call)))
        try:
            reply = await g.twin.tool(call.action, forward)
        except TwinUnreachable as exc:
            g.bus.publish("error", f"forwarding {call.action} {call.call_id} failed: the Twin is unreachable",
                          actuator_id=call.actuator_id, zone_id=call.zone_id, call_id=call.call_id, error=str(exc)[:200])
            reply = {"status": "rejected", "reason": "twin_unreachable"}
        if call.action == "dispatch_unit" and reply.get("status") == "ok":
            g.memory.note_dispatch(call.incident_id or call.params.get("incident_id"), now)
            g.memory.note_dispatch(reply.get("current_state", {}).get("incident_id") if isinstance(reply.get("current_state"), dict) else None, now)
        answer = {**reply, "audit": {"decision": "allowed", "checks": checks, "call_id": call.call_id}}
        self.answers[call.call_id] = (digest, answer)
        self._record(call, "allowed", checks, reply, now)
        return answer

    def _audit(self, call: ActuatorCall, checks: list[dict[str, Any]], now: float) -> tuple[str, str] | None:
        g, rules = self.g, self.g.settings.rules
        red = g.threat.level == "RED"
        if call.action not in BRAIN_ACTIONS:
            self._deny(checks, "action", f"{call.action} is not an action the Brain may ask for")
            return "unsupported_action", f"{call.action[:40]} is not one of {list(BRAIN_ACTIONS)}"
        checks.append({"check": "action", "ok": True})
        if not call.trust_ref:
            self._deny(checks, "trust_ref", "missing")
            return "trust_ref_missing", "every Brain action must name the verdict that justifies it"
        verdict = g.verdicts_by_id.get(call.trust_ref)
        if verdict is None:
            self._deny(checks, "trust_ref", "unknown")
            return "trust_ref_unknown", f"no verdict {call.trust_ref[:40]} was issued by this Guardian"
        if verdict["status"] != "trusted":
            self._deny(checks, "trust_ref", f"verdict is {verdict['status']}")
            return "trust_ref_untrusted", f"{call.trust_ref} is {verdict['status']}: {'; '.join(verdict['reasons'][:2])}"[:300]
        grace = rules["red_trust_ref_grace_s"] if red else rules["trust_ref_grace_s"]
        age = now - g.issued_at.get(call.trust_ref, 0.0)
        if age > grace:
            self._deny(checks, "trust_ref", f"{age:.0f}s old")
            return "trust_ref_expired", f"{call.trust_ref} is {age:.0f}s old (limit {grace:.0f}s{' under RED' if red else ''})"
        checks.append({"check": "trust_ref", "ok": True, "detail": f"{call.trust_ref} trusted, {age:.0f}s old"})
        sensor = verdict["reading_ref"]["sensor_id"]
        if g.containment.is_contained(sensor):
            self._deny(checks, "trust_ref_sensor", f"{sensor} is contained")
            return "trust_ref_sensor_contained", f"the sensor behind {call.trust_ref} ({sensor}) is contained"
        rec = g.records.get(sensor)
        if red and rules["red_require_healthy_sensor"] and rec is not None and rec.state not in ("HEALTHY",):
            self._deny(checks, "trust_ref_sensor", f"{sensor} is {rec.state} under RED")
            return "trust_ref_sensor_not_healthy", f"threat level RED: {sensor} must be HEALTHY, it is {rec.state}"
        checks.append({"check": "trust_ref_sensor", "ok": True})
        station = self._station(call)
        if call.action == "dispatch_unit":
            if station and g.containment.is_contained(station):
                self._deny(checks, "station", f"{station} is quarantined")
                return "station_quarantined", f"{station} is quarantined by the Guardian"
            checks.append({"check": "station", "ok": True, "detail": station})
        if call.action == "set_pump_state" and str(call.params.get("state")) == "on":
            pump = call.params.get("pump_id")
            level_sensor = g.topology.level_sensor_for_pump(pump) if pump else (sensor if sensor.startswith("wl-") else None)
            level = g.memory.latest_value(level_sensor) if level_sensor else None
            plausible = level is not None and level.get("level_m", 0) >= rules["pump_min_level_m"]
            if not plausible:
                detail = f"latest trusted level at {level_sensor or 'unknown gauge'}: {level.get('level_m') if level else 'none'}"
                if g.settings.strict_pump_check:
                    self._deny(checks, "pump_plausible", detail)
                    return "pump_implausible", f"no trusted water level justifies a pump ({detail})"
                checks.append({"check": "pump_plausible", "ok": True, "warning": detail})
            else:
                checks.append({"check": "pump_plausible", "ok": True})
        limit = rules[RATE_KEYS[call.action]]
        self.attempts.append((now, call.action, station))
        same = sum(1 for t, a, _, _ in self.history if a == call.action and now - t <= 60)
        if same >= limit:
            self._deny(checks, "rate", f"{same} {call.action} in the last minute")
            tries = sum(1 for t, a, s in self.attempts if a == call.action and s == station and now - t <= 60)
            if station and rules["quarantine_abused_station"] and tries >= 2 * limit:
                g.containment.contain(station, "quarantine_device", f"dispatch flood: {tries} dispatches to {station} in a minute",
                                      zone_id=call.zone_id)
            return "rate_limited", f"{call.action}: {same} calls in the last minute (limit {limit})"
        zone_n = sum(1 for t, _, z, _ in self.history if z == call.zone_id and now - t <= 60)
        if call.zone_id and zone_n >= rules["zone_actions_per_min"]:
            self._deny(checks, "zone_rate", f"{zone_n} actions in {call.zone_id}")
            return "rate_limited", f"{zone_n} actions in {call.zone_id} in the last minute (limit {rules['zone_actions_per_min']})"
        checks.append({"check": "rate", "ok": True})
        return None

    def _station(self, call: ActuatorCall) -> str | None:
        if call.action != "dispatch_unit":
            return None
        named = call.params.get("station_id") or (call.actuator_id if (call.actuator_id or "").startswith("dispatch-") else None)
        return self.g.topology.station_actuator(str(named)) if named else None

    def _finish(self, call: ActuatorCall | None, raw: Any, checks: list[dict[str, Any]], code: str, message: str, now: float,
                digest: str | None = None, remember: bool = True) -> dict[str, Any]:
        call_id = call.call_id if call else (raw.get("call_id") if isinstance(raw, dict) else None)
        answer = {"status": "rejected", "reason": f"{code}: {message}"[:400],
                  "audit": {"decision": "denied", "checks": checks, "call_id": call_id}}
        if call is not None and remember and digest:
            self.answers[call.call_id] = (digest, answer)
        self.g.threat.note_denied(now)
        self._record(call, "denied", checks, answer, now, raw=raw, code=code)
        return answer

    def _record(self, call: ActuatorCall | None, decision: str, checks: list[dict[str, Any]], reply: dict[str, Any], now: float,
                raw: Any = None, code: str | None = None) -> None:
        g = self.g
        action = call.action if call else (raw.get("action") if isinstance(raw, dict) else None)
        entry = {"_t": now, "call_id": call.call_id if call else None, "action": action, "decision": decision,
                 "trust_ref": call.trust_ref if call else None, "zone_id": call.zone_id if call else None,
                 "actuator_id": call.actuator_id if call else None, "reason": reply.get("reason"), "twin_status": reply.get("status")}
        self.records.append(entry)
        summary = (f"Brain call {entry['call_id']} {action} {decision}" + (f": {reply.get('reason')}" if decision == "denied" else
                   f", Twin answered {reply.get('status')}"))[:300]
        g.bus.publish("alert" if decision == "denied" else "action", summary, zone_id=entry["zone_id"], actuator_id=entry["actuator_id"],
                      call_id=entry["call_id"], action=action, decision=decision, reason=reply.get("reason"), checks=checks)
        g.log.emit("brain_call_" + decision, summary, audit=True, call_id=entry["call_id"], action=action, code=code,
                   trust_ref=entry["trust_ref"], checks=checks)
