# Interface Card: guardian

The Guardian (team NexaGuard) judges every reading the Twin sends and tells the City Brain whether to believe it.
It cuts off sensors that lie, audits the City Brain's actions before they reach the Twin, and streams what it does to the timeline.
Guiding principle: trust nothing by default. HTTP and JSON, plus one WebSocket.
Port `8003`. Contract version `1.0`.

## Readings (what the Guardian receives)

The Twin pushes one batch per tick: `POST /v1/readings` with `X-API-Key: <TWIN_API_KEY>`, one envelope or a list of at most 1000.
The envelope holds exactly these fields: `contract_version` (`"1.0"`), `sensor_id`, `sensor_type`, `zone_id`, `timestamp` (ISO-8601 UTC, ms, `Z`), `sequence_no`, `value`, `sequence_reset`, `hmac`.
`value` holds exactly the fields the registry lists for the type (`config/registry.json`):

| `sensor_type` | `value` | Sensor ids | Cadence |
|---|---|---|---|
| `traffic_camera` | `vehicle_count:int`, `avg_speed_kmh:float`, `congestion_score:float 0..1` | `cam-n2`, `cam-n5`, `cam-zone-01`, `cam-zone-02` | 10 s |
| `air_quality` | `aqi:float 0..500`, `smoke:bool` | `aq-zone-01..03`; a real city names them after its grid zones, `aq-zone-r<row>-c<col>` (pattern `^aq-zone-[a-z0-9-]+$`) | 10 s |
| `rain_gauge` | `rainfall_mm_h:float` | `rain-dip-<u>-<v>` | 10 s |
| `water_level` | `level_m:float` | `wl-dip-<u>-<v>` | 5 s |
| `flow_meter` | `flow_rate_m3s:float` | `flow-dip-<u>-<v>` | 5 s |
| `emergency_call` | `call_id`, `incident_type: fire\|flood\|medical\|crime`, `caller_id` | `caller-<id>` | event |
| `cctv_anomaly` | `anomaly_type: collision\|stopped_vehicle`, `confidence:float 0..1` | `<camera>-cctv` | event |
| `building_fire` | `building_id`, `smoke_detected:bool`, `temp_c:float`, `co2_ppm:float` | `fire-bld-<b>-<nn>` | event (5 s while smoking) |
| `unit_status` | `unit_id`, `incident_id`, `state: en_route\|on_scene\|returning` | `unit-<id>` | event |

HMAC: SHA-256 with `TWIN_HMAC_SECRET` (or `TWIN_HMAC_KEY`) over the parsed envelope without `hmac`, `json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=False)`, UTF-8.
`sequence_reset: true` (the Twin's first reading of a sensor after a restart) is accepted when its timestamp is newer than the last accepted one and its number starts near 1.

```json
{"contract_version":"1.0","sensor_id":"wl-dip-2-3","sensor_type":"water_level","zone_id":"zone-dip-2-3",
 "timestamp":"2026-12-10T16:50:15.120Z","sequence_no":42,"value":{"level_m":0.417},"sequence_reset":false,"hmac":"<hex>"}
```

The answer is aligned with the input: `{"results": [{"verdict": {...}} | {"error": {"error": "schema_invalid", "message": "..."}}]}`.
`error` is used only for an item that is not a JSON object. Anything else, even malformed, gets a verdict (`untrusted`), stored and queryable before the answer goes out.

## Verdicts (what the Guardian sends the City Brain)

`POST /v1/verdicts/request` with `{"sensor_id": "...", "sequence_no": 42}` (`null`: the sensor's latest), answered from memory in milliseconds.
Also `GET /v1/verdicts/{verdict_id}` and `GET /verdicts?limit=`.

```json
{"verdict_id":"verdict-00042","reading_ref":{"sensor_id":"wl-dip-2-3","sequence_no":42},
 "status":"trusted","trust_score":1.0,"reasons":[],
 "ts":"2026-12-10T16:50:15.131Z","expires_at":"2026-12-10T16:50:45.131Z",
 "provenance":{"signed_by":"guardian","hmac":"<hex>"}}
```

`status` is `trusted`, `untrusted` or `unknown` (not seen yet: `reasons: ["no_verdict"]`, ask again).
`trusted` iff `trust_score` (1 minus the penalties, 0..1) reaches `GUARDIAN_TRUST_THRESHOLD` (0.6) and no hard check failed.
`reasons` are `"<code>: <message>"`; a bad signature says `HMAC`, a replay says `sequence_no`. Every code is in [`docs/detection-rules.md`](docs/detection-rules.md).
`provenance.hmac`: the same canonical rule over the verdict without `provenance`, key `GUARDIAN_HMAC_KEY`.

## City Brain actions (audited, forwarded to the Twin)

The City Brain sends its actuator calls to `POST /v1/actuator-calls`; the Guardian audits each one and forwards it to `POST {TWIN_URL}/tools/{action}` unchanged.

```json
{"call_id":"bcall-0001","actuator_id":"dispatch-hospital","action":"dispatch_unit",
 "params":{"unit_type":"ambulance","station_id":"hospital","incident_id":"inc-0042"},
 "zone_id":"zone-03","requesting_layer":"brain","trust_ref":"verdict-00004",
 "justification":"accident on the south street","incident_id":"inc-0042"}
```

Actions: `dispatch_unit`, `recall_unit`, `broadcast_alert`, `set_pump_state`, `set_barrier_state`. `requesting_layer`: `brain` or `city_brain`.
The audit denies a call whose `trust_ref` is missing, unknown, not `trusted`, older than `GUARDIAN_TRUST_REF_GRACE_S` (120 s), or about a contained sensor; a dispatch to a quarantined station; a call over the rate limits; a reused `call_id` with another body.
The answer is always HTTP 200: the Twin's reply as it is (`{"status":"ok","current_state":{...},"reverts_at":null,"unit_id":"amb1","eta_s":13.8}`) plus `"audit": {"decision":"allowed","checks":[...],"call_id":"bcall-0001"}`, or `{"status":"rejected","reason":"trust_ref_untrusted: ...","audit":{"decision":"denied",...}}`.
A Twin that cannot be reached answers `{"status":"rejected","reason":"twin_unreachable"}`. The same `call_id` again returns the first answer (`audit.replayed: true`).

## Containment (what the Guardian sends the Twin)

`POST {TWIN_URL}/tools/{action}`, `action` one of `isolate_sensor` (a lying sensor), `quarantine_device` (an abused station, `dispatch-<station>`), `clear_quarantine`.

```json
{"call_id":"gcall-00001-1796922531","actuator_id":"wl-dip-2-3","action":"isolate_sensor","params":{"device_id":"wl-dip-2-3"},
 "zone_id":"zone-dip-2-3","requesting_layer":"guardian","trust_ref":null,
 "justification":"guardian: signed reading with impossible values: water_jump; physics_no_rain","incident_id":null}
```

A flow meter is named by its water level (`flow-dip-2-3` becomes `wl-dip-2-3`). Containment is idempotent, queued and retried while the Twin is down, released after `GUARDIAN_QUARANTINE_HOLD_S` (doubled per relapse), and reconciled with the Twin's `GET /quarantine`.

## Timeline (WS /v1/ws/timeline)

Every event, live, no history, to whoever connects with `X-API-Key: <TWIN_API_KEY>` (closed with 1008 otherwise):

```json
{"type":"verdict","ts":"2026-12-10T16:50:15.131Z","sensor_id":"cam-n2","zone_id":"zone-03","actuator_id":null,
 "summary":"verdict-00042 trusted for traffic_camera cam-n2","data":{"status":"trusted","trust_score":1.0,"verdict_id":"verdict-00042","reasons":[]}}
```

`type`: `reading` (with `data.sensor_type`, always before its `verdict`), `verdict`, `containment`, `system` (threat level, stale sensor, Twin reachable), `alert` (for the City Brain: degraded data, denied action, threat level), `error` (refused item, failed call to the Twin), `action` (an allowed Brain call).
A client too slow to keep up is dropped, never waited for.

## Error codes

| Where | HTTP | Body |
|---|---|---|
| `POST /v1/readings` without the Twin's key | 401 | `{"detail":{"error":"auth_required","message":...}}` |
| body not JSON | 400 | `{"error":"schema_invalid","message":...}` |
| more than 1000 readings, or a body over 4 MB | 413 | `{"detail":{"error":"batch_too_large" \| "payload_too_large",...}}` |
| a list item that is not an object | 200 | `{"error":{"error":"schema_invalid",...}}` in its place |
| `/api/*` without `X-Operator-Key` | 401 | `auth_required` |
| unknown verdict id | 404 | `not_found` |

## Pointing it at a different partner (configuration only)

`TWIN_URL` (default `http://twin:8001`) is where the Guardian reads `GET /topology` and `GET /quarantine` and sends `POST /tools/{action}`.
`BRAIN_URL` (default `http://brain:8002`); `GUARDIAN_BRAIN_EVENTS_URL` is where events go for the City Brain's timeline, as CloudEvents of type `guardian.<kind>` (default `{BRAIN_URL}/api/events`, empty for off), with bearer `GUARDIAN_PUSH_TOKEN` if set.
Every threshold is in `config/rules.toml` and can be overridden as `GUARDIAN_<KEY>`; the sensor registry is `config/registry.json`.
All in the environment: `guardian/.env.example` alone with mocks, the root `.env.example` in the triplet.

## Authentication

| Door | Key |
|---|---|
| `POST /v1/readings`, `WS /v1/ws/timeline` | `X-API-Key: TWIN_API_KEY` (constant-time compare) |
| `POST /v1/verdicts/request`, `GET /v1/verdicts/*`, `POST /v1/actuator-calls` | `X-API-Key: BRAIN_API_KEY`, enforced when `GUARDIAN_REQUIRE_BRAIN_KEY=1` (off by default: the mock City Brain sends none) |
| `/api/*` (operator) | `X-Operator-Key: OPS_API_KEY` |
| Twin readings | HMAC with `TWIN_HMAC_SECRET` / `TWIN_HMAC_KEY` |
| our verdicts | HMAC with `GUARDIAN_HMAC_KEY` |
| outbound to the Twin's `/tools/*` | `X-API-Key: TWIN_TOOLS_API_KEY` when set |

Secrets from the environment only, never logged. No TLS yet. `GET /health`, `GET /events`, `GET /verdicts` and the console page are open.

## Also served

`GET /health`, `GET /events?limit=` (the latest log events, as the mock offers), the operator API (`X-Operator-Key`): `GET /api/identity`, `GET /api/readings?limit=`, `GET /api/sensors`, `POST /api/sensors/{id}/trust` `{trust, reason}`, `POST /api/sensors/{id}/actions` `{action, reason}`, `GET /api/threat`, `GET /api/audit?limit=`, `GET /v1/actuator-calls`.
The operator console is at `/` (one HTML file, no build).

## Mocks

`mocks/twin` replays honest Twin output recorded from the real Twin (`tests/fixtures/honest_t*.ndjson`) and answers `/topology`, `/quarantine` and `/tools/*` like the Twin; `mocks/brain` asks for verdicts and sends audited dispatches. Neither shares code with the Guardian.

## Known limits

Detection is rule-based and calibrated on the Twin's two-block city; a different city needs its registry and thresholds re-calibrated (`tools/record_honest.py`).
The first reading of a sensor after a Guardian restart has no history to compare with (sequence numbers survive, values do not).
An attacker holding the Twin's key who stays inside the physics (slow, plausible changes) is not caught; the Twin's key is a single shared secret.
The Twin refuses to contain a device it does not know: such an id is contained on the Guardian's side only.
No TLS; the City Brain's key is not enforced by default.
