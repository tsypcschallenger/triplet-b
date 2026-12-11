# UI widget sources

Every widget of the new UI, where its data comes from, and what state it ships in.
States: **real** (a Twin or partner source feeds it), **estimate** (computed by the Twin and labelled), **removed**, **not built** (waits for the plan phase named in the Plan column and shows nothing until then).
This table is the contract between the design and the system.
Update it in the same pull request that changes a widget.

The UI in use is the HTML prototype served live by `twin/tools/ui_live/serve.py` (decision of 2026-12-11, see `docs/HANDOFF.md`).
The last column says which file in `twin/docs/ui-reference/` draws the widget and a text it shows.
`twin/tests/test_ui_widget_sources.py` checks that every real or estimate row points at a file that contains that text, so this table cannot drift from the code.

Widget names are the titles used in `ui-reference/`.
Sources were checked against the Twin's endpoints and actuators, not every field.

## Traffic

| Widget | Source | State | Plan | Drawn by |
|---|---|---|---|---|
| City congestion | `/live/status` `traffic.congestion_score`, history from `/live/congestion` | real | 1.1, 1.2 | `live-views.js: City congestion` |
| Vehicles on the road | `/live/status` `traffic.cars_on_road`, camera readings | real | 1.1 | `live-views.js: Vehicles on the road` |
| Average speed | `/live/status` `traffic.avg_speed_kmh` | real | 1.1 | `live-views.js: Average speed` |
| Cameras compared | camera readings | real | 1.1 | `live-views.js: Cameras compared` |
| Traffic cameras | camera readings and the Guardian's verdict on each | real | 5.1 | `live-views.js: Traffic cameras` |
| Roads closed, open incidents | `/responses` `road_closed`, the Twin's incident events | real | 5.1 | `live-views.js: Roads closed` |
| On the road: cars, pedestrians, units active | `/live/status`, `/live/agents`, `/units` | real | 5.1 | `live-views.js: On the road` |
| Congestion forecast | `/estimates/forecast`: trend plus the city's hour-of-day profile, with a band | estimate | 1.7 | `live-views.js: Congestion forecast` |
| Recent Highlights | camera readings as captions; the pictures are drawn by the page and say so | real | 5.3 | `live-views.js: Recent Highlights` |
| Extra travel time | was computed in the browser from a made-up formula | removed | 5.1 | none |
| Light Control | `set_signal_state`: the spike found an override possible but it changes the frozen catalog | removed | 1.8 | none |

## Sensors

| Widget | Source | State | Plan | Drawn by |
|---|---|---|---|---|
| Sensor list, status, readings | `/sensors`, the Guardian's verdicts | real | 5.1 | `live.js: applySensors` |
| Reading history, last readings | the readings the Twin sent, with sequence number and signature fingerprint | real | 5.1 | `live-views.js: Reading history, last readings` |
| Guardian view of a sensor | Guardian `/api/sensors` through the page's server | real | 3.3 | `live-views.js: Guardian trust` |
| Air quality (AQI), rainfall | sensor readings | real | 5.2 | `index.html: Air quality (AQI)` |

## Emergency

| Widget | Source | State | Plan | Drawn by |
|---|---|---|---|---|
| Open incidents | the Twin's incident events | real | 5.1 | `index.html: Open incidents` |
| Units, stations | `/units` | real | 5.1 | `index.html: Units` |
| Risk by place | `/estimates/risk`: weighted score per zone, weights and parts shown | estimate | 1.7 | `live-views.js: Risk by place` |
| Incidents by type, dispatch form, broadcast alert, action audit | the console's own actions are off: actions come from the Brain through the Guardian; the audit is on the Brain tab | removed | 5.1 | none |

## Environment

| Widget | Source | State | Plan | Drawn by |
|---|---|---|---|---|
| Drains and pumps, flood depth | `/flood`, water level readings | real | 5.2 | `index.html: Drains and pumps` |
| Barriers and pumps switches | the Brain's calls through the Guardian: the state is shown, the switches are off | removed | 5.2 | none |
| HVAC, Occupancy, Occupants, Light Control | none on the real map; the building view is not reachable | removed | 5.8 | none |

## Guardian

| Widget | Source | State | Plan | Drawn by |
|---|---|---|---|---|
| Verdicts, last hour | `/guardian/stats?window=3600` | real | 1.5 | `live-views.js: Verdicts, last hour` |
| Verdicts by sensor type | `/guardian/stats` `by_type` | real | 1.5 | `live-views.js: Verdicts by sensor type` |
| Threat level, sensors contained | Guardian `/api/threat` through the page's server | real | 3.3 | `live-views.js: Threat level (Guardian)` |
| Containment, per-sensor trust, release | Guardian `/api/sensors`; release is `clear_quarantine` through the page's server | real | 5.4 | `live-views.js: Containment` |
| What the Twin sends the Guardian | the contract's sensor types (a fixed table, not traffic); the traffic is on the Connection tab | real | 1.4 | `index.html: What the Twin sends the Guardian` |

## Brain

| Widget | Source | State | Plan | Drawn by |
|---|---|---|---|---|
| Incidents tracked, responses chosen, responses by status | Brain `/phase2/status` through the page's server | real | 5.5 | `live-brain.js: Responses by status` |
| Recent decisions | Twin `/brain/decisions` (archive of the Brain's events) | real | 1.6 | `live-brain.js: Recent decisions` |
| Results of the Brain's calls, calls the Twin received | the Twin's actuator events | real | 5.5 | `live-brain.js: Calls the Twin received, latest` |
| What the Brain may call | `GET /actuators` | real | 5.5 | `live-brain.js: What the Brain may call` |
| Waiting for the operator | the Brain has no approval mode | removed | 5.5 | none |

## Citizens

| Widget | Source | State | Plan | Drawn by |
|---|---|---|---|---|
| Citizens, what they are doing, where they are | `/live/agents` | real | 5.1 | `live-citizens.js: What they are doing` |
| Roles | `/cities/<slug>/profile`: an assumed age mix applied to the city's residents, labelled as assumed | estimate | 7 | `live-citizens.js: Roles` |
| What residents say about traffic | the profile's counts, with its source and build date; no comment text or names | real | 7 | `live-citizens.js: What residents say about traffic` |
| Risk estimate from the profile | `risk` of the profile: assumed ranges, lower end of a 95% interval, shown only | estimate | 7 | `live-citizens.js: Risk estimate from the profile` |
| Sample messages | the profile's AI-written examples, labelled "AI-generated"; the pool is what seeded and test runs use | real | 7 | `live-citizens.js: Sample messages` |
| Live messages | free play only: AI-written from the profile's counts by the Twin's worker (`GET /cities/<slug>/messages/live`), labelled; absent when the worker is off, spent, killed or failing | real | 7 | `live-citizens.js: Live messages` |

## Connection

| Widget | Source | State | Plan | Drawn by |
|---|---|---|---|---|
| Round trip (ms), reachable, throughput | `/connection` (Guardian: send to verdict; Brain: its pulls) | real | 1.3 | `live.js: guardianLink` |
| Who sends what, the message | `/outbox`, `/timeline` | real | 1.4 | `live.js: applyOutbox` |

## Cities and scenarios

| Widget | Source | State | Plan | Drawn by |
|---|---|---|---|---|
| City list and card | `/cities`: a city is live only when the Twin has its package | real | 6 | `live-cities.js: packageFor` |
| Seeded scenario picker | `/scenarios` seeds, `/scenarios/{id}/run` | real | 2, 6 | `live-cities.js: scenarios` |
| Open a city | `POST /cities/{slug}/load` | real | 6 | `live-cities.js: load` |
| Build screen | a replay of the builder's steps, labelled as one; a real build of a new city would load into the Twin but the page would still draw Tunis (see HANDOFF) | not built | 6.2 | none |
| Layers | UI state | real | 4 | `index.html: Layers` |
