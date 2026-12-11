# UI integration plan

How the new Twin UI becomes the viewer of the whole system, wired to the Twin, the Guardian and the City Brain.
Phases are ordered.
Do not start a phase before the one it depends on is merged.
Status per phase is kept in `docs/HANDOFF.md`.

## Decisions taken

- The new UI is ported into the React viewer (`twin/src/viewer`) as components.
  The prototype in `twin/docs/ui-reference/` is a design reference only.
  Changed on 2026-12-11 by Seif: the HTML prototype itself is the UI, served live by `twin/tools/ui_live/serve.py`, with `live*.js` wired to the Twin (see `docs/HANDOFF.md`, decision 5).
- Unity is out of scope.
- Every widget shows one of three things: real data, a clearly labelled estimate, or nothing.
  No invented numbers.
- Profile analysis of citizens runs as an offline batch per city, with synthetic profiles from population priors as the fallback.
- Citizen messages for seeded and test runs come from a pre-generated pool, so runs are deterministic.
  Live generation is only for free play.
- Forecast and risk are transparent rule-based estimates.

## Principles

1. The Twin owns the truth.
   Computed numbers (congestion, latency, throughput) are computed in the Twin, never in the browser.
2. Keys stay server side.
   The browser talks only to nginx.
3. One adapter module per partner (Guardian, Brain), each with a contract test, so a partner API change stays in one place.
4. Everything is a component, from the smallest unit up.
5. Each change has a test before the UI uses it.
6. `brain/` and `guardian/` belong to the partner teams.
   We never edit them.

## Phase 0: Preparation

1. Work on `feat/ui-redesign`.
2. Keep `ui-widget-sources.md` current: one row per widget with its source, its state (real, estimate, removed) and the module that owns it.
3. Resolve the open decisions in `docs/HANDOFF.md`.

## Phase 1: Twin back end additions

Each item is its own commit with tests.
Run the whole `cd twin && uv run pytest` before every commit.

1. **Congestion score.**
   Per street segment a camera sees: its occupancy (vehicles over what its lanes hold in view) times its slowness (1 minus the mean speed over the free-flow speed).
   A camera reports its worst segment, and the city the mean over its cameras.
   Slowness alone was the first idea, but at a signalised junction a lone car is nearly always braking, waiting or pulling away, so an empty two-block map read about 0.7.
   The free-flow speed of a segment is what a lone car drives there: its limit, or the drivers' desired speed if that is lower.
   Exposed on `/live/status` (`traffic`: city score, per-camera scores, mean speed of the cars on the road) and in the camera readings.
   Tested with a known jam and a free road.
2. **Congestion history.**
   A ring buffer of one point per minute (1440 points), persisted to a file and reset on a new run.
   The UI shows only what is recorded, for example "since 10:12".
3. **Connection metrics.**
   Send-to-verdict round trip per layer over a rolling window, reachability with the time of the last success, and readings per second.
   One endpoint: `GET /connection`.
4. **Outbox.**
   A bounded log of the signed messages the Twin sends the Guardian, with signatures shortened to fingerprints.
   `GET /outbox`.
5. **Guardian stats.**
   `GET /guardian/stats?window=3600` returns verdicts grouped by sensor type for a window, so the browser does not download the whole timeline.
6. **Brain decision archive.**
   Keep a bounded copy of the Brain's decision events as they arrive.
   The Brain itself keeps only its last 1000 events in memory (`brain/src/civis_brain/phase2.py`).
   Served at `GET /brain/decisions`, polled from the Brain's `GET /events` every 5 s.
7. **Forecast and risk as estimates.**
   Forecast is the recent trend of the congestion score blended with the same city's time-of-day profile, with an error band.
   Risk by place is a weighted score of incidents, flood depth, congestion and sensor distrust.
   The weights are shown in the UI.
   Both carry a flag so the UI labels them "Estimate (rule-based)".
   Built as `GET /estimates/forecast` and `GET /estimates/risk` (`twin/src/twin/estimates.py` documents the rules).
   The city clock runs 60 times faster than the simulation, so each history point is one city hour, and the forecast's horizons (1, 3, 6) are city hours.
   The hour-of-day profile is learned per city over all its runs and saved in `LOG_DIR`; until an hour has been seen, the forecast for it is the trend alone.
8. **Signal control spike.**
   Find out how the engine stores signal phases.
   If an override is possible, add a `set_signal_state` actuator with an emergency override, an automatic return to normal and an audit entry.
   If not, signals stay read-only.

## Phase 2: Seeded scenarios

1. Pin a default seed for each of T1 to T4 in `testbook.py`.
   An explicit seed overrides it.
2. Prove determinism: run each scenario twice with its seed and diff the event kinds and times.
   Fix any unseeded randomness.
3. Show the seed in `/live/status`.
4. One test per scenario that pins the key event sequence.
5. Point `tools/integration/check_scenarios.py` at the pinned seeds.

## Phase 3: Proxy and data layer

1. nginx routes `/twin/`, `/guardian/` and `/brain/`, and injects the keys server side.
2. A typed data store fed by `/stream/frames` and `/stream/readings`, with polling as a fallback.
3. Adapter modules for the Guardian and the Brain.
   Each has a contract test and a "limited detail" fallback when the partner is unreachable.
4. Pure view-model functions with unit tests, in the style of the existing `*.test.ts` files.

## Phase 4: Shell and design system

Components, smallest first: `Stat`, `Card`, charts, `Chip`, `Panel`, `Rail`, `Header`.
Dark glass theme with night and morning variants.
The location chip only shows the location.
The logo is the incognito icon, flipped.
Use icons instead of dots where a dot is not needed.
Citizen message bubbles stay dark.

## Phase 5: Screens, real data first

1. **Traffic, Sensors, Emergency.**
   Units, incidents, sensors, dispatch, stations and the action audit, from `/live/*`, `/units`, `/responses`, `/sensors` and `/timeline`.
2. **Environment.**
   Rainfall, drains and pumps, flood depth, barriers and the broadcast alert.
3. **Map and 3D.**
   The real-map layer, walk mode and camera feeds, driven by `/stream/frames`.
   Day and night cycle.
4. **Guardian.**
   Verdicts by sensor type and window from `/guardian/stats`, per-sensor trust and reasons through the proxy, containment with an operator release control.
5. **Brain.**
   Decisions, plans and statuses, and the calls the Twin received.
   Show the operator-waiting state only if the Brain has an approval mode.
6. **Connection.**
   Round trip, reachability, throughput and who sends what, from `/connection` and `/outbox`.
   Reuse `SequenceDiagram`, `TimelinePage` and `LayerStatus`.
7. **Predictive.**
   Forecast and risk, labelled "Estimate (rule-based)", with the method shown.
8. **Removed on the real map.**
   HVAC, occupancy and occupants.
   They stay only for the synthetic demo grid.

## Phase 6: Cities, globe and seeded scenarios in the UI

1. Port the globe, the city card and the build screen, wired to `/cities/search`, `/cities/builds` and `/cities/{slug}/load`.
2. Real build progress with a timeout and a clear error.
3. The seeded scenario picker calls `/scenarios/{id}/run` with the seed and shows the seed badges, the seed field and the replay command.
4. Delete the prototype's mock simulation in the port.

## Phase 7: Citizens and profiles

1. An offline script per city (YouTube comments, then Groq) writes aggregates only: the profile distribution, the risk parameters and sample messages.
   The Twin loads that file.
2. Store no real usernames and no full comments.
   Show the source and date in the UI.
3. Fallback: synthetic profiles from population and age priors.
4. Messages: a pre-generated pool for seeded and test runs.
   Free play may use live generation from a Twin-side worker with a rate limit, a cache, a daily budget and a kill switch.
   Live messages are labelled "AI-generated".
   When a call fails, show nothing.
5. The roles chart stays hidden until profiles exist.

## Phase 8: Verification

1. Unit tests for view models, adapters and the new Twin endpoints.
2. A check that every widget has a real source, an estimate label, or is removed.
3. Full-stack run: T1 to T4 with their seeds through the UI, compared with the Test Book's expected events.
4. A short browser session only for what code cannot check: layout, 3D, the globe.
5. Performance: frame rate with 500 people, and the tick cost.

## Branches

One concern per branch, each merged by rebase:

1. `feat/seeded-scenarios`
2. `feat/twin-metrics` (congestion, history, connection, outbox, stats, archive)
3. `feat/twin-estimates` (forecast and risk)
4. `feat/ui-shell` (proxy, data layer, design system)
5. `feat/ui-screens`
6. `feat/ui-cities`
7. `feat/citizen-profiles`

## Risks

- Partner API drift: adapters and contract tests.
- The Brain's 1000 event cap: the archive.
- Map servers down: a timeout and an offline fallback.
- Groq and YouTube quotas and keys: the batch is offline, live generation has a budget and a kill switch.
- Signal control: the spike decides it, and read-only is the fallback.
- Size of the prototype: port it screen by screen.
