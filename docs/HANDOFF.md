# Handoff: wiring the new UI to the whole system

Read this first.
It says where the work stands, what to build in which order, and how to keep two people aligned.
Whoever changes a decision edits this file in the same pull request.

## The goal

Port the new UI into the React viewer (`twin/src/viewer`) and connect it to the Twin, the Guardian and the City Brain, so every widget shows real data or a labelled estimate.

- The plan: `twin/docs/ui-integration-plan.md`
- Which widget gets its data from where: `twin/docs/ui-widget-sources.md`
- The design reference (a standalone prototype): `twin/docs/ui-reference/`
- The integration test stack: `twin/tools/integration/`
- Rules for working with Claude on this repo: `docs/claude-team-rules.md`

## State at handoff

Fill in and keep current.

| Item | State |
|---|---|
| Layers integrated on the two-block map | Twin, Guardian and Brain run together. The containment check passes 23 of 23. |
| Scenarios T1 to T4 on the stack | T4 (flood) was the last one run. Its Guardian result needed a local patch (see below). The state of T1 to T3 after the partners' latest update is not recorded: re-run them with `check_scenarios.py`. |
| Seeded scenarios | Not pinned yet. The Twin accepts a seed, but there are no default seeds and determinism is not proven. |
| City builder, 500 pedestrians | On branch `feat/city-builder`, not merged. |
| Pedestrian behaviour | On branch `feat/pedestrian-behaviour`, not merged. |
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
- **The Brain keeps only 5000 events.**
  Plan 1.6 adds an archive.

## Order of work

1. Merge the pending branches, in this order: `feat/city-builder`, then `feat/pedestrian-behaviour` if still wanted.
   Rebase each onto the latest `main` first.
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

## Secrets

Nothing secret is in git.
Ask the team for the values listed in `twin/tools/integration/*.env.example` and for the Groq and YouTube keys.
Share them through a secrets manager or an encrypted message, never in a commit, an issue or a chat log.

## Run it

```
cd twin && uv run pytest
cd twin/src/viewer && npm test
cd twin/tools/integration && ./stack.sh restart all
```

See `twin/tools/integration/README.md` for the one-time setup.
