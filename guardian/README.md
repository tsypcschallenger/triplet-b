# guardian (NexaGuard)

The trust and security layer of the triplet: is this data telling the truth?
It judges every reading the Twin sends (signature, freshness, ranges, rates of change, the city's physics, behaviour), tells the City Brain which readings to believe, cuts off sensors that lie, and audits the City Brain's actions before they reach the Twin.
Guiding principle: trust nothing by default.

```
guardian/
  INTERFACE.md      what the Guardian receives and sends (R1)
  config/           registry.json (sensor types, fields, ranges, cadence), rules.toml (every threshold, with its rationale)
  src/guardian/     the service: main.py (wiring), service.py (the pipeline's orchestration), config, signing, registry, topology
    api/            readings, verdicts, actuator_calls, operator, ws (timeline), health
    detect/         the pipeline's pure stages: schema, authenticity, freshness, ranges, dynamics, physics, behaviour, liveness, scoring
    trust/          sensor state, containment policy and delivery, threat level
    audit/          NDJSON log, the City Brain call audit
    console/        the operator console (one HTML file)
  mocks/            a mock Twin (replays honest recordings) and a mock City Brain
  tools/            attack_injector, run_scenario (G1-G7), record_honest, replay, measure_latency
  scenarios/        G1-G7, the same code live and in the tests
  tests/            unit, interop, honest baselines (fixtures/), attacks, API contract, failures
  docs/             architecture, detection rules, threat model, test book, integration, report summary
```

## Run the layer alone (R1)

From `guardian/`, with a mock Twin that replays recorded honest Twin output:

```
cd guardian && docker compose up --build
docker compose --profile brain up --build      # also the mock City Brain
```

| Open | What |
|---|---|
| http://localhost:8003 | Operator console: sensors and trust state, verdict stream, containment buttons, threat level, audit log (key: `OPS_API_KEY`, `dev-only-ops-key` by default) |
| http://localhost:8003/docs | The Guardian's API |
| http://localhost:8001/calls | What the mock Twin received on `/tools/*` |
| http://localhost:8002/api/calls | What the mock City Brain sent and what came back |

## Run it with the real layers

From the repo root, `cp .env.example .env && docker compose up --build` starts the Twin, its viewer and the Guardian.
The Twin's timeline (http://localhost:8080/timeline) shows the Guardian as connected and its events (`verdict_issued`, `guardian_containment`, `guardian_system`, `guardian_alert`, `guardian_error`).
The Guardian scenarios run against that: `scenarios/g1-fake-flood.sh` ... `g7-abusive-brain-action.sh`, or `python guardian/tools/run_scenario.py g1` (also on Windows); each leaves `logs/g<N>-<UTC time>.log` ending with `# result: PASS`.

## Tests

```
cd guardian && uv sync && uv run pytest
```

84 tests: each detection stage, HMAC canonicalisation, the state machine, the Twin's interop assertions against the real Guardian (with an independent copy of the Twin's dialect in `tests/dialect.py`), the honest baselines T1 to T4 (0 untrusted verdicts, replayed from `tests/fixtures/`), the attack scenarios G1 to G7 with a stub Twin, the API contract and failures (Twin down, slow WebSocket client, restart).

To record new honest baselines against a running Twin: start the Guardian with `GUARDIAN_RECORD_FILE=/tmp/rec.ndjson`, then `python tools/record_honest.py t1 --record /tmp/rec.ndjson` (also t2, t3, t4).
Latency: `python tools/measure_latency.py`.

## Development without Docker

```
cd guardian && uv sync
TWIN_URL=http://localhost:8001 LOG_DIR=../logs GUARDIAN_STATE_DIR=.state uv run uvicorn guardian.main:create_app --factory --port 8003
```

With the Twin running on the host (`cd twin && GUARDIAN_URL=http://localhost:8003 GUARDIAN_EXTENDED_TYPES=cctv_anomaly,building_fire,unit_status ...`), both keys must match: `TWIN_HMAC_SECRET` and `TWIN_API_KEY`.

## Known limits

See [`INTERFACE.md`](INTERFACE.md#known-limits) and [`docs/threat-model.md`](docs/threat-model.md) (residual risk).

## Members

Team NexaGuard: _names to be added_.
