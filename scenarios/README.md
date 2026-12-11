# scenarios/

One trigger script per Test Book scenario, named `<id>-<name>.sh`.
Start from `_template.sh`.
The Twin's own triggers are in `twin/scenarios/` (see `twin/README.md`).

## Guardian scenarios (G1-G7)

`g1-fake-flood.sh` ... `g7-abusive-brain-action.sh` call `guardian/tools/run_scenario.py`, which needs Python 3.12 with
`websockets` (`cd guardian && uv sync`, then `uv run python tools/run_scenario.py g1` works too) and the triplet running.
Each run writes `logs/g<N>-<UTC time>.log` ending with `# result: PASS` or `# result: FAIL`. See `guardian/docs/TESTBOOK-guardian.md`.
