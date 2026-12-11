# Plug and run

How to get the triplet running on a new machine, from an empty folder to a city you can watch and test.
Pick the way to run that fits what you need (section 4); each one is a few commands.

## 1. What you get

| Layer | Folder | What it does | Port |
|---|---|---|---|
| Twin | `twin/` | The simulated city: traffic, people, accidents, fires, floods, emergency units. Sends signed sensor readings and takes actuator calls. | 8001 |
| Viewer | `twin/src/viewer/` | The city in 3D, live, with scenario buttons and the timeline of all three layers | 8080 |
| HTML Twin UI | `twin/docs/ui-reference/`, served by `twin/tools/ui_live/` | The new UI with the real map of Tunis, live from the Twin (section 4.5) | 8090 |
| City Brain | `brain/` | Decides what to do about incidents | 8002 |
| Guardian | `guardian/` | Judges whether each reading can be trusted | 8003 |

The Twin ships with mocks of the City Brain and the Guardian (`twin/mocks/`), so it runs fully on its own.

## 2. Prerequisites

| Tool | Version | For |
|---|---|---|
| Git | any | getting the code |
| Docker Desktop (or Docker Engine with Compose v2) | recent | the one-command runs |
| uv | 0.4 or later | running the Twin and its tests without Docker |
| Python | 3.12 (uv installs it) | the Twin, the scripts |
| Node.js | 20.19 or later (Vite 8) | the viewer without Docker, its tests |
| Linux, macOS or WSL | | the three-layer integration stack (`stack.sh` uses `setsid`) |

On Windows, before cloning, keep shell scripts runnable by bash:

```
git config --global core.autocrlf input
```

If you already cloned with `autocrlf=true`, set it in the clone, then check the files out again: `git rm --cached -r . && git reset --hard` (only with no local changes).

## 3. Get the code and the local files

```
git clone https://github.com/tsypcschallenger/triplet-b.git
cd triplet-b
git switch feat/new-ui
```

Some files are never committed: they hold keys, personal data or rebuilt data.
Ask the team for them and put each one here:

| File | Where it goes | Needed for |
|---|---|---|
| `meta.json`, `world.json` of a built city | `cities/<slug>/`, for example `cities/box-36.8005n-10.1828e-0.45km2/` | loading that real city without rebuilding it |
| `faces.zip` | unzip into `twin/docs/ui-reference/data/` so that `.../data/faces/f001.jpg` exists | the design prototype's citizen photos |
| `profile_mapping.py`, `timing.py`, `yt.py`, `yt_export.py`, `.env` | `.temp/groq-profiles/` (all in one folder) | the citizen profile experiments (plan phase 7) |
| `secrets.env`, `guardian.env`, `.env.phase2` | `twin/tools/integration/` | the three-layer stack; or create fresh ones (section 4.4) |

Keep them out of git: add these lines to `.git/info/exclude`:

```
.temp/
CLAUDE.md
twin/docs/ui-reference/data/faces/
twin/cities/
```

`cities/*` and the `.env` files are already in `.gitignore`.
YouTube data written by `yt_export.py` stays in `.temp/` and is deleted by 2027-01-10.

## 4. Run it

### 4.1 The Twin alone, with its mocks (fastest, Docker)

```
cd twin
docker compose up --build
```

| Open | What |
|---|---|
| http://localhost:8080 | the city in 3D, live, with scenario buttons and city controls |
| http://localhost:8080/timeline | the live timeline of the three layers |
| http://localhost:8001/docs | the Twin's API, try any endpoint here |
| http://localhost:8002 | the mock City Brain's console |
| http://localhost:8003 | the mock Guardian's console |

Stop with `Ctrl+C`, then `docker compose down`.

### 4.2 The whole triplet from the root (Docker, also the way to deploy)

```
python scripts/init_env.py      # once: writes .env with a fresh random key for every secret; never printed, never committed
docker compose up --build
```

This starts all three layers and the page, wired together:

| Service | Address | What it is |
|---|---|---|
| `twin` | http://localhost:8001 | the simulated city |
| `brain` | http://localhost:8002 | the City Brain (CIVIS), sending its chosen responses through the Guardian's audit |
| `guardian` | http://localhost:8003 | NexaGuard, with its console |
| `ui` | http://localhost:8090 | the Twin page with the scenario buttons T1 to T4 |
| `viewer` | http://localhost:8080 | the 3D viewer |

Every key comes from `.env`, and each service receives only the ones it needs. Compose refuses to start if one is missing.
Built cities in `cities/` are mounted into the Twin (`TWIN_CITY_DIR=/cities`); a clone starts on the two-block map.

Prove it end to end against the containers (from `twin/tools/integration`, with Python 3):

```
E2E_TWIN_URL=http://localhost:8001 E2E_BRAIN_URL=http://localhost:8002 E2E_GUARDIAN_URL=http://localhost:8003 \
E2E_ENV=../../../.env python check_e2e.py t1        # t1 to t4: nine hops each, exit code 0 only when all pass
```

**Deploying it.** The page holds every layer's operator key on its server and is published on `localhost` only (`UI_BIND`).
To serve it beyond one machine, put your own sign-in (a reverse proxy with authentication, over HTTPS) in front of the `ui` service and only then set `UI_BIND=0.0.0.0`.
Do not publish the layers' own ports (8001 to 8003) to the internet: they are the partners' doors and the Guardian's console.
Optional settings (`UI_PORT`, `TWIN_SEED`, `CIVIS_PHASE2_EXECUTE`, live messages) are listed in `.env.example`.

### 4.3 The Twin and the viewer without Docker (for development)

Twin, from `twin/`:

```
uv sync
TWIN_CITY_DIR=../cities LOG_DIR=../logs uv run uvicorn twin.main:app --port 8001
```

On PowerShell: `$env:TWIN_CITY_DIR="../cities"; $env:LOG_DIR="../logs"; uv run uvicorn twin.main:app --port 8001`.
Without `TWIN_CITY_DIR` the Twin looks for cities in `twin/cities/`.

Viewer, from `twin/src/viewer/`, in a second terminal:

```
npm install
npm run dev
```

It serves on http://localhost:5173 and reaches the Twin through its `/twin` proxy (`vite.config.ts`).
Set `TWIN_OPERATOR_KEY` in `twin/src/viewer/.env.local` if the Twin has one; the key never reaches the browser.

### 4.4 All three real layers (the integration stack)

Linux, macOS or WSL only. From `twin/tools/integration/`, once:

```
mkdir -p src && git archive origin/main brain guardian | tar -x -C src    # partner code, copied: never built in place
python3 -m venv venv-brain    && venv-brain/bin/pip install -r src/brain/requirements.txt
python3 -m venv venv-guardian && venv-guardian/bin/pip install fastapi uvicorn httpx websockets pydantic   # NexaGuard, see src/guardian/pyproject.toml
python3 gen_secrets.py        # fresh matching keys, or adds the ones an older secrets.env lacks; never prints them
```

Then, each time:

```
./stack.sh restart all        # Twin 8011, Brain 8012, Guardian 8013 (console on http://127.0.0.1:8013/).
                              # The Brain sends the responses it chose through the Guardian's audit itself.
./stack.sh status
```

Always restart the whole stack after a change to one layer: a single restarted layer leaves the others on stale state.
Full details: `twin/tools/integration/README.md`.
The Guardian's own attack scenarios run against the live stack: `cd src/guardian && ../../venv-guardian/bin/python tools/run_scenario.py g1` (g1 to g7), on a freshly restarted stack.
For the Twin's map of Tunis, put the city package from `cities/` into `twin/cities/` before starting.

### 4.5 The HTML Twin UI, live

With the stack running, from `twin/tools/ui_live/`:

```
TWIN_URL=http://127.0.0.1:8011 TWIN_OPERATOR_KEY=<from secrets.env> \
GUARDIAN_URL=http://127.0.0.1:8013 OPS_API_KEY=<from secrets.env> \
BRAIN_URL=http://127.0.0.1:8012 BRAIN_SCENARIO_KEY=<from secrets.env> \
  python3 serve.py --port 8090
```

The server adds each layer's key itself, so no key reaches the browser.

Open http://127.0.0.1:8090/#Monitoring/traffic/District/morning/real for the real map.
The bar at the top says which layers answer and has the T1 to T4 buttons.
What is live and what is drawn by the page: `twin/tools/ui_live/README.md`.
Each tab shows the Twin's data, a labelled estimate, or nothing: `twin/docs/ui-widget-sources.md` lists every widget with its source.
The Guardian tab shows each sensor's trust and has the operator's Release button for a contained sensor.
The Brain tab shows the Brain's decisions, its status and the calls the Twin received.
The globe (click the globe icon at the top left) lists the cities the Twin has, shows the Twin's seeds, and opening a city loads it into the Twin.
The Twin refuses to load a city while a scenario is running, so wait for it to finish.

### 4.6 Citizen profiles (optional, offline)

A city's Citizens tab shows a profile: what residents say about traffic, a risk estimate and sample messages.
Without a profile file the Twin serves a synthetic one built from the population and an assumed age mix, and says so.
To build a real one, from `twin/`, with `GROQ_API_KEY` and `YOUTUBE_API_KEY` in the environment or in an untracked env file:

```
TWIN_CITY_DIR=<city dir> uv run python tools/profiles/build_profiles.py --city <package slug> --videos ID1,ID2 --env <env file>
```

It reads the comments of those videos, labels them with Groq, and writes `profiles.json` next to the city's `world.json`.
The file holds counts and a few AI-written messages only: no comment text, no names.
Restart the stack afterwards so the Twin reads it.

#### Live messages in free play (off by default)

Seeded and test runs use the pool of messages in the profile. In free play the Twin can also write fresh ones with Groq, on its side only (the browser never sees a key):

```
TWIN_LIVE_MESSAGES=1  GROQ_API_KEY=<key>  uv run uvicorn ...        # also TWIN_LIVE_MESSAGES_PER_MIN (default 4), TWIN_LIVE_MESSAGES_DAILY (default 50)
```

To switch it on in the local stack, put `GROQ_API_KEY=<key>` in `twin/tools/integration/live.env` (never committed); `./stack.sh restart all` then starts the Twin with it. It is rate limited, cached for two minutes per city, capped per day, and sees only the profile's counts. `POST /live-messages/kill` (operator key) stops it at once, `/live-messages/revive` lifts that, `GET /live-messages/status` shows the budget used. The Citizens tab labels these "AI-generated"; when the worker is off, spent, killed or failing, it shows nothing.

## 5. Run a scenario

Each Test Book scenario starts with one trigger and leaves one log in `logs/`, ending in `# result: PASS` or `FAIL`.

| ID | Scenario | Pinned seed |
|---|---|---|
| t1 | Pedestrian hit on a crosswalk | 7 |
| t2 | Car crash at a junction | 4 |
| t3 | Fire in a building | 7 |
| t4 | Flash flood from rain | 3 |

Three ways, all the same run:

- the `Run T1` to `Run T4` buttons in the viewer;
- `docker compose run --rm scenario t1` (from `twin/`);
- `python3 twin/scenarios/trigger.py t1 [--seed N] [--speed X] [--brain auto|operator]` with `TWIN_URL` and `TWIN_OPERATOR_KEY` set.

Without `--seed` a scenario runs with its pinned seed, so the same trigger gives the same run.
On the integration stack, `python3 check_scenarios.py t1 t2 t3 t4` runs all four with their seeds and summarises each layer.
To prove the three layers work together, run `python3 check_e2e.py t1` (or t2, t3, t4) in `twin/tools/integration`.
It follows the scenario from the Twin's incident, through the Guardian's verdicts, the Brain's decision and the Guardian's audit of the Brain's call, to the Twin's unit on scene and the Brain seeing the result.
Each of the nine hops is read from the layer that did it; `9/9 hops passed: END TO END OK` and exit code 0 mean the chain is whole.

## 6. Check that it works

Every operator endpoint needs the header `X-Operator-Key` (the `TWIN_OPERATOR_KEY` value; `dev-only-operator-key` in the Docker runs).

```
curl http://localhost:8001/health
curl http://localhost:8001/live/status
curl -H "X-Operator-Key: dev-only-operator-key" http://localhost:8001/connection
curl http://localhost:8001/cities
```

`/live/status` shows the scenario, its seed and the traffic; `/cities` lists the built cities the Twin found.

### Endpoints for the new UI

| Endpoint | Key | What |
|---|---|---|
| `GET /live/status` | | run, scenario, seed, and `traffic`: city congestion, each camera's, mean speed |
| `GET /live/congestion` | | the city's congestion, one point per simulated minute (one city hour), with `since` |
| `GET /connection` | operator | per link: round trip (ms), reachable, last success and error, messages per second |
| `GET /outbox?limit=&after=` | operator | the signed messages sent to the Guardian, signatures as 12 character fingerprints, with its answers |
| `GET /guardian/stats?window=3600` | operator | the Guardian's verdicts by sensor type and per minute |
| `GET /brain/decisions?limit=&since=&kind=` | operator | the City Brain's decisions, kept past its own 1000 event cap |
| `GET /estimates/forecast` | operator | congestion 1, 3 and 6 city hours on, with a band, labelled "Estimate (rule-based)" |
| `GET /estimates/risk` | operator | risk by zone with its weights and parts, labelled "Estimate (rule-based)" |

The rest of the API (sensors, actuators, units, timeline, cities) is in `twin/INTERFACE.md` and at `/docs`.

## 7. Run the tests

```
cd twin && uv run pytest              # the whole Twin suite, about 4 minutes
cd twin/src/viewer && npm test        # the viewer
```

Run the whole suite before every commit that changes behaviour, and read the result before committing.

## 8. When something goes wrong

| Symptom | Cause and fix |
|---|---|
| `stack.sh: $'\r': command not found` | the scripts were checked out with Windows line endings: see section 2 |
| `setsid: command not found` | the integration stack needs Linux, macOS or WSL |
| a port is already in use | another run is still up: `docker compose down`, or `./stack.sh stop all`; or set `TWIN_PORT`, `VIEWER_PORT` |
| `GET /cities` does not list a city | the folder is not where the Twin looks: check `TWIN_CITY_DIR` (section 4.3) and that the folder holds `meta.json` and `world.json` |
| a city build stays at 5% | the public OpenStreetMap servers are slow or down: wait or try later (a timeout is planned) |
| `401` from an endpoint | missing or wrong `X-Operator-Key` |
| the timeline shows a layer "not reachable" | that layer is not running or its address is wrong in `.env`; the Twin keeps running |
| many "suspicious" verdicts in the first minutes | the Guardian's warm-up; a proposed fix is `twin/tools/integration/guardian-native-anomaly-floor.patch` |

## 9. Where to read more

| File | What |
|---|---|
| `docs/HANDOFF.md` | where the work stands and in which order it goes |
| `twin/docs/ui-integration-plan.md` | the plan for the new UI, phase by phase |
| `twin/docs/ui-widget-sources.md` | where each widget's data comes from |
| `INTEGRATION.md` | how the three layers connect |
| `TESTBOOK.md`, `twin/docs/TESTBOOK-twin.md` | the scenarios and what each must show |
| `twin/README.md`, `twin/INTERFACE.md` | the Twin, its settings and its API |
