"""Containment policy and its delivery to the Twin.

Policy (per sensor, hysteresis):
  - an untrusted verdict on a VALIDLY SIGNED reading is a strike; GUARDIAN_CONTAIN_AFTER strikes within
    GUARDIAN_CONTAIN_WINDOW_S contain the sensor (`isolate_sensor`). Unsigned junk never counts: whoever lacks the
    Twin's key must not be able to get an honest sensor cut off by forging its id.
  - a validly signed reading with impossible physics (the forged-but-signed attack) contains at once.
  - after the hold (GUARDIAN_QUARANTINE_HOLD_S, doubled per relapse up to the max) we send clear_quarantine and the
    sensor is on PROBATION for GUARDIAN_PROBATION_READINGS readings; one bad reading re-contains it.
  - operator containment is never released automatically.
Delivery: POST {TWIN_URL}/tools/{action}, requesting_layer "guardian", trust_ref null, params {device_id}. A flow
meter is named by its water-level id; containing an id also covers the ids that start with it (cam-n2 covers
cam-n2-cctv). Calls go through a bounded queue retried with backoff while the Twin is down. The containment set is
persisted and reconciled with the Twin's GET /quarantine.
"""
from __future__ import annotations

import asyncio
import itertools
from collections import deque
from typing import Any, Callable

from guardian.detect import Finding
from guardian.trust.state import SensorRecord
from guardian.twin_client import TwinClient, TwinUnreachable

IMMEDIATE = {"physics_no_rain", "physics_fire_incoherent", "out_of_range", "tamper_duplicate",
             "water_jump", "congestion_jump", "aqi_spike", "rain_jump"}   # only when hard: gross or persistent
MODE = {"isolate_sensor": "isolated", "quarantine_device": "quarantined"}


def device_id(sensor_id: str) -> str:
    return "wl-" + sensor_id.removeprefix("flow-") if sensor_id.startswith("flow-") else sensor_id


class Containment:
    def __init__(self, rules: dict[str, Any], records: dict[str, SensorRecord], record: Callable[[str], SensorRecord],
                 twin: TwinClient, publish: Callable[..., Any], log: Any, clock: Callable[[], float], enabled: bool = True) -> None:
        self.rules, self.records, self.record, self.twin = rules, records, record, twin
        self.publish, self.log, self.clock, self.enabled = publish, log, clock, enabled
        self.contained: dict[str, dict[str, Any]] = {}       # device id -> {mode, since, hold_s, manual, reason}
        self.queue: deque[dict[str, Any]] = deque(maxlen=200)
        self.sent: deque[dict[str, Any]] = deque(maxlen=500)  # delivered calls with the Twin's answers
        self._ids = itertools.count(1)
        self._wake = asyncio.Event()
        self._lock = asyncio.Lock()        # the worker and an operator request may flush at the same time
        self.twin_up: bool | None = None
        self.dirty = False
        self.metrics: Any = None           # trust.metrics.Metrics, set by the Guardian (time to contain)

    # ---- queries ----
    def is_contained(self, sensor_id: str | None) -> bool:
        if not sensor_id:
            return False
        sid = device_id(sensor_id)
        return any(sid == d or sid.startswith(f"{d}-") for d in self.contained)

    def _covered(self, dev: str) -> list[SensorRecord]:
        flow = "flow-" + dev.removeprefix("wl-") if dev.startswith("wl-") else None
        return [r for sid, r in self.records.items() if sid == dev or sid.startswith(f"{dev}-") or sid == flow]

    # ---- policy ----
    def on_verdict(self, rec: SensorRecord, status: str, findings: list[Finding], hmac_ok: bool, now: float) -> None:
        if rec.state == "OVERRULED" or self.is_contained(rec.sensor_id):
            return
        if status == "trusted":
            if rec.state == "PROBATION":
                rec.probation_left -= 1
                if rec.probation_left <= 0:
                    self._set_state(rec, "HEALTHY", "probation passed")
            elif rec.state in ("SUSPECT", "STALE"):
                self._set_state(rec, "HEALTHY", "trusted again")
            return
        if not hmac_ok:
            return
        rec.untrusted_at.append(now)
        codes = {f.code for f in findings if f.hard}
        recent = [t for t in rec.untrusted_at if now - t <= self.rules["contain_window_s"]]
        if rec.state == "PROBATION":
            self.contain(rec.sensor_id, "isolate_sensor", f"relapse on probation: {_why(findings)}")
        elif codes & IMMEDIATE:
            self.contain(rec.sensor_id, "isolate_sensor", f"signed reading with impossible values: {_why(findings)}")
        elif len(recent) >= self.rules["contain_after"]:
            self.contain(rec.sensor_id, "isolate_sensor", f"{len(recent)} untrusted readings in "
                                                          f"{self.rules['contain_window_s']:.0f}s: {_why(findings)}")
        elif rec.state != "SUSPECT":
            self._set_state(rec, "SUSPECT", _why(findings))

    def _set_state(self, rec: SensorRecord, state: str, why: str) -> None:
        if rec.state == state:
            return
        old, rec.state = rec.state, state
        self.dirty = True
        self.log.emit("sensor_state", f"{rec.sensor_id}: {old} -> {state} ({why})"[:300], audit=True,
                      sensor_id=rec.sensor_id, old=old, new=state, why=why[:200])

    # ---- actions ----
    def contain(self, sensor_id: str, action: str, reason: str, manual: bool = False, zone_id: str | None = None) -> bool:
        """Contain a sensor (or station). False when it already was, or automatic containment is off."""
        if not manual and not self.enabled:
            return False
        dev = device_id(sensor_id)
        if dev in self.contained:
            return False
        rec = self.record(dev)
        rec.strikes += 1
        hold = min(self.rules["quarantine_hold_s"] * 2 ** (rec.strikes - 1), self.rules["quarantine_hold_max_s"])
        now = self.clock()
        self.contained[dev] = {"mode": MODE[action], "since": now, "hold_s": hold, "manual": manual, "reason": reason[:300]}
        for r in self._covered(dev) or [rec]:
            r.contained_mode, r.contained_since, r.hold_s, r.manual = MODE[action], now, hold, manual
            self._set_state(r, "CONTAINED", reason)
        if self.metrics is not None and not manual:
            self.metrics.contain_decided(dev, [r.sensor_id for r in self._covered(dev)] or [dev])
        self._enqueue(action, dev, reason, zone_id or rec.zone_id)
        self.publish("containment", f"{action} {dev}: {reason}"[:300], sensor_id=dev, zone_id=zone_id or rec.zone_id,
                     action=action, reason=reason[:300], hold_s=hold, manual=manual)
        self.log.emit("containment", f"{action} {dev} ({'operator' if manual else 'automatic'}): {reason}"[:300], audit=True,
                      action=action, device_id=dev, hold_s=hold, manual=manual)
        return True

    def release(self, sensor_id: str, reason: str, manual: bool = False) -> bool:
        dev = device_id(sensor_id)
        info = self.contained.pop(dev, None)
        self._enqueue("clear_quarantine", dev, reason, None)
        for r in self._covered(dev):
            r.contained_mode, r.contained_since = None, None
            r.untrusted_at.clear()
            r.prev_anomalies = frozenset()
            r.probation_left = 0 if manual else int(self.rules["probation_readings"])
            r.last_seen = self.clock()    # silence while contained is by design: liveness starts over
            self._set_state(r, "HEALTHY" if manual else "PROBATION", reason)
        self.publish("containment", f"clear_quarantine {dev}: {reason}"[:300], sensor_id=dev, action="clear_quarantine",
                     reason=reason[:300], manual=manual)
        self.log.emit("containment", f"clear_quarantine {dev}: {reason}"[:300], audit=True, action="clear_quarantine",
                      device_id=dev, manual=manual)
        self.dirty = True
        return info is not None

    def tick(self, now: float) -> None:
        """Release what has served its hold (never an operator's containment)."""
        for dev, info in list(self.contained.items()):
            if not info["manual"] and now - info["since"] >= info["hold_s"]:
                self.release(dev, f"hold of {info['hold_s']:.0f}s served, on probation")

    # ---- delivery ----
    def _enqueue(self, action: str, dev: str, reason: str, zone_id: str | None) -> None:
        call = {"call_id": f"gcall-{next(self._ids):05d}-{int(self.clock())}", "actuator_id": dev, "action": action,
                "params": {"device_id": dev}, "zone_id": zone_id, "requesting_layer": "guardian", "trust_ref": None,
                "justification": f"guardian: {reason}"[:500], "incident_id": None}
        if len(self.queue) == self.queue.maxlen:
            dropped = self.queue.popleft()
            self.log.emit("containment_dropped", f"containment queue full, dropped {dropped['action']} {dropped['actuator_id']}")
        self.queue.append(call)
        self._wake.set()

    async def flush(self) -> int:
        """Deliver what is queued, in order; stop at the first failure (kept for the next try). Returns how many went."""
        async with self._lock:
            return await self._flush()

    async def _flush(self) -> int:
        done = 0
        while self.queue:
            call = self.queue[0]
            try:
                reply = await self.twin.tool(call["action"], call)
            except TwinUnreachable as exc:
                self._twin_state(False, str(exc))
                return done
            if self.queue and self.queue[0] is call:
                self.queue.popleft()
            self._twin_state(True, "")
            self.sent.append({"call": call, "reply": reply})
            done += 1
            if self.metrics is not None and call["action"] in MODE:
                (self.metrics.contain_confirmed if reply.get("status") == "ok" else self.metrics.contain_refused)(call["actuator_id"])
            if reply.get("status") != "ok":
                if call["actuator_id"] in self.contained and "unknown_device" in str(reply.get("reason")):
                    self.contained[call["actuator_id"]]["twin_refused"] = True   # contained here only; reconcile keeps it
                self.publish("error", f"the Twin refused {call['action']} {call['actuator_id']}: {reply.get('reason')}"[:300],
                             sensor_id=call["actuator_id"], action=call["action"], reason=str(reply.get("reason"))[:200])
                self.log.emit("containment_refused", f"Twin refused {call['action']} {call['actuator_id']}: {reply.get('reason')}"[:300])
        return done

    def _twin_state(self, up: bool, error: str) -> None:
        if self.twin_up == up:
            return
        self.twin_up = up
        summary = "the Twin is reachable" if up else f"the Twin is unreachable: {error}"
        self.publish("system" if up else "error", summary[:300], reachable=up, queued=len(self.queue))
        self.log.emit("twin_reachable" if up else "twin_unreachable", summary[:300], queued=len(self.queue))

    async def run(self) -> None:
        """Forever: deliver the queue, backing off while the Twin is down."""
        pause = 1.0
        while True:
            self._wake.clear()
            try:
                await self.flush()
            except Exception as exc:  # noqa: BLE001 - the delivery loop must outlive any one failure
                self.log.emit("containment_worker_error", f"containment delivery failed: {type(exc).__name__}: {exc}"[:300])
            if self.queue:
                await asyncio.sleep(pause)
                pause = min(pause * 2, 30.0)
            else:
                pause = 1.0
                try:
                    await asyncio.wait_for(self._wake.wait(), timeout=5.0)
                except asyncio.TimeoutError:
                    pass

    async def reconcile(self) -> None:
        """Align with the Twin's view: what it no longer holds (a new run clears all) goes on probation; what it holds
        that we did not know of is adopted (a Guardian restart without its state)."""
        try:
            twin_view = await self.twin.quarantine()
        except TwinUnreachable as exc:
            self._twin_state(False, str(exc))
            return
        self._twin_state(True, "")
        pending = {c["actuator_id"] for c in self.queue}
        for dev in list(self.contained):
            if dev not in twin_view and dev not in pending and not self.contained[dev].get("twin_refused"):
                info = self.contained.pop(dev)
                for r in self._covered(dev):
                    r.contained_mode = None
                    r.last_seen = self.clock()
                    r.probation_left = int(self.rules["probation_readings"])
                    self._set_state(r, "PROBATION", "the Twin no longer holds it")
                self.log.emit("containment_reconciled", f"{dev} was released by the Twin ({info['mode']}); on probation",
                              device_id=dev)
                self.dirty = True
        for dev, mode in twin_view.items():
            if dev not in self.contained and not any(c["action"] == "clear_quarantine" and c["actuator_id"] == dev for c in self.queue):
                self.contained[dev] = {"mode": mode, "since": self.clock(), "hold_s": self.rules["quarantine_hold_s"],
                                       "manual": False, "reason": "held by the Twin (reconciled)"}
                for r in self._covered(dev) or [self.record(dev)]:
                    r.contained_mode = mode
                    self._set_state(r, "CONTAINED", "held by the Twin (reconciled)")
                self.log.emit("containment_reconciled", f"{dev} is held by the Twin ({mode}); adopted", device_id=dev)
                self.dirty = True

    # ---- persistence ----
    def snapshot(self) -> dict[str, Any]:
        return {"contained": self.contained, "queue": list(self.queue)}

    def restore(self, data: dict[str, Any]) -> None:
        self.contained.update(data.get("contained") or {})
        for call in data.get("queue") or []:
            self.queue.append(call)
        for dev, info in self.contained.items():
            rec = self.record(dev)
            rec.contained_mode, rec.contained_since, rec.hold_s, rec.manual = info["mode"], info["since"], info["hold_s"], info["manual"]
            rec.state = "CONTAINED"


def _why(findings: list[Finding]) -> str:
    hard = [f for f in findings if f.hard] or findings
    return "; ".join(f.code for f in hard[:3]) or "untrusted"
