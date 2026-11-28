# Integration

How the three layers connect.
Agreed jointly by all three teams; keep it in sync with each `INTERFACE.md`.

## 1. Architecture

```mermaid
flowchart LR
    Twin[Twin<br/>sensors + actuators]
    Guardian[Guardian<br/>trust verdicts]
    Brain[City Brain<br/>decisions]
    Twin -- sensor stream --> Guardian
    Twin -- sensor stream --> Brain
    Guardian -- trust verdict --> Brain
    Brain -- actuator command --> Twin
    Guardian -- containment --> Twin
```

Exported diagrams go in [`docs/diagrams/`](docs/diagrams/).

## 2. Protocol and formats

- Transport: _to be agreed by the triplet_. The Twin serves plain HTTP and MCP over the same operations (see [`twin/INTERFACE.md`](twin/INTERFACE.md)).
- Data format: _to be agreed by the triplet_.
- Authentication: _to be agreed by the triplet_ (see each `INTERFACE.md`).
- Partner addresses and secrets: environment variables only (see `.env.example`).

## 3. Message contract

| From → To | Message | Defined in |
|-----------|---------|-----------|
| Twin → Brain / Guardian | sensor reading | `twin/INTERFACE.md` |
| Guardian → Brain | trust verdict on a reading | `guardian/INTERFACE.md` |
| Brain → Twin | actuator command | `brain/INTERFACE.md` |
| Guardian → Twin | containment action | `guardian/INTERFACE.md` |

## 4. One scenario end to end

_Trace one scenario across the layers, with timestamps and the exact messages exchanged: reading, Guardian verdict, Brain decision, actuator action._

## 5. Failure behaviour

_What each layer does when a partner is down or sends invalid input._
