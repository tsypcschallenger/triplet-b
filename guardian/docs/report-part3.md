# Guardian (NexaGuard): report summary

## Role and goals
The Guardian answers "is this data telling the truth?". It gives a signed verdict on every Twin reading within milliseconds, contains sensors that lie, and audits every City Brain action before it reaches the city. Goals: zero false alarms on honest data, every reading answered, every decision explained and logged.

## Architecture
One Python service. Readings pass a chain of nine pure checks (schema, signature, freshness, ranges, rate of change, cross-sensor physics, behaviour, liveness, scoring). Verdicts are indexed by (sensor, sequence number) for the Brain. A per-sensor state machine (healthy, suspect, contained, probation, stale, overruled) drives containment on the Twin; a sliding-window threat level (green, amber, red) tightens the audit. Everything is streamed on a WebSocket timeline and written as NDJSON.

## Tech stack and why
Python 3.12, FastAPI, httpx, pydantic, uv: the same as the Twin, so both teams read each other's code. Stdlib `tomllib`/`json` for configuration and state: one container, no database to run.

## Interfaces
In: `POST /v1/readings` (Twin), `POST /v1/verdicts/request` and `POST /v1/actuator-calls` (Brain), `/api/*` (operator). Out: verdicts, `POST /tools/{isolate_sensor|quarantine_device|clear_quarantine}` and audited forwards to the Twin, `WS /v1/ws/timeline`, optional CloudEvents to the Brain. Details in `guardian/INTERFACE.md`.

## Security measures
HMAC on readings and verdicts; constant-time key checks; strict schema; persisted replay protection; physics cross-checks against forged-but-signed data; strikes only from validly signed readings (no framing of honest sensors); rate limits on calls and actions; `trust_ref` required for every Brain action; bounded memory and queues; timeouts and retries on every outbound call; non-root container; secrets only from the environment.

## Measured results
84 tests pass. Honest T1-T4: 0 untrusted verdicts. G1-G7: PASS against the real Twin. Latency over HTTP on a laptop-class container: 28-reading batch p95 ≈ 63 ms, verdict request p95 ≈ 10 ms.

## Known limitations
Slow, plausible lies from a sensor holding the key are not caught; one shared HMAC key for all sensors; no TLS; the Brain's key is optional by default; thresholds are calibrated for the two-block city.
