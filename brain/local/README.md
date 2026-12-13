# Triplet B on Docker Desktop

From the Triplet B repository root in PowerShell, start the real CIVIS, Onymous Twin and NexaGuard services, plus the Twin viewer and Guardian's local MQTT broker.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\brain\local\start.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\brain\local\start.ps1 -CopyCallerKey
```

Open the [CIVIS Incident Desk](http://127.0.0.1:8002/phase2), paste the copied key, and click **Refresh**. Trigger a simulation in the [Twin viewer](http://127.0.0.1:8080) and refresh the Desk once readings arrive. CIVIS serves the page and its status API on the same port. The key is generated in the Git-ignored `brain/.env.civis-local` file.

Viewer, Twin and Brain bind to loopback. Guardian and MQTT are accessible within this Compose project. This profile uses plain HTTP and local MQTT with no client certificates. Its native Guardian RPC still requires tool-scoped JWT authentication. The profile enables the Twin's existing extended sensor options so its cursor feed includes camera anomalies, fire reports and unit feedback. This does not extend Guardian's registry.

## Verify local operation

The native scenario checks reset the running local simulation. They use the assembled Docker services and verify proposed actions from real Twin readings. Guardian exact-action approval and Twin actuation are required separately for joint acceptance.

```powershell
$envFile = '.\brain\.env.civis-local'
$keys = ConvertFrom-StringData -StringData (Get-Content -Raw $envFile)
$env:TWIN_OPERATOR_KEY = $keys.TWIN_OPERATOR_KEY
$env:BRAIN_SCENARIO_KEY = $keys.BRAIN_SCENARIO_KEY
.\brain\.venv\Scripts\python.exe .\brain\scripts\observe_operations.py --twin http://127.0.0.1:8001 --brain http://127.0.0.1:8002 --case ped-hit --case car-crash --case building-fire --case flood --compound-building bld-01-03
Remove-Item Env:TWIN_OPERATOR_KEY, Env:BRAIN_SCENARIO_KEY
```

The optional MQTT diagnostic verifies the original signature on a recent Twin water sample, converts that one sample to Guardian's documented native format, and verifies the Guardian-signed verdict for the same reading ID. It uses a local test credential and sends no commands to the Twin.

```powershell
Get-Content -Raw .\brain\local\probe_guardian.py | docker compose --env-file .\brain\.env.civis-local -f .\brain\local\compose.yml exec -T guardian python -
```

Direct delivery still returns `404` because the Twin posts to `/v1/readings` and NexaGuard reads native MQTT. The signed verdict obtained by the diagnostic is about one reading. It does not authorize a dispatch, barrier or pump. CIVIS keeps execution disabled until the partners validate an approval bound to the exact action. Local Brain and Twin logs are under `brain/.artifacts/docker-phase2/`.

To stop this stack, run `docker compose --env-file .\brain\.env.civis-local -f .\brain\local\compose.yml down`.
