# CIVIS operational reasoning

CIVIS builds an incident assessment and a provisional response plan from the simulated city's current observations. The plan shows what the Brain inferred, which observations it used, where reports disagree, and why a response was deferred. The Incident Desk at `/phase2` and the MCP `explain_decision` tool display that same decision record.

## Workflow

1. **Read and verify.** Verify the original Twin reading signature, timestamp and per-sensor sequence. Keep report identity through the cursor. A new signed simulation run clears the active plan state. Guardian trust and command approval remain separate requirements.
2. **Assess the situation.** Group reports by signed run and incident. Use same-zone, relevant observations and keep conflicting evidence visible. Multiple calls by one witness count as one witness for corroboration. A camera collision supports collision response but does not distinguish a pedestrian hit from a car crash or establish injury severity.
3. **Draft and rank responses.** LangGraph routes the assessment through the relevant objectives and evaluates the combined portfolio. A resource can appear in only one matched option across active incidents. The simulator policy prioritizes reported casualties and rescue, followed by fire and collision control. A sole witness report receives a lower queue priority. Ties go to the older incident first, then the stable decision ID. Stations in the incident zone rank first, followed by directly adjacent zones. These are ordering rules for the simulated city.
4. **Validate against current Twin state.** Check the capabilities and parameter schema. Read current `/units` and `/responses` for the active simulation run. Unknown availability, an assigned unit, an already closed incident and a missing action each give a specific reason. Previously observed deployment progress suppresses another option for the same unit type. Valve, grid and signal actions from Triplet 04 do not appear as Triplet B options.
5. **Explain and log.** Store per-response evidence IDs, accepted and excluded observations, competing decision IDs, and requirements for reconsidering the result. Compare the same snapshot with selected evidence removed to see how the responses or resource allocation change. Archive recent assessments in memory and record significant changes in JSONL. The running policy keeps execution blocked until the partners agree and validate the approval path.

This design uses [LangGraph workflow patterns](https://docs.langchain.com/oss/python/langgraph/workflows-agents) for explicit routing and evaluation, [NIST's four principles of explainable AI](https://doi.org/10.6028/NIST.IR.8312) for explanations tied to actual rules and evidence, and [FEMA's incident action planning material](https://emilms.fema.gov/is_822/groups/310.html) for the separation of incident objectives and resource assignments.

```mermaid
flowchart LR
    A[Verify signed Twin readings] --> B[Assess incident evidence]
    B --> C[Draft scenario responses]
    C --> D[Check the Twin catalog and allocate available units]
    D --> E[Record evidence, options and reasons]
    E --> F[Incident Desk and MCP explanation]
    E --> G[Optional LangChain briefing]
    E --> H[Compare with selected readings removed]
```

## Operational cases

| Situation | Evidence and response behavior |
| --- | --- |
| Calm or changing traffic | A measured congestion trend stays an area observation. A stopped vehicle condition creates an assessment without a dispatch option. |
| Reported casualty | Medical testimony supports an ambulance option. Same-zone collision camera evidence can corroborate the location. An exact injury type stays unknown. |
| Collision affecting a road | A same-zone camera collision can support police response and a barrier option tied to the incident. A witness-only crash does not support closure. Signal control is outside the Twin's current action catalog. |
| Building fire or smoke | A signed building sensor supports a fire-unit option. Recent PM2.5 changes stay in area trends and can be read alongside the fire assessment. Conflicting physical reports are flagged for corroboration. |
| Flood with reported rescue need | Fire and police are evaluated separately. CIVIS compares reported coordinates with the Twin's drainage bounds, then requires one matching idle pump with signed rising water or positive road depth. Rain context is a separate observation. A broad street zone alone cannot choose among drains. |
| Concurrent fire and flood | Both assessments stay open and compete for assignments under one resource snapshot. Removing evidence in a comparison may free a provisional assignment for the other incident. |
| Repeated, conflicting or stale evidence | Repeated sequences are ignored. Reports from one caller cannot create corroboration. Conflicting zones use a unique matching physical observation when available. An expired observation cannot support a new response. |
| Unit already en route, on scene or returning | Signed progress remains visible after the incident's initial reports expire. Existing response evidence suppresses duplicate dispatch options. |

## Interfaces and verification

- `GET /phase2` opens the Incident Desk. Enter a CIVIS caller key and refresh to inspect the current run.
- `GET /phase2/status` returns assessments and response options in JSON.
- `POST /phase2/decisions/{decision_id}/compare` accepts `{"without_reading_ids":["<reading_id>"]}` with a Brain Bearer key. It returns the baseline, comparison and any changed options for other incidents. The comparison does not write to the live run.
- `POST /phase2/decisions/{decision_id}/briefing` accepts a scenario Bearer key. Default output is a deterministic briefing. Setting `CIVIS_GEMINI_BRIEFING=1` and a local `GEMINI_API_KEY` enables up to three Gemini requests per run. LangChain sends fixed rule descriptions and opaque point IDs. Gemini may order those points. The response schema and local checks reject invented points, and the fallback returns the original rule briefing. Guardian requirements remain visible in either mode.
- Run `python -m pytest tests/integration/test_phase2.py -q` from `brain` for signed reading tests, planning and resource conflicts, explanation differences and briefing fallback.
- On a dedicated test stack, set `TWIN_OPERATOR_KEY` and `BRAIN_SCENARIO_KEY`, then run `python scripts/observe_operations.py --twin http://127.0.0.1:8001 --brain http://127.0.0.1:8002` from `brain`. This resets the test simulation for each native case and verifies the resulting CIVIS plans. Add `--compound-building bld-01-03` to start a building fire after the Twin's native flood reports arrive. This verifies Brain planning and resource allocation. Joint acceptance separately requires the Guardian verdict, command approval and Twin receipt.

## Live observations on 10 December

| Native simulation | Actual CIVIS observation |
| --- | --- |
| Pedestrian hit | Same-run casualty and collision objectives. The ambulance resolved from the hospital station. Police and a barrier were separate options. |
| Car crash | A police-unit option and an incident-linked barrier option. |
| Building fire | A smoke-supported fire-unit option with the reported building's zone. |
| Flood | Fire and police options, with the roads and water reports supporting `pump-2-3` through the published drain geometry. |
| Flood plus building fire | Both incidents appeared in the same Twin run. The smoke-supported fire received the sole provisional `fire1` assignment and the single-witness flood truck option was deferred. The flood police and pump options remained visible. |

The live traces are under `brain/.artifacts/operations-final/`. The runs used the real Twin and CIVIS with the Gemini briefing disabled. Execution stayed blocked throughout. The full CIVIS suite passed 609 tests and Ruff passed.
