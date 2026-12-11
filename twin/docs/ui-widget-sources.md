# UI widget sources

Every widget of the new UI, where its data comes from, and what state it ships in.
States: **real** (a Twin or partner source exists), **build** (the source must be added, see the plan phase), **estimate** (computed and labelled), **removed**.
This table is the contract between the design and the system.
Update it in the same pull request that changes a widget.

Widget names are the titles used in `ui-reference/`.
Sources were checked against the Twin's endpoints and actuators, not every field.

## Traffic

| Widget | Source | State | Plan |
|---|---|---|---|
| On the road, vehicles seen by the cameras | `/live/agents`, `/stream/frames`, camera readings | real | 5.1 |
| Average speed | `/live/status` `traffic.avg_speed_kmh` | real | 1.1 |
| City congestion, last 24 h | `/live/congestion`, one point per simulated minute, from `since` | real | 1.2 |
| Congestion forecast | `/estimates/forecast`: trend plus the city's hour-of-day profile, with a band | estimate | 1.7 |
| Cameras compared | `/live/status` `traffic.cameras`, camera readings | real | 1.1 |
| Traffic cameras, Recent Highlights | camera feeds from the 3D scene | real | 5.3 |
| Light Control | `set_signal_state` | build or removed | 1.8 |

## Sensors

| Widget | Source | State | Plan |
|---|---|---|---|
| Sensor list, status, readings | `/sensors`, `/stream/readings` | real | 5.1 |
| Air quality (AQI), rainfall | sensor readings | real | 5.2 |

## Emergency

| Widget | Source | State | Plan |
|---|---|---|---|
| Open incidents, incidents by type | `/timeline`, `/events` | real | 5.1 |
| Units, stations, dispatch | `/units`, `/responses`, `dispatch_unit` | real | 5.1 |
| Broadcast alert | `broadcast_alert` | real | 5.2 |
| Action audit | actuator calls and results | real | 5.1 |
| Risk by place | `/estimates/risk`: weighted score per zone, weights and parts included | estimate | 1.7 |

## Environment

| Widget | Source | State | Plan |
|---|---|---|---|
| Drains and pumps, flood depth | `/flood`, water level readings, `set_pump_state` | real | 5.2 |
| Barriers and pumps | `set_barrier_state`, `set_pump_state` | real | 5.2 |
| HVAC, Occupancy, Occupants | none on the real map | removed (demo grid only) | 5.8 |

## Guardian

| Widget | Source | State | Plan |
|---|---|---|---|
| Verdicts by sensor type, verdicts over a window | `/guardian/stats?window=` (by type, per minute, `since`) | real | 1.5 |
| Per-sensor trust and reasons | Guardian API through the proxy | build | 3.3 |
| Containment | `/quarantine`, Guardian quarantine and release | real | 5.4 |
| What the Twin sends the Guardian | `/outbox` | real | 1.4 |

## Brain

| Widget | Source | State | Plan |
|---|---|---|---|
| Recent decisions, decisions by status | Brain `/phase2/status`, Twin `/brain/decisions` (archive) | real | 1.6 |
| Results of the Brain's calls, calls the Twin received | Twin actuator log | real | 5.5 |
| Waiting for the operator | Brain approval mode, if it exists | build or removed | 5.5 |
| What the Brain may call | `GET /actuators` | real | 5.5 |

## Citizens

| Widget | Source | State | Plan |
|---|---|---|---|
| Citizens, where they are, on the move, at home | `/live/agents` | real | 5.1 |
| Roles | profile analysis | build | 7 |
| Citizen messages | message pool or live generation | build, labelled AI-generated | 7 |

## Connection

| Widget | Source | State | Plan |
|---|---|---|---|
| Round trip (ms), reachable, throughput | `/connection` (Guardian: send to verdict; Brain: timeline push round trip and its pulls) | real | 1.3 |
| Who sends what, the message | `/outbox`, `/timeline` | real | 1.4 |
| Sequence diagram, layer status | existing `timeline/` components | real | 5.6 |

## Cities and scenarios

| Widget | Source | State | Plan |
|---|---|---|---|
| Globe, city card, build screen | `/cities/*` | real | 6 |
| Seeded scenario picker | `/scenarios/{id}/run` with a seed | real after pinned seeds | 2, 6 |
| Layers | UI state | real | 4 |
