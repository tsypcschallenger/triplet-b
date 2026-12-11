# Integration: the Guardian's side

## How the layers connect

| Link | Direction | Endpoint | Key |
|---|---|---|---|
| readings | Twin → Guardian | `POST /v1/readings`, one batch per tick | `X-API-Key: TWIN_API_KEY`, HMAC `TWIN_HMAC_SECRET` |
| timeline | Guardian → Twin | `WS /v1/ws/timeline` (the Twin connects) | `X-API-Key: TWIN_API_KEY` |
| layout | Guardian → Twin | `GET /topology`, `GET /quarantine` | none |
| containment | Guardian → Twin | `POST /tools/{isolate_sensor,quarantine_device,clear_quarantine}` | `TWIN_TOOLS_API_KEY` if set |
| verdicts | Brain → Guardian | `POST /v1/verdicts/request` | `BRAIN_API_KEY` (optional) |
| actions | Brain → Guardian → Twin | `POST /v1/actuator-calls` → `POST /tools/{action}` | `BRAIN_API_KEY` (optional) |

The root compose must set `GUARDIAN_EXTENDED_TYPES=cctv_anomaly,building_fire,unit_status` on the Twin, or the Twin withholds those three types.

## One scenario end to end: G1 fake flood (real run, 2026-12-10, real Twin + Guardian)

1. **17:08:51.1Z** the attack injector posts a water level signed with the Twin's key:
   `{"sensor_id":"wl-dip-2-3","sensor_type":"water_level","zone_id":"zone-dip-2-3","sequence_no":100286,"value":{"level_m":1.8},"sequence_reset":false,...}`
2. **17:08:51.151Z** Guardian verdict `untrusted`, reasons `sequence_gap: sequence_no jumped from 286 to 100286 in 1s`, `water_jump: level_m moved +1.8 in 1.0s ... over 3x the limit`, `physics_no_rain: water rising to 1.8 m while every rain gauge reads 0 (no rain for 600s)`.
3. **17:08:51.151Z** state `wl-dip-2-3: HEALTHY -> CONTAINED`, WS event `{"type":"containment","summary":"isolate_sensor wl-dip-2-3: signed reading with impossible values: ..."}`, threat `GREEN -> AMBER`.
4. **17:08:51.157Z** the Twin logs `actuator_call_received: guardian called isolate_sensor` and `device_isolated`; it stops sending `wl-dip-2-3` and `flow-dip-2-3`.
5. **17:08:52Z** a `set_pump_state` with `trust_ref` = that verdict is answered `{"status":"rejected","reason":"trust_ref_untrusted: verdict-07110 is untrusted: ...","audit":{"decision":"denied",...}}`; nothing reaches the Twin.
6. Honest readings during the attack: 0 untrusted. Log: `logs/g1-20261210T170850Z.log`, `# result: PASS`.

## Failure behaviour
See the root [`INTEGRATION.md`](../../INTEGRATION.md) section 5. Verified: Twin restarted mid-run (0 untrusted, resets accepted); Guardian restarted (sequence state restored, Twin's `delivery_failed` only during the seconds it was down).
