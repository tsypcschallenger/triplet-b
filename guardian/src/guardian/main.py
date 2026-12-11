"""The Guardian service (FastAPI, port 8003): app wiring only. Run: uvicorn guardian.main:create_app --factory --port 8003.

Doors: POST /v1/readings (Twin), POST /v1/verdicts/request + GET /v1/verdicts/{id} (Brain), POST /v1/actuator-calls
(Brain, audited, forwarded to the Twin), WS /v1/ws/timeline (Twin timeline), /api/* (operator), / (console).
Background: topology load with backoff, containment delivery, reconcile with GET /quarantine, liveness, state save,
optional push to the Brain's timeline.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.responses import FileResponse

from guardian.api import actuator_calls, health, operator, readings, verdicts, ws
from guardian.config import Settings
from guardian.service import Guardian

CONSOLE = Path(__file__).parent / "console" / "index.html"


log = logging.getLogger("guardian.main")


def _report_crash(task: asyncio.Task) -> None:
    """A background loop must never die silently."""
    if not task.cancelled() and task.exception() is not None:
        log.error("background task %s crashed: %r", task.get_coro(), task.exception())


def create_app(settings: Settings | None = None, guardian: Guardian | None = None, **kw: Any) -> FastAPI:
    settings = settings or Settings.from_env()
    g = guardian or Guardian(settings, **kw)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks: list[asyncio.Task] = []
        tasks.append(asyncio.create_task(g.containment.run()))
        if settings.background:
            tasks += [asyncio.create_task(c) for c in (g.topology_loop(), g.reconcile_loop(), g.liveness_loop(), g.state_loop())]
            if settings.brain_events_url:
                tasks.append(asyncio.create_task(g.push_loop()))
        for t in tasks:
            t.add_done_callback(_report_crash)
        g.log.emit("guardian_started", f"Guardian up: twin {settings.twin_url}, contract {g.registry.contract_version}",
                   twin_url=settings.twin_url, log_dir=settings.log_dir, state_dir=settings.state_dir)
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            g.save_state()
            await g.twin.close()

    app = FastAPI(title="Guardian (NexaGuard)", version="1.0", lifespan=lifespan)
    app.state.guardian = g
    for module in (readings, verdicts, actuator_calls, operator, ws, health):
        app.include_router(module.router(g))

    @app.get("/", include_in_schema=False)
    def console():
        return FileResponse(CONSOLE, media_type="text/html")

    return app
