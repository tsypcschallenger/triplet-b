# Triplet B CIVIS interface and acceptance

The [Operations guide](OPERATIONS.md) describes the current reasoning workflow, Incident Desk, evidence comparisons and optional Gemini briefing. The dated joint results below describe the previous acceptance run and its partner blockers.

The Phase 2 profile runs on port 8002. The imported Phase 1 tooling remains available through the original entrypoint. Onymous observations use a separate adapter because this Twin uses structured sensor reports, wall timestamps and a cursor. Its reading schema is incompatible with the Phase 1 per-tick readings and simulated token clock.

| Link | Current CIVIS behavior |
| --- | --- |
| Twin discovery | Reads `GET /topology` and `GET /capabilities`. Resolves station IDs for advertised dispatch actions. |
| Twin readings | Reads `GET /readings?cursor=&limit=`. Verifies HMAC over the original fields before normalizing. Uses the process `stream_id`, sensor ID and sequence for identity. Signed incident `value.run_id` separates simulation runs. Clears candidates on a restart, lost cursor history or feed failure. |
| Guardian | Checks `GET /healthz`, with optional client TLS certificate and CA. Success confirms reachability. Each observed reading still requires an independently verifiable verdict before it can supply action evidence. |
| Brain events | `GET /events?limit=200` returns `{"events":[{"ts","kind","message","data"}]}`. Candidate events use `incident_candidate`, with original sensor and sequence references. Each run also has an ignored JSONL file under `brain/logs/`. |
| Brain MCP | `get_capabilities({})`, `get_active_incidents({run_id})`, `explain_decision({decision_id})`. Reads other than discovery use configured per-role Bearer keys. Unapproved candidates are returned separately from active incidents. |
| Brain status | `GET /phase2/status`, with a Brain Bearer key, shows read-only candidates and telemetry in Twin units. |

## Scenario coverage

| Twin case | CIVIS evaluates | Required before execution |
| --- | --- | --- |
| T1 pedestrian hit | Medical witnesses and collision camera reports can group under the same signed run and incident. Ambulance candidate resolves through the station catalog. | Exact approved dispatch, one Twin receipt and casualty delivery. |
| T2 car crash | Police and medical reports can coexist when corroborated by a collision camera. Police dispatch and barrier closure remain separate response candidates. | Confirm the incident's road and the exact approvals for the selected commands. |
| T3 building fire | Fire calls and smoke reports can group under one incident. Fire-unit response uses the advertised station. | Verified native fire evidence and approved dispatch. |
| T4 street flood | Flood calls are incident evidence. Rainfall, water level and flow are preserved as separate telemetry. Rescue, police and pump are separate response candidates. | Confirm the affected street/pump and each command approval. |

The Twin feed also carries traffic and air-quality measurements. The Phase 1 congestion signal action, water valve action, Power response and traffic GNN remain available to Phase 1 tests. Onymous does not advertise the old signal or valve actions, and the old forecasting weights were trained on a different topology. A threshold or old actuator name cannot be reused as a Triplet B policy without validation.

## What blocks joint acceptance

1. **Twin and Guardian ingestion.** Current Twin sends `POST /v1/readings`; current Guardian returns 404 and subscribes to MQTT. Agree on an ingestion route and the signature, sensor registry and per-reading identity at that boundary. This is also required for extended camera, fire and unit-status readings. A response keyed by sensor alone is insufficient across samples and restarts.
2. **Guardian and Twin command binding.** Guardian's running `/rpc` exposes reading verdicts and device status. It needs an exact-intent approval method, or a forwarding route with equivalent enforcement. The current Twin requires a `trust_ref` string but needs to validate its binding to the exact run, action, actuator, parameters, evidence and expiry before CIVIS enables submission.
3. **Containment and shared evidence.** Agree on how Twin receives and acknowledges Guardian's device control and how Brain maps those notices and rollback IDs to its signed reading references. Twin and Guardian's checked-in timeline routes also differ. A successful joint trace must show the verdict, Brain decision, Twin receipt and outcome with matching references. Candidate logs alone do not meet that gate.

To reproduce the observation path, start all three services, trigger the Twin operator scenario with the scenario runner in `twin/scenarios/`, and read the authenticated CIVIS status plus the Twin result. An accepted trigger is not a passed scenario. `python -m pytest -q` from `brain/` exercises the standalone Brain tests and the Phase 2 signature, expiry, cursor, grouping and no-execution checks.

## 10 December results

The CIVIS source was imported from Triplet 04 `f2bf8b4`. Twin and Guardian ran from the unchanged Triplet B `5781116` checkout. The test used real services with a temporary loopback MQTT broker and local test credentials.

| Check | Observed result |
| --- | --- |
| CIVIS regression suite and Ruff | 597 tests passed. Eight targeted adapter tests also passed after the MCP response update. Ruff passed. |
| Twin discovery and signed readings | CIVIS consumed the cursor feed and recorded incident candidates. T1 included conflicting witness categories and a collision camera, which informed the mixed-report regression. |
| Brain MCP and timeline | The running server returned structured capabilities and exposed the candidate timeline. |
| Guardian native MQTT control | A separate diagnostic water reading received a trusted verdict. Its Ed25519 signature verified. This reading was supplied through Guardian's native interface. |
| Twin-to-Guardian handoff | The real Twin repeatedly received `404` on signed batch delivery to `/v1/readings`. |
| Twin test runner T1, T2, T3, T4 | `FAIL` at timeout in all four cases. All four saved Twin logs have zero unit dispatch events. |

The Twin logs and Brain JSONL for this run are local under `brain/.artifacts/phase2/`. For the next joint gate, first prove one native Twin reading reaches Guardian with its identity intact, then prove the corresponding verdict, exact approval and receipt on T1. Repeat for T2 to T4 and include a refusal that yields zero actuator effects.
