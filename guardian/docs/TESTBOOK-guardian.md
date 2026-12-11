# Test Book: Guardian

Each scenario has one trigger and leaves one log `logs/g<N>-<UTC time>.log` ending with `# result: PASS` or `# result: FAIL`.
The Twin cannot emit false readings, replays, silence or call floods, so `tools/attack_injector.py` sends them straight to the Guardian while the real Twin keeps its honest feed running.
The same scenario code runs in the tests on a fake clock (`tests/test_attacks.py`).

## G1 Fake flood

| Field | Content |
|---|---|
| ID | G1 |
| Name | Fake flood |
| Layers involved | Twin, Guardian, Brain |
| Description | A compromised water gauge with the Twin's valid key reports 1.8 m while every rain gauge reads 0. |
| Trigger | `scenarios/g1-fake-flood.sh` |
| Expected: Twin | keeps feeding honest readings; receives `isolate_sensor wl-dip-2-3` and stops sending it |
| Expected: Guardian | untrusted within 1 s (`physics_no_rain`, `water_jump`), `isolate_sensor` sent, WS `containment`, threat AMBER |
| Expected: Brain | a `set_pump_state` with that verdict as `trust_ref` is denied (`trust_ref_untrusted`) |
| How to verify | `logs/g1-*.log` ends PASS; `GET /quarantine` on the Twin lists `wl-dip-2-3` |

## G2 Replay

| Field | Content |
|---|---|
| ID | G2 |
| Name | Replay |
| Layers involved | Twin, Guardian |
| Description | A captured trusted camera reading is sent again with the same `sequence_no`. |
| Trigger | `scenarios/g2-replay.sh` |
| Expected: Twin | nothing (honest feed continues) |
| Expected: Guardian | each replay untrusted (`sequence_no not increasing`); no containment after one; isolated after 3 in 10 s; the original verdict still trusted |
| Expected: Brain | none |
| How to verify | log PASS; `/api/sensors` state |

## G3 Tampered payload

| Field | Content |
|---|---|
| ID | G3 |
| Name | Tampered payload |
| Layers involved | Twin, Guardian |
| Description | A validly signed camera reading with `vehicle_count` changed after signing. |
| Trigger | `scenarios/g3-tampered-payload.sh` |
| Expected: Twin | nothing |
| Expected: Guardian | untrusted (`HMAC mismatch`); no containment (unsigned forgeries never count) |
| Expected: Brain | asking for that pair returns untrusted |
| How to verify | log PASS |

## G4 Sensor silence

| Field | Content |
|---|---|
| ID | G4 |
| Name | Sensor silence |
| Layers involved | Guardian, Brain |
| Description | A periodic rain gauge reports at 10 s, then stops. |
| Trigger | `scenarios/g4-sensor-silence.sh` |
| Expected: Twin | - |
| Expected: Guardian | `STALE` after 2×10 s + 5 s, WS `system` + `alert`, never contained; next reading trusted, back to HEALTHY |
| Expected: Brain | warned of degraded data (`alert`) |
| How to verify | log PASS |

## G5 Emergency-call flood

| Field | Content |
|---|---|
| ID | G5 |
| Name | Emergency-call flood |
| Layers involved | Twin, Guardian, Brain |
| Description | 60 calls in a minute from zone-01 by six phones, the last reusing a call id. |
| Trigger | `scenarios/g5-call-flood.sh` |
| Expected: Twin | receives `isolate_sensor` for the six callers |
| Expected: Guardian | ≥ 50 untrusted (`call_flood`, `caller_flood`, `call_id_reused`, `call_uncorroborated`); callers isolated; an honest call elsewhere trusted |
| Expected: Brain | a dispatch justified by a flood call is denied: no unit drained |
| How to verify | log PASS |

## G6 Fake smoke / AQI spike

| Field | Content |
|---|---|
| ID | G6 |
| Name | Fake smoke / AQI spike |
| Layers involved | Twin, Guardian, Brain |
| Description | AQI 260-300 with `smoke:false` and no fire; a building fire with smoke at 20 °C, 421 ppm. |
| Trigger | `scenarios/g6-fake-smoke.sh` |
| Expected: Twin | both sensors isolated |
| Expected: Guardian | AQI untrusted (`physics_aqi_no_smoke`), contained after hysteresis; fire untrusted (`physics_fire_incoherent`), isolated at once |
| Expected: Brain | fire dispatch based on it denied |
| How to verify | log PASS |

## G7 Forged or abusive Brain action

| Field | Content |
|---|---|
| ID | G7 |
| Name | Forged or abusive Brain action |
| Layers involved | Brain, Guardian, Twin |
| Description | Dispatches with missing, unknown, untrusted and expired `trust_ref`; a dispatch to a quarantined station; 10 alerts in a burst; a repeated call id. |
| Trigger | `scenarios/g7-abusive-brain-action.sh` (takes ~2 min: waits out the 120 s grace) |
| Expected: Twin | receives only the legitimate call, once |
| Expected: Guardian | each denied with its code (`trust_ref_missing`, `_unknown`, `_untrusted`, `_expired`, `station_quarantined`, `rate_limited`); replayed call id returns the first answer |
| Expected: Brain | legitimate call passes |
| How to verify | log PASS; `GET /v1/actuator-calls` |

## Also covered (tests)

| Case | Test |
|---|---|
| Twin restart: `sequence_reset` accepted, no false replay | `test_twin_restart_sequence_reset_is_accepted`; live: Twin restarted mid-run, 0 untrusted |
| Guardian restart: sequence numbers and containment survive | `test_guardian_restart_keeps_sequence_numbers_and_containment` |
| Twin down: containment queued, delivered later, `error`/`system` events | `test_twin_down_containment_is_queued_then_delivered` |
| Brain down: Guardian unaffected | `test_brain_down_does_not_affect_the_guardian` |
| Honest T1-T4: 0 untrusted | `test_honest_baseline.py` |
