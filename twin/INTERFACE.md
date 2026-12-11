# Interface Card: twin

The Twin simulates a two-block city and is the only layer that touches it: sensors report as signed readings, actuators change it.
It speaks each partner's own contract through adapters in `src/twin/partners/`, so neither partner has to change for it.
HTTP and JSON, plus MCP for the City Brain.
Port `8001`.

## Readings (what the Twin sends)

One canonical reading per sensor at that sensor's interval (`TWIN_READING_INTERVALS`: cameras, air and rain 10 s, water, CCTV alarms and fire sensors 5 s, as the Guardian's registry expects; calls and unit status as they happen), shown to each partner in its dialect.
The sensor id and `sequence_no` are the same in both dialects, because the City Brain asks the Guardian for its verdict by that pair.
`sequence_no` rises strictly per sensor.

**To the City Brain** (contract `2026-09-17`, the shared data dictionary): it pulls them, by MCP tool `list_readings(cursor, limit)` at `/mcp` or `GET /readings?cursor=&limit=`, and gets `{readings, next_cursor, stream_id}`.
The cursor is the absolute position in this Twin's stream; `stream_id` changes when the Twin restarts.
HMAC-SHA256 over the reading without `provenance`, keys sorted, no whitespace, UTF-8, with `TWIN_HMAC_SECRET`.

```json
{"contract_version":"2026-09-17","sensor_id":"caller-ped0","type":"emergency_call","zone_id":"zone-03","timestamp":"2026-11-08T10:00:07.412Z",
 "sequence_no":1,"department":"medical",
 "value":{"call_id":"call-0001","category":"medical","caller_id":"ped0","caller_confidence":0.83,"incident_id":"inc-0001",
          "location":{"x":71.9,"y":-0.6},"reporter_kind":"pedestrian","sim_time_s":35.6,"run_id":1},
 "provenance":{"signed_by":"twin","hmac":"<hex>"}}
```

**To the Guardian** (its contract `1.0`): pushed, one batch per tick, `POST {GUARDIAN_URL}/v1/readings` with `X-API-Key: <TWIN_API_KEY>`.
Its envelope holds exactly its fields, and `value` exactly what its sensor registry lists for the type.
Types its stock registry lacks (`cctv_anomaly`, `building_fire`, `unit_status`) go out only when named in `GUARDIAN_EXTENDED_TYPES`, once it has registered them.
The City Brain asks the Guardian about every reading it pulls, and a reading with no verdict costs it the verdict deadline and degraded mode, so it is offered only what the Guardian can judge.
HMAC over the envelope without `hmac`, same rule and key. `sequence_reset: true` on the first reading of each sensor after a restart.

```json
{"contract_version":"1.0","sensor_id":"wl-dip-2-3","sensor_type":"water_level","zone_id":"zone-03","timestamp":"2026-11-08T10:00:07.412Z",
 "sequence_no":42,"value":{"level_m":0.31},"sequence_reset":false,"hmac":"<hex>"}
```

| Sensor (`type`) | Id | `value` (City Brain dialect) | Guardian dialect |
|---|---|---|---|
| `emergency_call` | `caller-<id>`, one per pedestrian and driver (`caller-ped0`, `caller-car2`), listed in `GET /topology` | `call_id` (unique across runs and restarts, ends in the call centre's `call-NNNN`), `category, caller_id, caller_confidence, incident_id, location, reporter_kind` | `emergency_call {call_id, incident_type, caller_id}`; `police` is `crime`, `other` is not sent |
| `traffic_camera` | `cam-n2`, `cam-n5`; a pole camera in each block, `cam-zone-01`, `cam-zone-02` | `congestion_score, vehicle_count, avg_speed_kmh, smoke_detected` | `traffic_camera` without `smoke_detected` |
| `cctv_anomaly` | `<camera>-cctv` | `anomaly_type (collision, stopped_vehicle), confidence, anomaly_id, incident_id, location` | `cctv_anomaly {anomaly_type, confidence}`, if extended |
| `building_fire` | `fire-<building>` | `smoke_detected, temp_c, co2_ppm, building_id, incident_id, location`, while a building smokes | `building_fire {building_id, smoke_detected, temp_c, co2_ppm}`, if extended |
| `air_quality` | `aq-<zone>` | `aqi, pm25_ugm3, pm10_ugm3, smoke_detected` | `air_quality {aqi, smoke}` |
| `rainfall` | `rain-dip-<u>-<v>` | `mm_per_hr, location` | `rain_gauge {rainfall_mm_h}` |
| `water_level` | `wl-dip-<u>-<v>` | `level_m` (the drain shaft), `road_depth_m`, `flow_rate_m3s, pump_id, pump_on, location` | `water_level {level_m}` and `flow_meter {flow_rate_m3s}` as `flow-dip-<u>-<v>` |
| `unit_status` | `unit-<unit>` | `unit_id, incident_id, state (en_route, on_scene, returning), unit_type, station_id`, on each change | `unit_status {unit_id, incident_id, state}`, if extended |

Every value also has `sim_time_s`. `location` is metres on the map (x east, y north). `incident_id` in a call or alarm is the Twin's call-centre incident.

Readings are what a sensor would report, not the engine's truth (`src/twin/sensor_model.py`; `TWIN_REALISTIC_SENSORS=0` turns it off).
Rain, air and cameras are means over a window, values wobble slightly, and `level_m` is a damped gauge in the drain shaft: the shaft fills first (0.8 m by the time 0.2 m stands on the road), then the road's water adds to it, so a flooded street peaks near 1.1 m and a dry one reads 0.
A cloud covers the whole map, so every gauge reads the same rain, while only a street with a blocked drain floods. Smoke drifts over a fire's zone and the zones next to it, so air quality flags it there (on the two-block map, every zone).
The call centre forwards at most 2 calls per incident and 5 per zone each minute; the rest repeat what it already reported.

## Layout

`get_topology()` (MCP) or `GET /topology`: zones with `adjacency` and `exits`, `facilities` and `sensors`.
On the two-block map: `zone-01` block A, `zone-02` block B, `zone-03` streets.
In a real city (see "Real cities" below): a grid of about 250 m cells clipped to the simulated window, `zone-r<row>-c<col>` counted from the south-west, with no pole cameras.
In both, `zone-dip-<u>-<v>` holds the water level and pump of each street's drain, adjacent to the zone it stands in, so that a dry street cannot close a flood on another.
Loading another city changes the zones, sensors and facilities: read the topology again after a `live_city_loaded` event.
Each station is a facility a dispatch is addressed to: `dispatch-hospital` (ambulance), `dispatch-police-station`, `dispatch-fire-station`, one unit each; the drainage pumps are facilities of `drainage-pumps-01`.

## Actuator calls (what the Twin receives)

**From the City Brain**: MCP tool `<action>(call=<envelope>)` at `/mcp`, or `POST /actuators/{action}` with the envelope; `GET /capabilities` and the tool list say what it may call: `dispatch_unit`, `recall_unit`, `broadcast_alert`, `set_pump_state`, `set_barrier_state`.
Authenticated by `provenance.hmac` with `BRAIN_HMAC_SECRET` (its form, whole-number floats as integers, and the older one), or `X-Api-Key`.
A call stamped more than 30 s from now is refused; its `nonce` is the idempotency key, so a resent call runs once and gets the first answer.

```json
{"contract_version":"2026-09-17","actuator_id":"dispatch-hospital","action":"dispatch_unit",
 "params":{"unit_type":"ambulance","zone_id":"zone-03","incident_id":"inc-0042"},"requesting_layer":"city_brain",
 "justification":"accident on the south street","trust_ref":"verdict-000004","issued_at":"2026-11-08T10:01:00Z","nonce":"a1b2",
 "provenance":{"signed_by":"city_brain","hmac":"<hex>"}}
```
Answer, flat: `{"status":"dispatched","unit_id":"amb1","eta_minutes":0.23,"incident_id":"inc-0042","twin_incident_id":"inc-0001"}`.
The City Brain numbers its own incidents; its id is linked to the Twin's open incident in the zone it names (then by kind, then the oldest), and the unit's `unit_status` readings carry its id.
`status`: `dispatched | duplicate` (same `unit_id`) `| rejected` with `reason` (`unknown_incident`, `no_unit_available`, `wrong_station_for_unit_type`, `station_quarantined`).
`broadcast_alert` is addressed `broadcast-alert-<zone>`: `{zone_id, channel: sms | siren | app, message}` answers `broadcast`.

**From the Guardian**: `POST /tools/{action}` with its call `{call_id, actuator_id, action, params, zone_id, requesting_layer, trust_ref, justification, incident_id}`.
The City Brain's calls it audited and forwards (`requesting_layer: "brain"`; a dispatch names the station in `params.station_id`), and its own containment: `quarantine_device`, `isolate_sensor`, `clear_quarantine` with `params.device_id` (a sensor, a `flow-` meter meaning its water level, or a station: a quarantined station sends no unit).
Answer, always HTTP 200: `{"status":"ok","current_state":{...the actuator's result},"reverts_at":null,"unit_id":"amb1","eta_s":13.8}` or `{"status":"rejected","reason":"..."}`.
`set_valve_state`, `set_grid_state` and `set_signal` are `rejected` with `not_supported`: this city has no valves, grid switches or controllable signals yet.

**Errors** (City Brain and our own door, with a clear `detail`): `401` bad signature, key or stale call | `400` wrong `actuator_id` or `contract_version` | `403` `city_brain` call without `trust_ref`, or containment from another layer | `404` an action not offered | `409` an idempotency key reused for a different call | `422` malformed call.

## Pointing it at a different partner (configuration only)

`GUARDIAN_URL` and `BRAIN_URL` are the partners' base addresses.
`GUARDIAN_EXTENDED_TYPES` (comma-separated) names our types the Guardian has registered. `GUARDIAN_INGEST_URL` overrides where readings go.
`BRAIN_EVENTS_URL` is where our events go for the City Brain's timeline (default `{BRAIN_URL}/api/events`, empty for off), as CloudEvents of type `twin.<kind>`, without ground truth; `TWIN_PUSH_TOKEN` is the bearer token if it asks for one.
The Guardian's events for the timeline and the run logs are read from its `WS /v1/ws/timeline` (`{GUARDIAN_URL}` with `ws`, `X-API-Key: TWIN_API_KEY`), kept as `verdict_issued`, `verdict_routine` (a trusted verdict on a periodic sensor, flagged as chatter), `guardian_containment`, `guardian_system`, `guardian_alert` and `guardian_error`; a Guardian with no stream (the mock) is read at `GET /events` instead. The stream has no history, so the Twin sees what happens while it is connected.
`TWIN_MCP_ALLOWED_HOSTS` lists the Host headers `/mcp` accepts (default `127.0.0.1:*`, `localhost:*`, `twin:*`, `twin`).
All in the environment: `twin/.env.example` alone with mocks, the root `.env.example` in the triplet.

## Authentication

Outbound: readings signed with `TWIN_HMAC_SECRET` (or `TWIN_HMAC_KEY`); `X-API-Key: TWIN_API_KEY` on the Guardian.
Inbound: City Brain calls by its HMAC (`BRAIN_HMAC_SECRET`) or `X-Api-Key`; the Guardian's `/tools` by `X-API-Key: TWIN_TOOLS_API_KEY` when set (the Guardian sends none today); our own `POST /actuators/call` by one key per layer (`TWIN_BRAIN_API_KEY`, `TWIN_GUARDIAN_API_KEY`).
Shared secrets from the environment, never code. No TLS yet.

## Also served

Our own door `POST /actuators/call` (every action, including the Guardian-only ones, catalog at `GET /actuators` with JSON Schemas) and the operator's demo controls (`X-Operator-Key`): scenarios (`POST /scenarios/{id}/run`), the fire and flood simulators (`POST /simulators/ignite_fire`, `/simulators/flood_street`), the live viewer and timeline.
Read endpoints: `GET /health`, `/zones`, `/sensors`, `/units`, `/responses`, `/quarantine`, `/flood`, `/events` (no ground truth).

## Real cities

The Twin can rebuild a district of any city from open data (OpenStreetMap streets, signals and places; Overture Maps buildings, with OSM where Overture has none) and run it in place of the two-block map.
Search, build and load need `X-Operator-Key`.

| Call | Body | Answer |
|---|---|---|
| `POST /cities/search` | `{"query": "Tunis, Tunisia"}` or `{"centre": [lon, lat]}`, optional `window_km2` (0.25 to 4, default 1), `border` (`admin` or `box`), `box` `[west, south, east, north]` | `name`, `slug`, `centre`, `crs`, `border_kind`, `border` and `window` as `[lon, lat]` rings |
| `POST /cities/builds` | the same as search | 202 and a job: `id`, `status` `queued` |
| `GET /cities/builds/{id}` | | `status` `queued`, `running` (`step`, `progress` 0 to 1), `done` (`slug`) or `failed` (`failed_step`, `error`) |
| `GET /cities` | | built cities (`slug`, `name`, `geo`, `attribution`, `counts`), `two-blocks` first, and recent builds |
| `POST /cities/{slug}/load` | optional `{"scenario": "city"}` | the live status; a new run on that city. 404 unknown city, 409 during a scenario run, 422 when the scenario has no place in that city |

Builds run one at a time, since Nominatim, Overpass and Overture limit how often they are asked.
Packages are saved in `TWIN_CITY_DIR` (`cities/` in Docker) and load without the network.
The staged scenarios find their place in any city (a signalised crosswalk, a left turn across a straight lane, a building near a camera, a drain on a through street).
`GET /live/map` adds, for a real city, `geo` (`lat`, `lon`, `crs`: where x = 0, y = 0 is), `attribution` (to be shown with the map, as the licences ask) and `world`; each road edge has `oneway`, `highway` and its own `profile`, and each building its `footprint`.
It also carries `population` (`residents` of the detail window, `year`, `source`: the JRC's GHS-POP grid, read once when the city is built; missing when the grid could not be read) and `crowd` (`cars` and `pedestrians` as the default, `max_cars` and `max_pedestrians`, and with a population `residents` and `residents_per_pedestrian`, how many residents each simulated pedestrian stands for). Both are missing on the two-block map, which keeps its limits of 47 cars and 100 pedestrians. `POST /live/control` with `params` is checked against the city's own `crowd` limits and answers 422 above them.

## Mocks

`mocks/guardian` and `mocks/brain` are stand-ins speaking the partners' real contracts, so `twin/` alone exercises what the real layers use: `POST /v1/readings`, `POST /v1/verdicts/request`, `POST /tools/{action}`, `GET /readings`. The mock City Brain sends its actions to `POST /actuators/call`, since its console works with the Twin's incident ids.

## Known limits

One unit per station; no valves, grid switches or power meters yet.
A real city has no elevation yet: its drains are placed on long streets, not found from the terrain.
The Twin cannot yet emit falsified readings, replays, silence or call floods, which the Guardian's scenarios need.
The City Brain has no action for the drainage pump, so a flood drains only if someone starts it (`set_pump_state`).
Read endpoints have no authentication.
