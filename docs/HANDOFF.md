# Handoff: wiring the new UI to the whole system

Read this first.
It says where the work stands, what to build in which order, and how to keep two people aligned.
Whoever changes a decision edits this file in the same pull request.

## The goal

Port the new UI into the React viewer (`twin/src/viewer`) and connect it to the Twin, the Guardian and the City Brain, so every widget shows real data or a labelled estimate.

- The plan: `twin/docs/ui-integration-plan.md`
- Which widget gets its data from where: `twin/docs/ui-widget-sources.md`
- The design reference (a standalone prototype): `twin/docs/ui-reference/`
- The integration test stack: `twin/tools/integration/` (run `gen_secrets.py` once)
- The engine test page and the offline map-server stand-in: `twin/tools/engine-test/`
- Rules for working with Claude on this repo: `docs/claude-team-rules.md`

## State at handoff

Fill in and keep current.

| Item | State |
|---|---|
| Layers integrated on the two-block map | Twin, Guardian (NexaGuard, HTTP only) and Brain (CIVIS) run together. `check_e2e.py t1` to `t4` pass 9 of 9 hops (2026-12-11). The Brain does not call the Guardian's approval route itself: `civis_relay.py` carries its chosen responses there (see Known open issues). |
| Scenarios T1 to T4 on the stack | Pass end to end on the two-block map. In the Tunis package T3 and T4 pass, T1 passes 9 of 9 end to end, and T2 has no junction to run on (see Known open issues). |
| Seeded scenarios | Done (Phase 2): seeds 7, 4, 7, 3 pinned, determinism tested, seed on `/live/status`. |
| Twin back end (Phase 1) | Done: congestion and its history, `/connection`, `/outbox`, `/guardian/stats`, `/brain/decisions`, forecast and risk. Signal control: read only (spike, see the plan). |
| Citizen profiles (Phase 7) | Done for Tunis: `twin/tools/profiles/build_profiles.py` writes `profiles.json` into the city package (counts and AI-written sample messages only), the Twin serves `GET /cities/<slug>/profile` with a labelled synthetic fallback, the Citizens tab shows it. Live message generation (7.4, free play) is built and off by default (`TWIN_LIVE_MESSAGES=1` plus `GROQ_API_KEY` on the Twin; rate limit, cache, daily budget, kill switch, labelled, silent on failure); tested with a fake model only, never run against Groq. The risk values are shown, not used by the simulation. |
| Performance (8.5, measured 2026-12-11) | Twin tick (0.1 s of simulated time) on this PC, median / 95th percentile: 12 people and 8 cars 0.5 / 0.6 ms; 100 people and 30 cars 3.0 / 3.5 ms (two blocks), 2.8 / 3.7 ms (Tunis); 500 people and 30 cars 13.9 / 19.5 ms (two blocks), 17.6 / 23.9 ms (Tunis), so about 6 times faster than real time at 500. The Twin refuses more than 100 people per city, so the 500 figure lifts that cap in a probe only. Browser: the live page drew at about 160 frames per second, worst frame 12.5 ms, with the default crowd; not measured with 500 people because the Twin never sends more than its cap. |
| Phase 8 check through the UI (2026-12-11) | T1 to T4 started with the page's buttons on a clean stack, seeds 7, 4, 7, 3: every Twin and Guardian event of the Test Book was seen (8 of 10, 8 of 10, 7 of 9, 10 of 12). The only misses are `incident_reported` and `actuator_called`, which CIVIS should post to the Twin itself and does not (first open issue). No frame rate or tick cost measured yet (8.5). |
| Proxy (Phase 3) | `twin/tools/ui_live/serve.py` forwards `/twin/`, `/guardian/` and `/brain/` with each key added on the server, read only apart from the operator controls. It is not nginx. |
| City builder, `/cities/*` API, 500 pedestrians, population-sized crowds | On this branch (cherry-picked from our `feat/city-builder`). |
| Pedestrian behaviour (own lanes, own speeds, trapped caller) | On this branch (cherry-picked from our `feat/pedestrian-behaviour`). The full Twin suite passes with both: 715 passed, 3 skipped, 3 expected failures. |
| New UI | The HTML prototype, live (Phases 4 to 6 done in the HTML UI, not as React). Every widget is real, an estimate or removed: see `twin/docs/ui-widget-sources.md`, checked by `twin/tests/test_ui_widget_sources.py`. Phase 7 is built (profiles per city, below). Not built: a real build of a new city (6.2). |

## Known open issues

- **The Brain now executes, but only when switched on (fixed 2026-12-11, `brain/`).**
  `brain/src/civis_brain/guardian_dispatch.py` sends the responses CIVIS itself marked `candidate_only` to the Guardian's `POST /v1/actuator-calls`, with the Guardian's own trusted verdict as `trust_ref`.
  It is off by default (`CIVIS_PHASE2_EXECUTE=1`, `CIVIS_GUARDIAN_URL`, `CIVIS_GUARDIAN_API_KEY`; see `brain/docs/PHASE_2.md`), and `stack.sh` turns it on.
  `civis_relay.py` is no longer started; it stays only for `STACK_BRAIN_EXECUTE=0`.
  The Brain team still has to review it: the change is in `brain/`, which the ownership rules give to `codex/civis-elyes`.
- **Switching city in a running stack broke the Brain (fixed 2026-12-11).**
  After loading Tunis and then the two-block city, T1 from the UI saw only 3 of 10 events: the Brain never listed the incident and no unit was dispatched.
  After a restart of the whole stack the same click gave 8 of 10.
  Change made (2026-12-11, `brain/`): the Brain now reads the Twin's topology and capabilities again every 15 s, and records `incident_reported` and `actuator_called` events.
  Checked live (2026-12-11): Tunis T1 9 of 9, then back to two-blocks without a restart T1 9 of 9 (it saw 3 of 10 before). No restart is needed after changing city any more.
- **A new city cannot be built from the globe in the HTML UI.**
  The Twin builds and loads cities (`POST /cities/builds`), but the page draws the baked Tunis geometry in `real_map.js`, not the Twin's world, so a new city would load and still show Tunis.
  Plan 6.2 needs the React viewer, which draws from the Twin. Left unbuilt on purpose.
- **Barrier closed for a pedestrian hit.**
  CIVIS asks for `set_barrier_state` on incidents the Twin does not count as an accident, and the Twin refuses (`no_open_accident_at_incident`).
  Reproduced on 2026-12-11 on a Tunis T1 run started from the page: the Brain asked for `set_barrier_state` on `inc-0001`, the Guardian allowed it, the Twin answered `rejected no_open_accident_at_incident` and the Brain recorded it as rejected (nothing assumed done).
  Cause: the Twin closes a street only around an open accident with wrecks (`engine/incident_response.py`, `set_road_state`). In a pedestrian hit the car drives on, so there is none. On the two-block map the same call succeeded, so the plan is right only some of the time.
  Why the Brain asks: its `collision_control` goal (`brain/src/civis_brain/operations.py`) adds police plus a barrier for any CCTV collision, and a pedestrian hit and a car crash reach it as the same evidence (a `collision` camera anomaly and an emergency call). It cannot tell them apart, so the Twin's refusal is the correct safety net and the Brain records it as rejected.
  A real fix needs one more signal from the Twin (for example the struck party in the camera anomaly) or the Brain asking the Twin whether the incident has wrecks first; that is a contract change for the layer owners, so it is left as a decision, not patched here.
- **Scenarios on the Tunis package (Twin).**
  With the pattern above, T3 and T4 pass 9 of 9 there.
  T2 (car crash) cannot run: the Twin logs `no signalised junction where a left turn crosses a straight-on lane, with parking on every street`, the 0.45 km2 window has none.
  T1 (pedestrian hit) was missing for a timing reason and is fixed (2026-12-11): the pedestrian was released 6.4 s before the car arrives, a value tuned for the two-block crosswalk (20 m); on Tunis's 8.7 m one it was across before the car (closest approach 2.9 m).
  `ped_release_lead_s()` in `twin/src/twin/world/scenarios.py` now shortens the lead for a narrower crosswalk (fitted on that one crosswalk) and keeps 6.4 s exactly from 20 m up, so the two-block run is unchanged (pinned test passes).
  On Tunis the incident now happens at 48.8 s on seeds 1, 2 and 7, and the stack passes T1 9 of 9 there. Fitted on one real crosswalk only, so another city may need a look.
  Still open: T2 needs a junction the 0.45 km2 window lacks, so it needs a larger Tunis window (network build, about 5 minutes).
- **Checked against the Guardian of `e219ab8` (2026-12-11, thegreenXD).**
  After pulling it: T1 to T4 pass 9 of 9, G1 to G7 pass on a freshly restarted stack, its own 84 tests pass, and the UI's Guardian routes still work.
  G1 and G5 fail when run after other scenarios without a restart (they need the Twin's dry, fresh state), so restart before the attacks.
  It does not fix the two items below: the real city is still judged `unknown_sensor` (RED 20 s after loading Tunis), and CIVIS still does not call `POST /v1/actuator-calls`.
- **Back-to-back scenarios lose the emergency call (Twin): fixed.**
  The call window (5 calls per zone, 2 per incident, per minute) carried over between runs and incident ids restart at `inc-0001`, so T2 right after T1 emitted no call and stalled.
  `ReadingCadence.reset_calls()` now runs on every new run (tests in `test_reading_cadence.py`); T1 then T2 with no pause passes 9 of 9.
- **The Guardian judges 9 of Tunis's 448 sensors `unknown_sensor` (RED).**
  It does reload the Twin's topology when the city changes, so the sensor list is not the problem.
  The cause is one id pattern in `guardian/config/registry.json`: `air_quality` accepts only `^aq-zone-[0-9]{2}$`, and the real city names them `aq-zone-r00-c01` and so on.
  Changing it to `^aq-zone-[a-z0-9-]+$` (tested in a scratch copy only, `guardian/` untouched) keeps the Guardian GREEN on Tunis for 90 s.
  Needs the Guardian team to widen that pattern.
- **Guardian anomaly floor.**
  The Guardian's pipeline ignores `ANOMALY_MIN_SCORE` outside the Brain profile, so during warm-up it marks many readings "suspicious".
  We keep a patch for a local copy in `twin/tools/integration/guardian-native-anomaly-floor.patch`.
  It is a proposal for the Guardian team.
  Do not edit `guardian/`.
- **City build stalls at 5%.**
  When the public OpenStreetMap servers are down or slow, the builder waits without a clear error.
  Needs a timeout and a message (plan 6.2).
- **Cars on a real map are capped by parking bays.**
  The current window supports about 112 cars.
  More needs a larger window or through traffic from the map edge.
- **The Brain keeps only its last 1000 events in memory.**
  Plan 1.6 adds an archive.

## Order of work

1. Start from this branch.
   It already holds the city builder and the pedestrian behaviour work, so there is nothing to merge first.
   Open a pull request to `main` from here when you are ready, rebasing onto the latest `main` first.
2. Phase 2: seeded scenarios.
3. Phase 1: Twin additions (metrics, outbox, stats, archive, estimates, signal spike).
4. Phases 3 and 4: proxy, data layer, design system.
5. Phase 5 onwards: screens, cities, profiles, verification.

Phases 1 and 2 do not touch the viewer, so one person can do them while the other starts phases 3 and 4.
Agree who owns which branch before starting, so two people never edit the same files.

## Decisions

Mark each with the date and who decided.

1. Profile analysis: offline batch per city with synthetic fallback (proposed).
2. Seeded messages from a pool, live generation only in free play (proposed).
3. Forecast and risk as rule-based estimates (taken, built in Phase 1).
4. The Brain has no operator approval mode, so "Waiting for the operator" is removed (2026-12-11, found in the code).
5. The UI is the HTML prototype served live, not a React port into `twin/src/viewer` (2026-12-11, decided by Seif).
   This replaces the plan's decision that the prototype is a design reference only.
   Phases 3 to 6 were done in the HTML UI: `serve.py` instead of nginx, `live*.js` instead of components.

## How to stay aligned

- **Contracts are tests.**
  The Twin, Guardian and Brain interfaces are frozen.
  Adapter contract tests and the seeded scenario tests fail when someone breaks shared behaviour.
- **One concern per branch,** merged by rebase, with small commits.
- **Status lives here.**
  Update the table above when a pull request merges.
- **Partner folders are not ours.**
  `brain/` and `guardian/` belong to their teams.
  Ask them through the agreed channel, and bring them a reproducible case.
- **Never start the stack for the other person.**
  Say which command you need running and why.

## Not in this repo

- The Groq and YouTube experiments for citizen profiles.
  Phase 7 needs them written again, and needs your own Groq and YouTube keys.
- The Unity viewer. It is out of scope.

## Secrets

Nothing secret is in git.
`gen_secrets.py` creates fresh local keys for the integration stack.
For the Groq and YouTube keys, create your own or ask the team.
Share them through a secrets manager or an encrypted message, never in a commit, an issue or a chat log.

## Run it

```
cd twin && uv run pytest
cd twin/src/viewer && npm test
cd twin/tools/integration && ./stack.sh restart all
```

See `twin/tools/integration/README.md` for the one-time setup.
