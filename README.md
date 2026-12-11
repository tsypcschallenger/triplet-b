<div align="center">

# triplet-b

### A connected three-layer smart city

**Twin** simulates it &nbsp;·&nbsp; **Guardian** keeps its data honest &nbsp;·&nbsp; **City Brain** decides what to do

![Twin](https://img.shields.io/badge/Twin-Onymous-5b9cff?style=for-the-badge)
![Guardian](https://img.shields.io/badge/Guardian-NexaGuard-3ddc97?style=for-the-badge)
![City Brain](https://img.shields.io/badge/City%20Brain-CIVIS-b07cff?style=for-the-badge)

![Python](https://img.shields.io/badge/python-3.11-3776ab?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/docker%20compose-2496ed?logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/Twin%20tests-836%20passing-3ddc97)
![Scenarios](https://img.shields.io/badge/end--to--end-T1%E2%80%93T4%209%2F9-3ddc97)

<img src="docs/images/twin-live-incident.jpg" alt="The Twin showing a live incident on the real map of Tunis, with the three layers reporting LIVE" width="92%">

</div>

A simulated city (the **Twin**), an operational decision-maker (the **City Brain**, CIVIS) and a trust and security watchdog (the **Guardian**, NexaGuard) run together. The Twin produces signed sensor readings, the Guardian judges whether they can be trusted, the Brain decides a response, the Guardian audits that response, and the Twin carries it out.

> **At a glance:** real cities from open data &nbsp;·&nbsp; four incident scenarios followed across all three layers &nbsp;·&nbsp; seven Guardian attack scenarios &nbsp;·&nbsp; citizen profiles and live AI messages &nbsp;·&nbsp; one proof page that shows a seeded run end to end

| | Layer | Team | Folder | Key question |
|---|-------|------|--------|--------------|
| 🏙️ | **Twin** | Onymous | [`twin/`](twin/) | What is happening in the city? |
| 🧠 | **City Brain** | CIVIS | [`brain/`](brain/) | What should we do? |
| 🛡️ | **Guardian** | NexaGuard | [`guardian/`](guardian/) | Is this data telling the truth? |

**Members:** each team lists its members in its own layer README.

## Proof that it is integrated

One seeded case (a pedestrian hit on the real map of Tunis, seed 7) followed across the three layers on a single page, `twin/docs/ui-reference/demo.html`. Each step lights up only when the layer that owns it has logged it:

<div align="center">
<img src="docs/images/proof-of-integration.png" alt="The proof page: eight steps across Twin, Guardian and City Brain, with a log window per layer and the map and profile imports" width="92%">
</div>

| # | Layer | What happens |
|---|---|---|
| 1 | Twin | Simulates the incident |
| 2 | Guardian | Judges the signed readings |
| 3 | City Brain | Lists the incident |
| 4 | City Brain | Picks a response and asks the Guardian |
| 5 | Guardian | Audits the call against a trusted verdict |
| 6 | Twin | Carries out the approved request |
| 7 | Twin | The unit reaches the scene |
| 8 | City Brain | Sees the outcome and closes the loop |

The same seeded run gave the same result every time we repeated it.

## How the layers work together

```mermaid
flowchart LR
    Twin["<b>Twin</b><br/>simulated city<br/>sensors and actuators"]
    Guardian["<b>Guardian</b><br/>trust verdicts<br/>audit of every command"]
    Brain["<b>City Brain</b><br/>decides the response"]
    UI["<b>Twin UI</b><br/>browser, no keys"]
    Twin -- "signed readings" --> Guardian
    Twin -- "readings, units, topology" --> Brain
    Guardian -- "trust verdict" --> Brain
    Brain -- "chosen response" --> Guardian
    Guardian -- "audited command" --> Twin
    UI -. "one proxy adds each key" .-> Twin
    UI -.-> Guardian
    UI -.-> Brain
```

1. The **Twin** simulates incidents (a pedestrian hit, a car crash, a fire, a flood) and sends every reading to the Guardian, signed.
2. The **Guardian** judges each reading through nine stages and issues a trust verdict.
3. The **Brain** reads the Twin's readings, plans a response and asks the Guardian to approve it. It never commands the Twin directly.
4. The **Guardian** audits the call against a trusted verdict and forwards it to the Twin, which can still refuse it.
5. The **Twin** dispatches the unit, closes the street or starts the pump, and the Brain sees the outcome.

Details, protocol and one scenario end to end: [`INTEGRATION.md`](INTEGRATION.md).

## See it running

<div align="center">

| The Twin on a real map | The Guardian's console |
|---|---|
| ![Twin UI](docs/images/twin-live-incident.jpg) | ![Guardian console](docs/images/guardian-console.jpg) |

</div>

The Twin page (`http://127.0.0.1:8090/`) shows the city, the incident chain, the units, and a Citizens tab with the city's profile (roles, what residents say, a risk estimate) and, in free play, live AI-written messages. The Guardian console (`http://127.0.0.1:8013/`) shows the threat level and every verdict.

| Citizens tab: profile, sample and live messages |
|---|
| ![Citizens tab with the city profile, the sample messages and live AI-written messages](docs/images/citizens-profile-and-live-messages.png) |

## Quick start

**With Docker** (all three layers and the page, one command after generating your keys):

```bash
python scripts/init_env.py   # writes .env with fresh random keys, never printed
docker compose up --build    # then open http://localhost:8090 and press T1 to T4
```

**Step by step, without Docker** (Twin, Brain, Guardian and the HTML page on one machine): see [`documentation.md`](documentation.md), section 4, and [`twin/tools/integration/README.md`](twin/tools/integration/README.md).
Run a single layer alone with its mocks: [`twin/README.md`](twin/README.md), [`guardian/README.md`](guardian/README.md), [`brain/README.md`](brain/README.md).

## What is in it

| Area | What it does | Where |
|---|---|---|
| Scenarios T1 to T4 | Pedestrian hit, car crash, building fire, flood, each followed through nine hops across the three layers | [`TESTBOOK.md`](TESTBOOK.md), `twin/tools/integration/check_e2e.py` |
| Real cities | Cities built from open data, seeded runs, a live city switch | [`twin/`](twin/), [`cities/README.md`](cities/README.md) |
| Citizen profiles | Roles, what residents say, a risk estimate, labelled sample messages, built from public comments as counts only | [`documentation.md`](documentation.md) section 4.6 |
| Live messages | Fresh AI-written citizen messages in free play, rate limited, cached, budgeted, with a kill switch; off by default | `twin/src/twin/live_messages.py` |
| Guardian attacks | Seven attack scenarios G1 to G7 against the running stack | [`guardian/docs/TESTBOOK-guardian.md`](guardian/docs/TESTBOOK-guardian.md) |
| Brain execution | The Brain sends its own chosen responses through the Guardian's audit; opt-in | [`brain/docs/PHASE_2.md`](brain/docs/PHASE_2.md) |

## Map of the repo

| Path | What it is |
|------|-----------|
| [`INTEGRATION.md`](INTEGRATION.md) | How the three layers connect: diagram, protocol, one scenario end to end |
| [`TESTBOOK.md`](TESTBOOK.md) | Test scenarios and expected outputs |
| [`documentation.md`](documentation.md) | Setup and running guide for the whole triplet |
| [`docs/HANDOFF.md`](docs/HANDOFF.md) | Current state, decisions and open items |
| `<layer>/INTERFACE.md` | Each layer's Interface Card |
| `scenarios/`, `logs/` | Trigger scripts and the log of every run |
| `docs/` | Report, pitch deck, diagrams and screenshots |

## Ownership

Each team commits only inside its own folder (see [`.github/CODEOWNERS`](.github/CODEOWNERS)).
Root files are shared by the triplet.
