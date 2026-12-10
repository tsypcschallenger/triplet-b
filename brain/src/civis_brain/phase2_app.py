"""CIVIS service for Triplet B's current, read-only partner integration."""

import asyncio
import hmac
import os
import ssl
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel

from civis_brain.integration.journal import Journal
from civis_brain.phase2 import CONTRACT, Phase2State, identifier


class Phase2Capabilities(BaseModel):
    layer: str = "city_brain"
    profile: str = "triplet-b"
    ready: bool = False
    actuation_enabled: bool = False
    protocol_version: str
    implemented_tools: list[str]
    authenticated_as: str | None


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


async def poll_twin(state, client, twin_url):
    """Use the documented HTTP equivalent of Twin's MCP cursor and discovery tools."""
    discovered = False
    while True:
        try:
            if not discovered:
                topology, actions = await asyncio.gather(
                    get_json(client, f"{twin_url}/topology"), get_json(client, f"{twin_url}/capabilities"),
                )
                validate_discovery(topology, actions)
                state.topology, state.actions = topology, actions
                discovered = True
            page = await get_json(client, f"{twin_url}/readings", params={"cursor": state.cursor, "limit": 200})
            accepted = state.accept_page(page)
            if not accepted:
                discovered = False
                state.topology, state.actions = {}, {}
            if state.twin_status != "reachable":
                state.record("twin_connected", "CIVIS connected to Twin's cursor feed.")
            state.twin_status = "reachable"
            await asyncio.sleep(0 if not accepted or len(page["readings"]) == 200 else 0.5)
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            if state.twin_status != "unavailable":
                state.record("twin_unavailable", "Twin data is unavailable. Active candidates were cleared.")
            state.twin_status = "unavailable"
            state.candidates.clear()
            state.telemetry.clear()
            state.topology, state.actions = {}, {}
            discovered = False
            await asyncio.sleep(1)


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
    journal = Journal(run_log_dir=Path(os.getenv("CIVIS_LOG_DIR", "logs")), secrets=configured)
    state = Phase2State(key, journal)
    mcp = MCPServer("civis_brain_phase2")
    tool_names = ["get_capabilities", "get_active_incidents", "explain_decision"]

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
        return Phase2Capabilities(protocol_version=ctx.request_context.protocol_version,
                                  implemented_tools=tool_names, authenticated_as=mcp_identity(ctx))

    @mcp.tool()
    def get_active_incidents(ctx: Context, run_id: str) -> dict:
        if mcp_identity(ctx) is None:
            raise ToolError("UNAUTHENTICATED")
        # These are observations awaiting verifiable Guardian evidence.
        return {"run_id": run_id, "incidents": [],
                "candidates": state.report()["incidents"] if run_id == state.run_id else []}

    @mcp.tool()
    def explain_decision(ctx: Context, decision_id: str) -> dict:
        if mcp_identity(ctx) is None:
            raise ToolError("UNAUTHENTICATED")
        for candidate in state.report()["incidents"]:
            if candidate["decision_id"] == decision_id:
                return {"found": True, "decision": candidate}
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
            tasks = [asyncio.create_task(poll_twin(state, twin, twin_url))]
            if guardian_url:
                tasks.append(asyncio.create_task(poll_guardian(state, guardian, guardian_url)))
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
        return state.report()

    app.state.phase2 = state
    app.mount("/", mcp_app)
    return app
