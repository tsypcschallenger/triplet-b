# Integration harness

Runs the Twin, the City Brain, the Guardian and an MQTT broker as local processes, and checks that the layers work together.
It starts them in order on clean state, so a change is never tested against a half-restarted stack.

Ports: Twin 8011, Brain 8012, Guardian 8013, broker 1883 (8883 with TLS).

## What is here

- `stack.sh`: `start | stop | restart | status` for `twin | brain | guardian | broker | all`.
- `check_containment.py`: the Guardian's quarantine and release path end to end (23 checks).
- `check_identity.py`: asks the Guardian over JSON-RPC, as the Brain would, for the verdict of a Brain reading id.
- `check_scenarios.py`: runs T1 to T4 and summarises the verdicts, the Brain's findings and its candidate actions.
- `watch_t4.py`, `why_rejected.py`: helpers for reading the flood scenario and the Guardian's rejections.
- `guardian-native-anomaly-floor.patch`: our local patch to a copy of the Guardian (it ignored `ANOMALY_MIN_SCORE` outside the Brain profile).
  It is a proposal for the Guardian team, not a change to their folder.
- `gen_secrets.py`: creates the three secret files with fresh keys.
- `*.env.example`: the settings the stack reads. Real values are never committed.

## Set up (once)

1. Copy the partner code into `src/`, so nothing is ever built inside `brain/` or `guardian/`:
   `mkdir -p src && git archive origin/main brain guardian | tar -x -C src`
2. Create one virtual environment per partner (`venv-brain`, `venv-guardian`) and install each partner's requirements from its own folder under `src/`.
3. Run `python3 gen_secrets.py`.
   It writes `secrets.env`, `guardian.env` and `.env.phase2` with fresh random keys that match across the layers, readable only by you, and never prints a key.
   It does not overwrite existing files.
   The `*.env.example` files only document which settings exist.
   To work with the same keys as a teammate, ask them for their three files instead.
4. TLS between the layers is optional: the default run uses plain MQTT and HTTP.
   For a TLS run (`TLS=1 ./stack.sh restart all`) create a certificate authority and client certificates under `certs/` as the Guardian's docs describe (`guardian/INTERFACE.md`).
5. Docker must be available for the broker.

## Run

Run the scripts from this folder: they read `secrets.env` and `src/` by relative path.

```
./stack.sh restart all
./stack.sh status
venv-guardian/bin/python check_containment.py
python3 check_scenarios.py t1 t2 t3 t4
```

Restart the whole stack after any change to one layer.
Restarting a single layer made the others act on stale state (see the project notes).

## Rules

- Never commit `secrets.env`, the `.env` files, `certs/`, `run/`, `logs/`, `src/` or a virtual environment (`.gitignore` here covers them).
- Never print a key.
- Do not edit `brain/` or `guardian/`: they belong to the partner teams.
