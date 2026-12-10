"""City builds as background jobs: one at a time, so the open data services (Nominatim, Overpass, Overture)
are asked one request after another, as their usage policies ask.

A job is queued, then running (with its step and how far it is), then done (with the package's slug) or
failed (with the step and the error). The same request asked again while it is queued or running gets the
same job. The last MAX_JOBS jobs are kept.
"""
from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any, Callable

from twin.citygen.builder import BuildError, Request

MAX_JOBS = 50

BuildFn = Callable[[Request, Callable[[str, float], None]], str]   # (request, progress) -> slug


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class CityBuilds:
    def __init__(self, build: BuildFn) -> None:
        self._build = build
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="city-build")
        self._jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def submit(self, request: Request) -> dict[str, Any]:
        with self._lock:
            for job in self._jobs.values():
                if job["request"] == request and job["status"] in ("queued", "running"):
                    return self._public(job)
            job = {"id": uuid.uuid4().hex[:12], "request": request, "status": "queued", "step": None, "progress": 0.0,
                   "slug": None, "error": None, "failed_step": None, "created_at": _now(), "finished_at": None}
            self._jobs[job["id"]] = job
            self._trim()
        self._pool.submit(self._run, job["id"])
        return self._public(job)

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return None if job is None else self._public(job)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._public(j) for j in reversed(self._jobs.values())]

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)

    # ---- the worker ---------------------------------------------------------------------------

    def _run(self, job_id: str) -> None:
        self._update(job_id, status="running")

        def progress(step: str, done: float) -> None:
            self._update(job_id, step=step, progress=round(done, 3))

        try:
            slug = self._build(self._jobs[job_id]["request"], progress)
        except BuildError as err:
            self._update(job_id, status="failed", error=str(err), failed_step=err.step, finished_at=_now())
        except Exception as err:  # noqa: BLE001  the worker must outlive any build
            self._update(job_id, status="failed", error=f"{type(err).__name__}: {err}", finished_at=_now())
        else:
            self._update(job_id, status="done", slug=slug, progress=1.0, step="done", finished_at=_now())

    def _update(self, job_id: str, **changes: Any) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(changes)

    def _trim(self) -> None:
        finished = [k for k, j in self._jobs.items() if j["status"] in ("done", "failed")]
        while len(self._jobs) > MAX_JOBS and finished:
            del self._jobs[finished.pop(0)]

    @staticmethod
    def _public(job: dict[str, Any]) -> dict[str, Any]:
        r: Request = job["request"]
        return {**{k: v for k, v in job.items() if k != "request"},
                "request": {"query": r.query, "centre": r.centre, "window_km2": r.window_km2, "border": r.border,
                            "box": r.box}}
