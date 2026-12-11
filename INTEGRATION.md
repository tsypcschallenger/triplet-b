# Integration

How the three layers connect.
Agreed jointly by all three teams; keep it in sync with each `INTERFACE.md`.

## 1. Architecture

```mermaid
flowchart LR
    Twin[Twin<br/>sensors + actuators]
    Guardian[Guardian<br/>trust verdicts]
    Brain[City Brain<br/>decisions]
    Twin -- sensor stream --> Guardian
    Twin -- sensor stream --> Brain
    Guardian -- trust verdict --> Brain
    Brain -- chosen response --> Guardian
    Guardian -- audited command --> Twin
    Guardian -- containment --> Twin
```

Exported diagrams go in [`docs/diagrams/`](docs/diagrams/).

## 2. Protocol and formats

- Transport: HTTP/1.1 + JSON between all layers; the Twin also serves MCP to the City Brain; the Guardian streams its events on a WebSocket (`WS /v1/ws/timeline`).
- Data format: JSON. Twin → Guardian uses the Guardian's contract `1.0` envelope (`guardian/INTERFACE.md`); Twin → Brain the data dictionary `2026-09-17`. Timestamps ISO-8601 UTC with ms and `Z`.
- Authentication: readings signed HMAC-SHA256 (`TWIN_HMAC_SECRET`), verdicts signed (`GUARDIAN_HMAC_KEY`); `X-API-Key: TWIN_API_KEY` on the Guardian's reading door and stream; `X-API-Key: BRAIN_API_KEY` on the Guardian's Brain doors (enforced with `GUARDIAN_REQUIRE_BRAIN_KEY=1`); `X-Operator-Key` on operator APIs. No TLS yet.
- Partner addresses and secrets: environment variables only (see `.env.example`).

## 3. Message contract

| From → To | Message | Defined in |
|-----------|---------|-----------|
| Twin → Brain / Guardian | sensor reading | `twin/INTERFACE.md` |
| Twin → Guardian | `POST /v1/readings` (batch ≤ 1000, contract `1.0`) → `{results:[{verdict}|{error}]}` | `guardian/INTERFACE.md` |
| Brain → Guardian | `POST /v1/verdicts/request` `{sensor_id, sequence_no}` → verdict | `guardian/INTERFACE.md` |
| Brain → Guardian → Twin | `POST /v1/actuator-calls` (audited) → `POST /tools/{action}` | `guardian/INTERFACE.md` |
| Brain → Twin | actuator command | `brain/INTERFACE.md` |
| Guardian → Twin | `POST /tools/{isolate_sensor,quarantine_device,clear_quarantine}`; reads `GET /topology`, `GET /quarantine` | `guardian/INTERFACE.md` |
| Guardian → Twin timeline | `WS /v1/ws/timeline` events `reading, verdict, containment, system, alert, error, action` | `guardian/INTERFACE.md` |

## 4. One scenario end to end

Guardian side, G1 (fake flood), from a real run: see [`guardian/docs/INTEGRATION-guardian.md`](guardian/docs/INTEGRATION-guardian.md). _The City Brain team completes the full chain._

## 5. Failure behaviour

| Failure | Guardian does |
|---|---|
| Twin down | containment calls queued (≤ 200) and retried with backoff; `error` then `system` event when back; topology from cache |
| Twin restarts | accepts `sequence_reset` with a newer timestamp; no false replay (tested live) |
| Brain down | unaffected; the optional event push fails silently with one log line a minute |
| Guardian restarts | sequence numbers, containment and verdict counter restored from `GUARDIAN_STATE_DIR`; reconciled with `GET /quarantine` |
| invalid reading | an `untrusted` verdict with reasons (never an error), except a non-object item (`schema_invalid` error) |
| invalid Brain call | HTTP 200 `{"status":"rejected","reason":"<code>: ..."}`, nothing reaches the Twin |
| slow timeline client | dropped, never waited for |
