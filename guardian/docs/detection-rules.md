# Detection rules

Every threshold lives in `config/rules.toml` (overridable as `GUARDIAN_<KEY>`); fields and ranges in `config/registry.json`.
**Hard** findings make a reading untrusted whatever the score; soft ones subtract a penalty from 1.0, and below 0.6 the reading is untrusted.
All values were checked against the recorded honest runs T1-T4 (`tests/test_honest_baseline.py`: 0 untrusted).

| Code | Stage | Rule | Threshold | Hard? | Honest Twin behaviour it tolerates |
|---|---|---|---|---|---|
| `schema_invalid` | schema | exact envelope fields, types | - | hard | - |
| `contract_version` | schema | `== "1.0"` | - | hard | - |
| `clock_skew` | schema | timestamp within ±`max_skew_s` of now | 120 s | hard | Twin stamps wall-clock UTC; batching adds < 1 s |
| `unknown_type` / `schema_mismatch` | schema | type registered, `value` fields exact, enums | - | hard | - |
| `unknown_sensor` / `type_mismatch` / `zone_mismatch` | schema | id matches the type's pattern; fixed sensors stay in their topology zone | - | hard | callers and units are dynamic ids: no topology check |
| `unregistered_sensor` | schema | known pattern, absent from topology | 0.25 | soft | - |
| `hmac_invalid` | authenticity | HMAC over the parsed envelope | - | hard | floats re-serialise as Python wrote them |
| `replay` | freshness | `sequence_no` strictly increasing; a reset must have a newer timestamp | - | hard | `sequence_reset` on each sensor's first reading after a Twin restart |
| `sequence_gap` | freshness | forward jump ≤ 50 + 3 × elapsed/cadence; a reset starts ≤ 1000 | - | hard | Twin numbers +1 per reading |
| `tamper_duplicate` | freshness | same (sensor, epoch, seq), different payload | - | hard | a restart opens a new epoch |
| `reset_flood` / `reset_suspicious` | freshness | > 3 resets / 300 s, or a reset < 2 s after a healthy reading | 0.15 | soft | one reset per restart |
| `out_of_range` / `near_limit` | ranges | registry `hard_*` / `soft_*` | e.g. level 0..3 m (soft 1.5), AQI 0..500 | hard / 0.1 | flooded shaft reads ~1.1 m |
| `congestion_jump` | dynamics | > 0.5 within 5 s, or > 0.1 /s | 3× = hard at once | soft, hard on 2nd in a row | 60 s camera mean, limit 0.03 /s |
| `water_jump` | dynamics | rise > 0.2 m within 5 s, or > 0.03 m/s | same | same | stilling well damped to 0.008 m/s |
| `aqi_spike` / `rain_jump` | dynamics | > 15 AQI/s, > 8 mm/h/s | same | same | 60 s / 90 s means |
| `physics_no_rain` | physics | level > 0.05 m and rising with no gauge > 0 and no rain within 600 s | - | hard if gross/above 1.5 m, else soft then hard | one cloud covers the map; shaft drains in ~2 min |
| `standing_water_no_rain` | physics | level high, not rising, no rain remembered | 0.2 | soft | after a Guardian restart |
| `physics_flow_dry` | physics | flow > 0.05 m³/s with level ≤ 0.01 m | 0.3 | soft, then hard | - |
| `physics_aqi_no_smoke` | physics | AQI > 150 or > baseline+60 with smoke=false and no fire within 300 s | 0.45 | soft, then hard | smoke drifts over the map; any fire explains it |
| `smoke_without_fire` | physics | `smoke=true`, no building fire anywhere | 0.3 | soft | the Twin flags smoke in every zone during a fire |
| `physics_fire_incoherent` | physics | smoke with temp < 30 °C and CO2 < 600 ppm | - | hard | fire sensor reads ≥ 58 °C, 880 ppm when smoke trips |
| `fire_hot_no_smoke` / `fire_air_flat` | physics | > 250 °C no smoke; fire > 240 s with flat zone AQI | 0.2 | soft | - |
| `cctv_uncorroborated` | physics | collision while camera flows freely and nobody called | 0.15 | soft | - |
| `unit_unknown_incident` | physics | unit status for an incident no audited dispatch named | 0.05 | soft (hard with STRICT) | the mock Brain calls the Twin directly |
| `call_id_reused` | behaviour | call id seen before | - | hard | - |
| `call_flood` | behaviour | > 8 calls / zone / min | - | hard (soft for a new caller with evidence) | Twin caps 5 / zone / min, 2 / incident |
| `caller_flood` | behaviour | > 3 calls / caller / min | - | hard | - |
| `call_uncorroborated` | behaviour | ≥ 4 calls in a zone with no camera/CCTV/fire/water evidence in 180 s | 0.25 | soft | - |
| `sensor_flooding` | behaviour | gap < 0.5 × cadence | 0.2, hard after 3 in a row | soft | the end of a fire (`smoke_detected:false`) is sent at once |
| `stale` | liveness | silent > 2 × cadence + 5 s | - | event only, never contained | contained sensors are silent by design |
| `overruled` / `contained_sensor_reporting` | service | operator distrust; a contained sensor still talking | - | hard | - |

Containment: 3 signed untrusted readings in 10 s, or at once for `physics_no_rain`, `physics_fire_incoherent`, `out_of_range`, `tamper_duplicate` and hard dynamics.
