# Guardian architecture

One FastAPI process (port 8003), no database. State that must survive a restart (last sequence numbers, containment set, rain/fire memory, topology cache) is a JSON file in `GUARDIAN_STATE_DIR`, written atomically every 2 s when it changed and on shutdown.

## Data flow

```mermaid
flowchart LR
    Twin -- "POST /v1/readings (HMAC, X-API-Key)" --> R[api/readings]
    R --> P[detection pipeline]
    P --> V[(verdict index<br/>by sensor+seq and by id)]
    P --> S[trust/state + containment]
    P --> T[trust/threat]
    S -- "POST /tools/isolate_sensor ..." --> Twin
    Brain -- "POST /v1/verdicts/request" --> V
    Brain -- "POST /v1/actuator-calls" --> A[audit/brain_calls]
    A -- "allowed: POST /tools/{action}" --> Twin
    P & S & T & A --> B[bus]
    B -- "WS /v1/ws/timeline" --> Twin
    B -. "CloudEvents guardian.*" .-> Brain
    Twin -- "GET /topology, GET /quarantine" --> S
```

## Pipeline

Each stage is a pure function `check(reading, ctx) -> [Finding]` in `src/guardian/detect/`. `service.py` runs them in order, scores, stores the verdict, then applies consequences (state, containment, threat, timeline).

```mermaid
flowchart LR
    A[schema] --> B[authenticity HMAC] --> C[freshness / replay] --> D[ranges] --> E[dynamics] --> F[physics] --> G[behaviour] --> H[scoring]
    H --> I{hard finding<br/>or score < 0.6?}
    I -- no --> J[trusted: becomes evidence]
    I -- yes --> K[untrusted: strike if validly signed]
```

Only trusted readings update the city memory the physics stage reads, so an attacker's readings never become evidence. Only validly signed untrusted readings count as strikes, so nobody without the Twin's key can get an honest sensor cut off. Liveness is a 1 s background check, not a per-reading stage.

## Sensor state machine

```mermaid
stateDiagram-v2
    [*] --> HEALTHY
    HEALTHY --> SUSPECT: untrusted (signed)
    SUSPECT --> HEALTHY: trusted
    SUSPECT --> CONTAINED: 3 untrusted in 10 s
    HEALTHY --> CONTAINED: signed but impossible (fake flood, cold fire, gross jump)
    CONTAINED --> PROBATION: hold served (60 s, doubled per relapse), clear_quarantine
    PROBATION --> HEALTHY: 3 trusted readings
    PROBATION --> CONTAINED: any untrusted
    HEALTHY --> STALE: silent > 2x cadence + 5 s
    STALE --> HEALTHY: reports again
    HEALTHY --> OVERRULED: operator
    OVERRULED --> HEALTHY: operator
```

STALE never leads to containment: silence is a fault, not proof of attack. A contained sensor is silent by design and never goes stale.

## Background tasks

| Task | Period | Does |
|---|---|---|
| topology | at start with backoff, then on an unregistered id (30 s rate limit) | `GET /topology`, cached |
| containment worker | on demand, backoff to 30 s | delivers the bounded queue to `/tools/*` |
| reconcile | `GUARDIAN_RECONCILE_S` (10 s) | aligns with `GET /quarantine` |
| liveness | 1 s | stale sensors, hold expiry, threat level |
| state | 2 s | persists when dirty |
| brain push | per event | optional CloudEvents to the Brain, silent on failure |
