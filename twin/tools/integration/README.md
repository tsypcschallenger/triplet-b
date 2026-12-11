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
- `*.env.example`: the settings the stack reads. Real values are never committed.

## Set up (once)

1. Copy the partner code into `src/`, so nothing is ever built inside `brain/` or `guardian/`:
   `mkdir -p src && git archive origin/main brain guardian | tar -x -C src`
2. Create one virtual environment per partner (`venv-brain`, `venv-guardian`) and install each partner's requirements from its own folder under `src/`.
3. Copy `secrets.env.example` to `secrets.env`, `guardian.env.example` to `guardian.env` and `phase2.env.example` to `.env.phase2`, and fill the values.
   The keys in `secrets.env` and `.env.phase2` must match.
   Ask the team for the values. They are never in git.
4. For TLS runs, create a certificate authority and the client certificates under `certs/` as the Guardian's docs describe (`guardian/INTERFACE.md`).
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
