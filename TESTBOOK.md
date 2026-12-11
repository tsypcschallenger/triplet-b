# Test Book

Each scenario starts with one trigger and leaves one log in `logs/`.
Together the scenarios test all three layers and every interaction: Twin to Brain, Brain to Guardian, Twin to Guardian, and all three at once.

The Twin's scenarios, with what the Twin does in each, are in [`twin/docs/TESTBOOK-twin.md`](twin/docs/TESTBOOK-twin.md).
The Guardian's scenarios G1-G7 are in [`guardian/docs/TESTBOOK-guardian.md`](guardian/docs/TESTBOOK-guardian.md) (triggers `scenarios/g*.sh`). The City Brain's expectations are completed when it lands.

## Coverage

| Interaction | Covered by |
|---|---|
| Twin to Brain | _to be filled_ |
| Twin to Guardian | G1, G2, G3, G4, G6 (`guardian/docs/TESTBOOK-guardian.md`); T1-T4 give 0 untrusted |
| Brain to Guardian | G7, plus the denied actions in G1, G5, G6 |
| All three at once | G1 (fake flood: reading, containment on the Twin, Brain action denied), G5 (call flood) |

## Scenario template

| Field | Content |
|---|---|
| ID | |
| Name | |
| Layers involved | |
| Description | |
| Trigger | |
| Expected: Twin | |
| Expected: Guardian | |
| Expected: Brain | |
| How to verify | |
