"""CIVIS service for Triplet B's current, read-only partner integration."""

import asyncio
import hmac
import os
import ssl
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, ConfigDict, Field

from civis_brain.guardian_dispatch import GuardianDispatcher
from civis_brain.integration.journal import Journal
from civis_brain.operations_brief import build_briefing, gemini_selector
from civis_brain.phase2 import CONTRACT, Phase2State, identifier, utc_now


class Phase2Capabilities(BaseModel):
    layer: str = "city_brain"
    profile: str = "triplet-b"
    ready: bool = False
    actuation_enabled: bool = False
    protocol_version: str
    implemented_tools: list[str]
    authenticated_as: str | None


class EvidenceComparison(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    without_reading_ids: list[str] = Field(min_length=1, max_length=8)


def validate_discovery(topology, actions):
    if (not isinstance(topology, dict) or topology.get("contract_version") != CONTRACT
            or not isinstance(actions, dict) or not actions
            or not all(identifier(name) and isinstance(desc, str) for name, desc in actions.items())):
        raise ValueError("Malformed Twin discovery")
    for name in ("zones", "facilities", "sensors"):
        rows = topology.get(name)
        if not isinstance(rows, list) or not all(isinstance(row, dict) and identifier(row.get("id")) for row in rows):
            raise ValueError(f"Malformed Twin topology {name}")


async def get_json(client, url, **kwargs):
    response = await client.get(url, **kwargs)
    response.raise_for_status()
    return response.json()


DISCOVERY_REFRESH_S = 15.0


async def poll_twin(state, client, twin_url, discovery_refresh_s=DISCOVERY_REFRESH_S):
    """Use the documented HTTP equivalent of Twin's MCP cursor and discovery tools.

    Discovery is read again every `discovery_refresh_s`: the Twin can load another city without changing its stream,
    and stations, zones and sensors change with it."""
    discovered, discovered_at = False, 0.0
    while True:
        try:
            if discovered and time.monotonic() - discovered_at >= discovery_refresh_s:
                discovered = False
            if not discovered:
                topology, actions = await asyncio.gather(
                    get_json(client, f"{twin_url}/topology"), get_json(client, f"{twin_url}/capabilities"),
                )
                validate_discovery(topology, actions)
                state.topology, state.actions = topology, actions
                discovered, discovered_at = True, time.monotonic()
            page = await get_json(client, f"{twin_url}/readings", params={"cursor": state.cursor, "limit": 200})
            accepted = state.accept_page(page)
            if not accepted:
                discovered = False
                state.topology, state.actions = {}, {}
            if state.twin_status != "reachable":
                state.record("twin_connected", "CIVIS connected to Twin's cursor feed.")
            state.twin_status = "reachable"
            if accepted and page["readings"]:
                state.report(utc_now(), journal=True)
            await asyncio.sleep(0 if not accepted or len(page["readings"]) == 200 else 0.5)
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            if state.twin_status != "unavailable":
                state.record("twin_unavailable", "Twin data is unavailable. Active candidates were cleared.")
            state.twin_status = "unavailable"
            state.candidates.clear()
            state.invalidate_situation()
            state.topology, state.actions = {}, {}
            discovered = False
            await asyncio.sleep(1)


async def poll_city_state(state, client, twin_url):
    while True:
        try:
            catalog, units, responses = await asyncio.gather(*(
                get_json(client, f"{twin_url}/{path}") for path in ("actuators", "units", "responses")
            ))
            if any(not isinstance(obj, dict) or obj.get("contract_version") != CONTRACT
                   for obj in (catalog, units, responses)):
                raise ValueError("Unexpected Twin resource contract")
            state.action_schemas = validated_rows(catalog, "actuators", "action", "params_schema", dict)
            current = validated_rows(units, "units", "unit_id", "status", str)
            feedback = validated_rows(responses, "responses", "incident_id", "phase", str)
            matching = (state.twin_status == "reachable" and type(responses.get("run_id")) is int
                        and responses["run_id"] == state.twin_run)
            state.snapshot_time = utc_now() if matching else None
            state.units, state.feedback = (list(current.values()), feedback) if matching else (None, {})
            state.report(utc_now(), journal=True)
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            state.snapshot_time = None
            state.action_schemas = {}
        await asyncio.sleep(2)


def validated_rows(payload, collection, identity_key, field, field_type):
    rows = payload.get(collection)
    if not isinstance(rows, list) or len(rows) > 2_000:
        raise ValueError("Malformed Twin resource collection")
    selected = {}
    for row in rows:
        if (not isinstance(row, dict) or not identifier(row.get(identity_key))
                or row[identity_key] in selected or not isinstance(row.get(field), field_type)):
            raise ValueError("Malformed Twin resource row")
        selected[row[identity_key]] = row[field] if field == "params_schema" else row
    return selected


def guardian_tls():
    context = ssl.create_default_context(cafile=os.getenv("CIVIS_GUARDIAN_CA_FILE") or None)
    cert, key = os.getenv("CIVIS_GUARDIAN_CERT_FILE"), os.getenv("CIVIS_GUARDIAN_CERT_KEY_FILE")
    if bool(cert) != bool(key):
        raise ValueError("Configure both Guardian client TLS files")
    if cert:
        context.load_cert_chain(cert, key)
    return context


async def poll_guardian(state, client, guardian_url):
    while True:
        try:
            body = await get_json(client, f"{guardian_url}/healthz")
            status = "reachable" if isinstance(body, dict) and body.get("status") == "ok" else "unavailable"
        except (httpx.HTTPError, ValueError):
            status = "unavailable"
        if state.guardian_status != status:
            state.guardian_status = status
            state.record(f"guardian_{status}", f"Guardian health endpoint is {status}.")
        await asyncio.sleep(3)


async def dispatch_loop(state, dispatcher):
    """Sends the responses CIVIS chose through the Guardian, as they appear."""
    while True:
        try:
            await dispatcher.run_once(state.report(utc_now())["incidents"])
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            pass   # the next pass tries again; nothing was assumed to have been sent
        await asyncio.sleep(1)


def create_app() -> FastAPI:
    twin_url = os.environ["TWIN_URL"].rstrip("/")
    guardian_url = os.getenv("CIVIS_GUARDIAN_HEALTH_URL", "").rstrip("/")
    key = os.getenv("TWIN_HMAC_SECRET", "")
    read_keys = {name: os.getenv(var, "") for name, var in {
        "twin": "BRAIN_TWIN_CALLER_KEY", "guardian": "BRAIN_GUARDIAN_CALLER_KEY",
        "scenario": "BRAIN_SCENARIO_KEY",
    }.items()}
    configured = [value for value in read_keys.values() if value]
    if len(configured) != len(set(configured)) or any(not value.isascii() for value in configured):
        raise ValueError("Use distinct ASCII keys for Phase 2 callers")
    # Sending chosen responses through the Guardian is off unless asked for and fully configured.
    execute_url, execute_key = os.getenv("CIVIS_GUARDIAN_URL", "").rstrip("/"), os.getenv("CIVIS_GUARDIAN_API_KEY", "")
    dispatching = os.getenv("CIVIS_PHASE2_EXECUTE") == "1" and bool(execute_url and execute_key)
    journal = Journal(run_log_dir=Path(os.getenv("CIVIS_LOG_DIR", "logs")), secrets=[*configured, *filter(None, [execute_key])])
    state = Phase2State(key, journal)
    state.actuation_enabled = dispatching
    mcp = MCPServer("civis_brain_phase2")
    tool_names = ["get_capabilities", "get_active_incidents", "explain_decision"]
    briefing_budget = 3
    briefing_calls = 0
    briefing_run = None
    briefing_key = os.getenv("GEMINI_API_KEY", "")
    selector = (gemini_selector(briefing_key, os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
                if briefing_key and os.getenv("CIVIS_GEMINI_BRIEFING") == "1" else None)

    def identity(authorization):
        if not authorization.startswith("Bearer ") or not authorization.isascii():
            return None
        token = authorization[7:]
        return next((name for name, value in read_keys.items() if value and hmac.compare_digest(token, value)), None)

    def mcp_identity(ctx):
        req = ctx.request_context.request
        return identity(req.headers.get("authorization", "")) if req else None

    @mcp.tool()
    def get_capabilities(ctx: Context) -> Phase2Capabilities:
        return Phase2Capabilities(protocol_version=ctx.request_context.protocol_version, actuation_enabled=state.actuation_enabled,
                                  implemented_tools=tool_names, authenticated_as=mcp_identity(ctx))

    @mcp.tool()
    def get_active_incidents(ctx: Context, run_id: str) -> dict:
        if mcp_identity(ctx) is None:
            raise ToolError("UNAUTHENTICATED")
        # These are observations awaiting verifiable Guardian evidence.
        return {"run_id": run_id, "incidents": [],
                "candidates": state.report(utc_now())["incidents"] if run_id == state.run_id else []}

    @mcp.tool()
    def explain_decision(ctx: Context, decision_id: str) -> dict:
        if mcp_identity(ctx) is None:
            raise ToolError("UNAUTHENTICATED")
        for candidate in state.report(utc_now())["incidents"]:
            if candidate["decision_id"] == decision_id:
                return {"found": True, "decision": candidate}
        if decision_id in state.decision_history:
            return {"found": True, "archived": True, "decision": state.decision_history[decision_id]}
        return {"found": False, "decision_id": decision_id}

    hosts = os.getenv("CIVIS_MCP_ALLOWED_HOSTS", "localhost:*,127.0.0.1:*,brain:*").split(",")
    mcp_app = mcp.streamable_http_app(transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=hosts,
        allowed_origins=[f"http://{host}" for host in hosts],
    ))

    @asynccontextmanager
    async def lifespan(_app):
        async with (mcp.session_manager.run(), httpx.AsyncClient(timeout=3, trust_env=False) as twin,
                    httpx.AsyncClient(timeout=3, trust_env=False, verify=guardian_tls()) as guardian):
            tasks = [asyncio.create_task(poll_twin(state, twin, twin_url)),
                     asyncio.create_task(poll_city_state(state, twin, twin_url))]
            if guardian_url:
                tasks.append(asyncio.create_task(poll_guardian(state, guardian, guardian_url)))
            if dispatching:
                dispatcher = GuardianDispatcher(httpx.AsyncClient(base_url=execute_url, timeout=3, trust_env=False, verify=guardian_tls()),
                                                execute_key, state.record)
                state.executions = dispatcher.results
                tasks.append(asyncio.create_task(dispatch_loop(state, dispatcher)))
            try:
                yield
            finally:
                for task in tasks:
                    task.cancel()
                for task in tasks:
                    with suppress(asyncio.CancelledError):
                        await task

    app = FastAPI(title="CIVIS Brain / Triplet B", lifespan=lifespan)

    @app.get("/health")
    def health():
        return {"layer": "city_brain", "ready": False, "twin": state.twin_status,
                "guardian": state.guardian_status, "event_log": journal.logging_status}

    @app.get("/events")
    async def events(limit: int = Query(200, ge=1, le=1000)):
        return {"events": list(state.events)[-limit:]}

    @app.get("/phase2/status")
    async def status(request: Request):
        if identity(request.headers.get("authorization", "")) is None:
            raise HTTPException(status_code=401, detail="UNAUTHENTICATED")
        return state.report(utc_now())

    @app.get("/phase2", include_in_schema=False)
    def incident_desk():
        return FileResponse(Path(__file__).with_name("operations.html"), media_type="text/html")

    def current_decision(decision_id, now, without=None):
        return next((row for row in state.report(now, without=without)["incidents"]
                     if row["decision_id"] == decision_id), None)

    @app.post("/phase2/decisions/{decision_id}/compare")
    async def compare(decision_id: str, comparison: EvidenceComparison, request: Request):
        if identity(request.headers.get("authorization", "")) is None:
            raise HTTPException(status_code=401, detail="UNAUTHENTICATED")
        now = utc_now()
        before = {row["decision_id"]: row for row in state.report(now)["incidents"]}
        baseline = before.get(decision_id)
        if baseline is None:
            raise HTTPException(status_code=404, detail="DECISION_NOT_FOUND")
        without = set(comparison.without_reading_ids)
        known = {row["reading_id"] for row in baseline["reports"]}
        if not without or len(without) > 8 or not without <= known:
            raise HTTPException(status_code=422, detail="USE_ONE_TO_EIGHT_INCIDENT_READING_IDS")
        after = {row["decision_id"]: row for row in state.report(now, without=without)["incidents"]}
        changed = [{"decision_id": key, "incident_id": before[key]["incident_id"],
                    "before": before[key]["responses"], "after": after[key]["responses"]}
                   for key in before.keys() & after.keys() if key != decision_id
                   and before[key]["responses"] != after[key]["responses"]]
        return {"decision_id": decision_id, "removed_reading_ids": sorted(without),
                "original": baseline, "comparison": after.get(decision_id),
                "other_incidents_changed": sorted(changed, key=lambda row: row["decision_id"]), "simulated": True}

    @app.post("/phase2/decisions/{decision_id}/briefing")
    async def briefing(decision_id: str, request: Request):
        nonlocal briefing_calls, briefing_run
        if identity(request.headers.get("authorization", "")) != "scenario":
            raise HTTPException(status_code=403, detail="SCENARIO_CALLER_REQUIRED")
        decision = current_decision(decision_id, utc_now())
        if decision is None:
            raise HTTPException(status_code=404, detail="DECISION_NOT_FOUND")
        if briefing_run != state.run_id:
            briefing_run, briefing_calls = state.run_id, 0
        use_model = selector is not None and briefing_calls < briefing_budget
        if use_model:
            briefing_calls += 1
        report = await build_briefing(decision, selector if use_model else None)
        if current_decision(decision_id, utc_now()) != decision:
            raise HTTPException(status_code=409, detail="DECISION_CHANGED")
        return report

    app.state.phase2 = state
    app.mount("/", mcp_app)
    return app
