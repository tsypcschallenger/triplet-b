# Threat model

## Assets
Correct dispatch of the city's three units; the City Brain's picture of the city; the Twin's sensors staying online; the integrity of the audit trail.

## Attackers
| Attacker | Capability |
|---|---|
| A1 network attacker | reads, replays, alters messages between layers |
| A2 compromised sensor (holds the Twin's HMAC key) | sends validly signed but false readings |
| A3 prank / bot callers | floods emergency calls |
| A4 compromised or buggy City Brain | sends actions without justification, floods actions |
| A5 rogue client | connects to the timeline, calls operator endpoints |

## Attack surface and mitigations

| Interface | Threat | Mitigation | Scenario |
|---|---|---|---|
| `POST /v1/readings` | forged / altered reading (A1) | HMAC, constant-time compare, strict schema | G3 |
| | replay (A1) | strictly increasing `sequence_no`, persisted; reset rule; gap limit | G2 |
| | false but signed data (A2) | ranges, rate of change, cross-sensor physics; immediate containment | G1, G6 |
| | call flood (A3) | per-zone and per-caller limits, call id reuse, corroboration | G5 |
| | silence (fault) | liveness, alert, no containment | G4 |
| | volume DoS | 1000 per batch, 4 MB body, bounded maps everywhere | tests |
| `POST /v1/actuator-calls` | unjustified action (A4) | `trust_ref` must be ours, trusted, ≤ 120 s, sensor not contained | G7 |
| | action flood (A4) | per-action and per-zone limits; abused station quarantined | G7 |
| | duplicate | idempotency by `call_id` | G7 |
| containment | an attacker gets honest sensors cut off | only validly signed readings count as strikes; holds expire; operator overrule | G3 |
| `WS /v1/ws/timeline`, `/api/*` | eavesdropping / control (A5) | `TWIN_API_KEY`, `OPS_API_KEY`; no wildcard CORS | tests |
| slow WS client | pipeline stalls | bounded queue per client, dropped when full | tests |

## Residual risk
- A2 staying within the physics (slow, plausible drift) is not detected.
- One HMAC key for every Twin sensor: one leaked key forges all of them. Per-sensor keys need the Twin.
- No TLS between layers; keys travel in clear inside the compose network.
- `BRAIN_API_KEY` is not enforced by default (the mock Brain sends none).
- A trusted forged reading (if one ever passes) moves the sequence forward; `sequence_gap` limits this, and the operator's "trust" action re-baselines a sensor.
- Containment of an id the Twin does not know (e.g. a fake caller) is enforced only on the Guardian's side.
