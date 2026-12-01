# Guardian pre-integration status

## Verified locally
- Python source compiles.
- Full automated suite: 132 passed, 1 skipped.
- Native and Brain-profile contract/adversarial tests pass.
- T5 synthetic fake flood, quarantine, replay, HMAC, frozen sensor, liveness refresh and actuator consistency are covered by tests.

## Deliberately not faked before integration
These require the real partner environment and cannot be fixed inside Guardian alone:
1. Broker ACL: Twin must be permitted to read `guardian/quarantine/#` and, if native containment is used, `guardian/control/#`.
2. Real CA, MQTT password, `twin-guardian.key`, and `guardian-brain.key` must be supplied outside the repository.
3. `partner_check.py` must be run against the real Brain broker.
4. Brain/Twin-specific `guardian/control` operations beyond the documented `reset` operation require the partner's exact message contract. Unknown operations remain fail-closed and audited rather than guessed.
5. Final thresholds should be confirmed against the real Twin reading period/noise.

## Integration rule
Do not weaken signature checks, replay protection, schema validation, quarantine thresholds, or TLS just to make partner integration pass. Fix the partner contract/configuration instead.
