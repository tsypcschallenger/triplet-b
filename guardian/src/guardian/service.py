"""The Guardian itself: judges each reading through the detection pipeline, keeps the verdicts queryable,
applies the consequences (sensor state, containment, threat level) and tells the timeline. The HTTP layer
(api/*) is thin on top of this object; tests drive it directly with a fake clock and a stub Twin.

The order on each reading is the contract's: the verdict is stored and indexed by (sensor_id, sequence_no)
and by verdict_id BEFORE the HTTP answer goes out, and the timeline gets a `reading` event before the
`verdict` event (the Twin learns each sensor's type from the first).
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

import httpx

from guardian.audit.brain_calls import BrainCallAudit
from guardian.audit.log import EventLog, iso
from guardian.bus import Bus
from guardian.config import Settings
from guardian.detect import Context, Finding, authenticity, behaviour, dynamics, freshness, liveness, physics, ranges, schema, scoring
from guardian.registry import Registry
from guardian.signing import sign_verdict
from guardian.topology import Topology, load_cache, save_cache
from guardian.trust.containment import Containment
from guardian.trust.metrics import Metrics
from guardian.trust.state import BoundedMap, CityMemory, SensorRecord, payload_digest
from guardian.trust.threat import Threat
from guardian.twin_client import TwinClient, TwinUnreachable

log = logging.getLogger("guardian")
ANOMALY_STAGES = ("dynamics", "physics")


class Guardian:
    def __init__(self, settings: Settings, clock: Callable[[], float] = time.time,
                 twin_transport: httpx.AsyncBaseTransport | None = None, brain_transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings, self.clock = settings, clock
        self.rules = settings.rules
        self.registry = Registry.load(Path(settings.config_dir) / "registry.json")
        self.topology = Topology()
        self.memory = CityMemory(self.rules)
        self.records: dict[str, SensorRecord] = {}
        self.log = EventLog(settings.log_dir, clock)
        self.bus = Bus(clock)
        self.twin = TwinClient(settings.twin_url, settings.twin_tools_api_key, settings.http_timeout_s, twin_transport)
        self.containment = Containment(self.rules, self.records, self.record, self.twin, self.bus.publish, self.log, clock,
                                       enabled=settings.auto_contain)
        self.metrics = Metrics(clock)
        self.containment.metrics = self.metrics
        self.threat = Threat(self.rules, self._threat_changed)
        self.audit = BrainCallAudit(self)
        self.verdicts_by_key: BoundedMap = BoundedMap(max(20000, settings.verdict_index_size))
        self.verdicts_by_id: BoundedMap = BoundedMap(max(20000, settings.verdict_index_size))
        self.issued_at: BoundedMap = BoundedMap(max(20000, settings.verdict_index_size))
        self.latest_by_sensor: dict[str, str] = {}
        self.recent: deque[dict[str, Any]] = deque(maxlen=300)
        self.verdict_log: deque[dict[str, Any]] = deque(maxlen=500)
        self.counter = itertools.count(1)
        self._counter_floor = 0
        self.stats = {"readings": 0, "untrusted": 0, "errors": 0}
        self._pending = {"count": 0, "untrusted": 0, "last": 0.0}
        self._dirty = False
        self._topology_refresh_at = 0.0
        self._push_queue: asyncio.Queue | None = None
        self._brain_transport = brain_transport
        self._push_failed_at = 0.0
        self._topology_refresh_wanted = False
        self.started = clock()
        self._restore()
        if settings.brain_events_url:
            self.bus.listeners.append(self._queue_push)

    # ------------------------------------------------------------------ records
    def record(self, sensor_id: str) -> SensorRecord:
        rec = self.records.get(sensor_id)
        if rec is None:
            rec = self.records[sensor_id] = SensorRecord(sensor_id)
            known = self.topology.sensors.get(sensor_id)
            if known:
                rec.sensor_type, rec.zone_id = known["type"], known["zone_id"]
            elif sensor_id.startswith("dispatch-"):
                rec.sensor_type, rec.zone_id = "station", (self.topology.stations.get(sensor_id) or {}).get("zone_id")
        return rec

    def _trackable(self, sensor_id: Any) -> bool:
        """Only ids that look like a real sensor get a record: junk ids must not grow memory."""
        return isinstance(sensor_id, str) and (sensor_id in self.records or self.registry.type_for_id(sensor_id) is not None)

    # ------------------------------------------------------------------ judging
    def judge(self, item: dict[str, Any], label: str | None = None, arrived: float | None = None) -> dict[str, Any]:
        """`label` (`attack:<id>` from a test tool) feeds the detection-quality figures only, never the verdict."""
        now = self.clock()
        sid = item.get("sensor_id")
        rec = self.records.get(sid) if isinstance(sid, str) else None
        ctx = Context(now=now, rules=self.rules, registry=self.registry, topology=self.topology, memory=self.memory,
                      sensor=rec, strict_unit_check=self.settings.strict_unit_check)
        try:
            ctx.extra["payload_hash"] = payload_digest(item)
        except (TypeError, ValueError):
            ctx.extra["payload_hash"] = None
        findings: list[Finding] = []
        stage_codes: dict[str, set[str]] = {}
        findings += schema.check(item, ctx)
        findings += authenticity.check(item, ctx, self.settings.twin_hmac_key)
        if isinstance(item.get("sequence_no"), int) and isinstance(sid, str):
            findings += freshness.check(item, ctx)
        for name, stage in (("ranges", ranges), ("dynamics", dynamics), ("physics", physics), ("behaviour", behaviour)):
            got = stage.check(item, ctx)
            stage_codes[name] = {f.code for f in got}
            if name == "dynamics":
                ctx.extra["dynamics_codes"] = stage_codes[name]
            findings += got
        if isinstance(sid, str) and ctx.hmac_ok and self.containment.is_contained(sid):
            findings.append(Finding("contained_sensor_reporting", f"{sid} is contained: the Twin no longer sends its readings", hard=True))
        if rec is not None and rec.overruled:
            findings.append(Finding("overruled", f"marked untrusted by the operator: {rec.overruled}", hard=True))
        status, score, reasons = scoring.score(findings, self.rules["trust_threshold"])
        verdict = self._issue(sid, item.get("sequence_no"), status, score, reasons, now)
        self._apply(item, ctx, rec, verdict, findings, stage_codes, now)
        sid_s = sid if isinstance(sid, str) else None
        self.metrics.note(sid_s, label, status == "trusted", verdict, self._trackable(sid_s), arrived)
        return verdict

    def _issue(self, sid: Any, seq: Any, status: str, score: float, reasons: list[str], now: float) -> dict[str, Any]:
        number = next(self.counter) + self._counter_floor
        verdict = {"verdict_id": f"verdict-{number:05d}",
                   "reading_ref": {"sensor_id": sid if isinstance(sid, str) else None,
                                   "sequence_no": seq if isinstance(seq, int) and not isinstance(seq, bool) else None},
                   "status": status, "trust_score": score, "reasons": reasons, "ts": iso(now),
                   "expires_at": iso(now + self.rules["verdict_ttl_s"])}
        verdict = sign_verdict(verdict, self.settings.guardian_hmac_key)
        self.verdicts_by_id[verdict["verdict_id"]] = verdict
        self.issued_at[verdict["verdict_id"]] = now
        ref = verdict["reading_ref"]
        if ref["sensor_id"] is not None and ref["sequence_no"] is not None:
            key = (ref["sensor_id"], ref["sequence_no"])
            # a replay must not overwrite the verdict the Brain already holds for the original reading
            if key not in self.verdicts_by_key or status == "trusted":
                self.verdicts_by_key[key] = verdict
        if ref["sensor_id"] is not None and self._trackable(ref["sensor_id"]):
            self.latest_by_sensor[ref["sensor_id"]] = verdict["verdict_id"]
        self.verdict_log.append(verdict)
        return verdict

    def _apply(self, item: dict[str, Any], ctx: Context, rec: SensorRecord | None, verdict: dict[str, Any],
               findings: list[Finding], stage_codes: dict[str, set[str]], now: float) -> None:
        sid, status = item.get("sensor_id"), verdict["status"]
        trusted = status == "trusted"
        stype = ctx.stype.name if ctx.stype else (item.get("sensor_type") if isinstance(item.get("sensor_type"), str) else None)
        self.stats["readings"] += 1
        self.stats["untrusted"] += 0 if trusted else 1
        if self._trackable(sid):
            rec = rec or self.record(sid)
            rec.sensor_type = rec.sensor_type or stype
            rec.zone_id = item.get("zone_id") if isinstance(item.get("zone_id"), str) and not rec.zone_id else rec.zone_id
            rec.last_seen = now
            if ctx.hmac_ok and ctx.schema_ok:
                rec.last_signed_ts = ctx.ts
                rec.fast_strikes = rec.fast_strikes + 1 if "sensor_flooding" in stage_codes.get("behaviour", ()) else 0
                if ctx.extra.get("payload_hash") and item.get("sequence_reset") is not True:
                    self.memory.remember_signed(item, rec.epoch, ctx.extra["payload_hash"])
                if stype == "emergency_call":
                    self.memory.remember_call(item, ctx.ts)
                rec.prev_anomalies = frozenset(set().union(*(stage_codes.get(s, set()) for s in ANOMALY_STAGES)))
            if trusted:
                if item.get("sequence_reset") is True and rec.last_seq is not None:
                    rec.resets.append(ctx.ts)
                    rec.epoch += 1
                if item.get("sequence_reset") is True and ctx.extra.get("payload_hash"):
                    self.memory.remember_signed(item, rec.epoch, ctx.extra["payload_hash"])
                rec.last_seq, rec.last_ts = item["sequence_no"], ctx.ts
                rec.last_value, rec.last_value_ts = dict(item["value"]), ctx.ts
                self.memory.remember_trusted(stype, item, ctx.ts, self.rules)
                self._dirty = True
            if rec.state == "STALE":
                rec.stale_since = None
                self.containment._set_state(rec, "HEALTHY", "reporting again")
                self.bus.publish("system", f"{sid} is reporting again", sensor_id=sid, zone_id=rec.zone_id, stale=False)
            rec.last_status, rec.last_score, rec.last_verdict_id = status, verdict["trust_score"], verdict["verdict_id"]
            self.containment.on_verdict(rec, status, findings, ctx.hmac_ok, now)
        signature = None
        if not trusted:
            hard = [f.code for f in findings if f.hard]
            signature = (hard[0] if ctx.hmac_ok else "hmac_invalid") if hard else None
        self.threat.note_verdict(now, not trusted, signature)
        self.recent.append({"reading": item, "verdict": verdict})
        zone = item.get("zone_id") if isinstance(item.get("zone_id"), str) else None
        sid_s = sid if isinstance(sid, str) else None
        if ctx.schema_ok and ctx.hmac_ok:
            self.bus.publish("reading", f"{stype} {sid_s} #{item.get('sequence_no')}", sensor_id=sid_s, zone_id=zone,
                             sensor_type=stype, sequence_no=item.get("sequence_no"), value=item.get("value"))
        self.bus.publish("verdict", f"{verdict['verdict_id']} {status} for {stype} {sid_s}", sensor_id=sid_s, zone_id=zone,
                         status=status, trust_score=verdict["trust_score"], verdict_id=verdict["verdict_id"],
                         reasons=verdict["reasons"], sequence_no=verdict["reading_ref"]["sequence_no"], sensor_type=stype)
        periodic = stype in self.registry.periodic_types()
        if not trusted:
            self.log.emit("reading_untrusted", f"UNTRUSTED {stype} {sid_s}: {'; '.join(verdict['reasons'])}"[:500],
                          verdict_id=verdict["verdict_id"], sensor_id=sid_s, reasons=verdict["reasons"], trust_score=verdict["trust_score"])
        elif not periodic:
            self.log.emit("verdict_issued", f"{verdict['verdict_id']} trusted for {stype} {sid_s}", verdict_id=verdict["verdict_id"],
                          sensor_id=sid_s, trust_score=verdict["trust_score"])
        if any(f.code == "unregistered_sensor" for f in findings):
            self._topology_refresh_wanted = True
        self._pending["count"] += 1
        self._pending["untrusted"] += 0 if trusted else 1

    def schema_error(self) -> None:
        self.stats["errors"] += 1
        self.bus.publish("error", "a reading that is not a JSON object was refused (schema_invalid)")

    def after_batch(self) -> None:
        now = self.clock()
        if now - self._pending["last"] >= 1.0 and self._pending["count"]:
            self.log.emit("readings_verified", f"verified {self._pending['count']} Twin readings ({self._pending['untrusted']} untrusted)",
                          count=self._pending["count"], untrusted=self._pending["untrusted"])
            self._pending.update(count=0, untrusted=0, last=now)
        self.threat.evaluate(now, len(self.containment.contained))

    # ------------------------------------------------------------------ verdict lookups
    def verdict_for(self, sensor_id: str, sequence_no: int | None) -> dict[str, Any]:
        if sequence_no is None:
            vid = self.latest_by_sensor.get(sensor_id)
            found = self.verdicts_by_id.get(vid) if vid else None
        else:
            found = self.verdicts_by_key.get((sensor_id, sequence_no))
        if found is not None:
            return found
        now = self.clock()
        number = next(self.counter) + self._counter_floor
        return {"verdict_id": f"verdict-{number:05d}", "reading_ref": {"sensor_id": sensor_id, "sequence_no": sequence_no},
                "status": "unknown", "trust_score": 0.0, "reasons": ["no_verdict"], "ts": iso(now), "expires_at": iso(now)}

    # ------------------------------------------------------------------ operator
    def overrule(self, sensor_id: str, trust: bool, reason: str) -> dict[str, Any]:
        rec = self.record(sensor_id)
        if trust:
            rec.overruled = None
            rec.last_seq = rec.last_ts = None        # re-baseline: the next signed reading starts the sequence again
            rec.last_value = None
            self.containment._set_state(rec, "HEALTHY", f"operator: {reason}")
            self.log.emit("sensor_trust_restored", f"operator: {sensor_id} is judged normally again", audit=True, sensor_id=sensor_id)
        else:
            rec.overruled = reason
            self.containment._set_state(rec, "OVERRULED", f"operator: {reason}")
            self.log.emit("sensor_marked_untrusted", f"operator: {sensor_id} untrusted, {reason}", audit=True, sensor_id=sensor_id, reason=reason)
        self.bus.publish("system", f"operator: {sensor_id} {'trusted again' if trust else 'marked untrusted'} ({reason})"[:300],
                         sensor_id=sensor_id, overruled=rec.overruled)
        self._dirty = True
        return {"sensor_id": sensor_id, "overruled": rec.overruled}

    def sensors_view(self, twin_view: dict[str, str] | None = None) -> list[dict[str, Any]]:
        ids = set(self.records) | {s for s in self.topology.sensors}
        rows = []
        for sid in sorted(ids):
            rec = self.records.get(sid)
            if rec is None:
                known = self.topology.sensors[sid]
                row = {"sensor_id": sid, "type": known["type"], "zone_id": known["zone_id"], "state": "NOT_SEEN", "sequence_no": None,
                       "last_seen": None, "trust": None, "trust_score": None, "verdict_id": None, "overruled": None, "contained": None}
            else:
                row = rec.view()
                row["last_seen"] = iso(rec.last_seen) if rec.last_seen else None
            row["cut_off"] = (twin_view or {}).get(sid) or (row["contained"] if twin_view is None else None)
            rows.append(row)
        return rows

    # ------------------------------------------------------------------ threat / liveness
    def _threat_changed(self, old: str, new: str, detail: dict[str, Any]) -> None:
        summary = f"threat level {old} -> {new}"
        self.bus.publish("system", summary, threat=new, previous=old, **{k: v for k, v in detail.items() if k != "level"})
        self.log.emit("threat_level", summary, audit=True, previous=old, level=new, detail=detail)
        if new != "GREEN":
            self.bus.publish("alert", f"Guardian threat level {new}: treat unverified data with care", threat=new)

    def liveness_tick(self) -> None:
        now = self.clock()
        if now - self.started < self.rules["stale_grace_s"]:
            return
        for rec, silent in liveness.stale_sensors(self.records.values(), now, self.registry, self.rules):
            rec.stale_since = now
            self.containment._set_state(rec, "STALE", f"silent for {silent:.0f}s")
            self.bus.publish("system", f"{rec.sensor_id} is stale: no reading for {silent:.0f}s", sensor_id=rec.sensor_id,
                             zone_id=rec.zone_id, stale=True, silent_s=round(silent, 1))
            self.bus.publish("alert", f"degraded data: {rec.sensor_type} {rec.sensor_id} silent for {silent:.0f}s (not contained)",
                             sensor_id=rec.sensor_id, zone_id=rec.zone_id, stale=True)
            self.log.emit("sensor_stale", f"{rec.sensor_id} stale after {silent:.0f}s of silence", sensor_id=rec.sensor_id)
        self.containment.tick(now)
        self.threat.evaluate(now, len(self.containment.contained))

    # ------------------------------------------------------------------ topology
    def load_topology(self, raw: dict[str, Any], source: str) -> None:
        self.topology = Topology.from_twin(raw, self.registry, source)
        for sid, rec in self.records.items():
            known = self.topology.sensors.get(sid)
            if known:
                rec.sensor_type, rec.zone_id = known["type"], known["zone_id"]
        self.log.emit("topology_loaded", f"topology from {source}: {len(self.topology.sensors)} sensors, {len(self.topology.zones)} zones",
                      source=source, sensors=len(self.topology.sensors))

    async def fetch_topology(self) -> bool:
        try:
            raw = await self.twin.topology()
        except TwinUnreachable as exc:
            self.log.emit("topology_unavailable", f"cannot read the Twin's topology: {exc}"[:300])
            return False
        save_cache(self.settings.state_dir, raw)
        self.load_topology(raw, "twin")
        return True

    async def topology_loop(self) -> None:
        pause = 1.0
        while not await self.fetch_topology():
            await asyncio.sleep(pause)
            pause = min(pause * 2, 30.0)
        while True:
            await asyncio.sleep(2.0)
            if self._topology_refresh_wanted and self.clock() - self._topology_refresh_at > 30:
                self._topology_refresh_wanted = False
                self._topology_refresh_at = self.clock()
                await self.fetch_topology()

    # ------------------------------------------------------------------ Brain timeline push (optional)
    def _queue_push(self, message: dict[str, Any]) -> None:
        if self._push_queue is None or message["type"] == "reading":
            return
        if message["type"] == "verdict" and message["data"].get("status") == "trusted":
            return
        try:
            self._push_queue.put_nowait(message)
        except asyncio.QueueFull:
            pass

    async def push_loop(self) -> None:
        self._push_queue = asyncio.Queue(maxsize=1000)
        headers = {"Authorization": f"Bearer {self.settings.push_token}"} if self.settings.push_token else {}
        async with httpx.AsyncClient(timeout=2.0, transport=self._brain_transport) as client:
            while True:
                message = await self._push_queue.get()
                event = {"specversion": "1.0", "type": f"guardian.{message['type']}", "source": "guardian",
                         "id": f"g-{next(self.counter) + self._counter_floor}", "time": message["ts"],
                         "datacontenttype": "application/json", "data": message}
                try:
                    resp = await client.post(self.settings.brain_events_url, json=event, headers=headers)
                    failed = resp.status_code >= 400
                except httpx.HTTPError:
                    failed = True
                if failed and self.clock() - self._push_failed_at > 60:
                    self._push_failed_at = self.clock()
                    self.log.emit("brain_push_failed", f"cannot push events to {self.settings.brain_events_url} (the Brain may be down)")

    # ------------------------------------------------------------------ persistence
    def _state_path(self) -> Path | None:
        return Path(self.settings.state_dir) / "guardian-state.json" if self.settings.state_dir else None

    def save_state(self) -> None:
        path = self._state_path()
        if path is None:
            return
        data = {"saved_at": self.clock(), "verdict_counter": next(self.counter) + self._counter_floor,
                "sensors": {sid: {"last_seq": r.last_seq, "last_ts": r.last_ts, "overruled": r.overruled, "strikes": r.strikes,
                                  "type": r.sensor_type, "zone_id": r.zone_id}
                            for sid, r in self.records.items() if r.last_seq is not None or r.overruled or r.strikes},
                "memory": self.memory.snapshot(), "containment": self.containment.snapshot()}
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, default=str), encoding="utf-8")
            tmp.replace(path)
            self._dirty = self.containment.dirty = False
        except OSError as exc:
            log.error("cannot save state to %s: %s", path, exc)

    def _restore(self) -> None:
        cached = load_cache(self.settings.state_dir)
        if cached:
            self.load_topology(cached, "cache")
        path = self._state_path()
        if path is None or not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.error("cannot read state %s: %s", path, exc)
            return
        self._counter_floor = int(data.get("verdict_counter", 0))
        for sid, s in (data.get("sensors") or {}).items():
            rec = self.record(sid)
            rec.last_seq, rec.last_ts, rec.overruled = s.get("last_seq"), s.get("last_ts"), s.get("overruled")
            rec.strikes = int(s.get("strikes") or 0)
            rec.sensor_type = rec.sensor_type or s.get("type")
            rec.zone_id = rec.zone_id or s.get("zone_id")
            if rec.overruled:
                rec.state = "OVERRULED"
        self.memory.restore(data.get("memory") or {})
        self.containment.restore(data.get("containment") or {})
        self.log.emit("state_restored", f"restored {len(data.get('sensors') or {})} sensors and "
                                        f"{len(self.containment.contained)} contained devices", sensors=len(data.get("sensors") or {}))

    async def state_loop(self) -> None:
        while True:
            await asyncio.sleep(2.0)
            if self._dirty or self.containment.dirty:
                self.save_state()

    async def liveness_loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            self.liveness_tick()

    async def reconcile_loop(self) -> None:
        while True:
            await self.containment.reconcile()
            await asyncio.sleep(self.rules["reconcile_s"])
