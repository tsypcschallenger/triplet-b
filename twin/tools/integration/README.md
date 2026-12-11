# Integration harness

Runs the Twin, the City Brain and the Guardian (NexaGuard, HTTP only) as local processes, and checks that the layers work together.
It starts them in order on clean state, so a change is never tested against a half-restarted stack.

Ports: Twin 8011, Brain 8012, Guardian 8013. The Guardian's console is http://127.0.0.1:8013/ (operator key: `OPS_API_KEY`).

## What is here

- `stack.sh`: `start | stop | restart | status` for `twin | brain | guardian | all`. It hands each layer its keys from `secrets.env`. `STACK_BRAIN_EXECUTE=0` starts the Brain without sending its responses; `STACK_RELAY=1` also starts the relay.
- `check_containment.py`, `check_identity.py`: written for the earlier MQTT Guardian; they do not apply to NexaGuard.
  Its own attack scenarios G1 to G7 replace them: `cd src/guardian && ../../venv-guardian/bin/python -m tools.run_scenario g1` (see `guardian/docs/TESTBOOK-guardian.md`).
- `check_e2e.py [t1..t4]`: the end to end proof. Runs one scenario and follows it through nine hops, each read from the layer that did it (Twin timeline and link, Guardian verdict counts and its audit of the Brain's calls, the Brain's own status). Prints PASS or FAIL per hop with the evidence; exit code 0 only when all nine pass.
- `civis_relay.py`: no longer part of the stack. The City Brain now sends the responses it chose through the Guardian's audit itself (`brain/docs/PHASE_2.md`, "Sending chosen responses through the Guardian"), and `stack.sh` starts it that way (`STACK_BRAIN_EXECUTE=1` by default, with the Brain's key from `secrets.env`).
  The relay stays for a Brain started with `STACK_BRAIN_EXECUTE=0`: then start the stack with `STACK_RELAY=1`. Its call ids are the Brain's, so the two never send the same call twice. Its log: `logs/relay.out`.
- `check_scenarios.py`: runs T1 to T4 and summarises the verdicts, the Brain's findings and its candidate actions.
- `watch_t4.py`, `why_rejected.py`: helpers for reading the flood scenario and the Guardian's rejections.
- `guardian-native-anomaly-floor.patch`: our local patch to a copy of the Guardian (it ignored `ANOMALY_MIN_SCORE` outside the Brain profile).
  It is a proposal for the Guardian team, not a change to their folder.
- `gen_secrets.py`: creates `secrets.env` and `.env.phase2` with fresh keys, or adds the keys an existing `secrets.env` lacks.
- `*.env.example`: the settings the stack reads. Real values are never committed.

## Set up (once)

1. Copy the partner code into `src/`, so nothing is ever built inside `brain/` or `guardian/`:
   `mkdir -p src && git archive origin/main brain guardian | tar -x -C src`
2. Create one virtual environment per partner (`venv-brain`, `venv-guardian`) and install each partner's requirements from its own folder under `src/`.
3. Run `python3 gen_secrets.py`.
   It writes `secrets.env` and `.env.phase2` with fresh random keys that match across the layers, readable only by you, and never prints a key.
   It does not overwrite existing files.
   The `*.env.example` files only document which settings exist.
   To work with the same keys as a teammate, ask them for their three files instead.
4. The layers talk plain HTTP: the Guardian has no TLS yet (`guardian/INTERFACE.md`).
5. The Guardian's virtual environment: `uv venv venv-guardian --python 3.12 && VIRTUAL_ENV=$PWD/venv-guardian uv pip install fastapi uvicorn httpx websockets pydantic`.

## Run

Run the scripts from this folder: they read `secrets.env` and `src/` by relative path.

```
./stack.sh restart all
./stack.sh status
python3 check_scenarios.py t1 t2 t3 t4
```

Restart the whole stack after any change to one layer.
Restarting a single layer made the others act on stale state (see the project notes).

## Rules

- Never commit `secrets.env`, the `.env` files, `certs/`, `run/`, `logs/`, `src/` or a virtual environment (`.gitignore` here covers them).
- Never print a key.
- Do not edit `brain/` or `guardian/`: they belong to the partner teams.
