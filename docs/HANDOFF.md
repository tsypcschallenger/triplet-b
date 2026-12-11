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
| Layers integrated on the two-block map | Twin, Guardian and Brain run together. The containment check passes 23 of 23. |
| Scenarios T1 to T4 on the stack | T4 (flood) was the last one run. Its Guardian result needed a local patch (see below). The state of T1 to T3 after the partners' latest update is not recorded: re-run them with `check_scenarios.py`. |
| Seeded scenarios | Not pinned yet. The Twin accepts a seed, but there are no default seeds and determinism is not proven. |
| City builder, `/cities/*` API, 500 pedestrians, population-sized crowds | On this branch (cherry-picked from our `feat/city-builder`). |
| Pedestrian behaviour (own lanes, own speeds, trapped caller) | On this branch (cherry-picked from our `feat/pedestrian-behaviour`). The full Twin suite passes with both: 715 passed, 3 skipped, 3 expected failures. |
| New UI | Prototype only. No React port yet. |

## Known open issues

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

## Decisions still open

Mark each with the date and who decided.

1. Profile analysis: offline batch per city with synthetic fallback (proposed).
2. Seeded messages from a pool, live generation only in free play (proposed).
3. Forecast and risk as rule-based estimates (proposed).
4. Whether the Brain has an operator approval mode to show.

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
