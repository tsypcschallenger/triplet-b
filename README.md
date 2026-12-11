# triplet-b

A connected three-layer smart-city system: a simulated city (Twin), an operational decision-maker (City Brain) and a trust and security watchdog (Guardian).
Each layer is built by a different team and runs on its own; the root of this repo shows the complete triplet.

| Layer | Team | Folder | Key question |
|-------|------|--------|--------------|
| Twin | Onymous | [`twin/`](twin/) | What is happening in the city? |
| City Brain | _to be added_ | `brain/` | What should we do? |
| Guardian | NexaGuard | [`guardian/`](guardian/) | Is this data telling the truth? |

**Members:** _each team lists its members in its own layer README._

## One-command start

```bash
cp .env.example .env     # partner addresses and keys live here, never in code
docker compose up --build
```

Today this starts the Twin, its 3D viewer and the Guardian (console at http://localhost:8003).
Each team adds its own service to `docker-compose.yml` when its folder lands.

Run a single layer alone with its mocks: see `<layer>/README.md` (for the Twin, [`twin/README.md`](twin/README.md); for the Guardian, [`guardian/README.md`](guardian/README.md)).

## Map

| Path | What it is |
|------|-----------|
| [`INTEGRATION.md`](INTEGRATION.md) | How the three layers connect: diagram, protocol, one scenario end to end |
| [`TESTBOOK.md`](TESTBOOK.md) | Test scenarios and expected outputs |
| `<layer>/INTERFACE.md` | Each layer's Interface Card |
| `scenarios/`, `logs/` | Trigger scripts and the log of every run |
| `docs/` | Report, pitch deck, diagrams |

## Ownership

Each team commits only inside its own folder (see [`.github/CODEOWNERS`](.github/CODEOWNERS)).
Root files are shared by the triplet.
