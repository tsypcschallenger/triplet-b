"""Structured NDJSON log, one event per line, the same shape as the Twin's: {ts, layer, kind, message, data},
appended to ${LOG_DIR}/guardian.ndjson. A ring buffer keeps the latest events for GET /events and the audit API.
Never given secrets: callers pass ids and reasons, not keys.
"""
from __future__ import annotations

import json
import logging
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("guardian.log")


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class EventLog:
    def __init__(self, log_dir: str, clock: Callable[[], float], maxlen: int = 5000) -> None:
        self.clock = clock
        self._events: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self._audit: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self._file: Path | None = None
        self._failed = False
        if log_dir:
            try:
                Path(log_dir).mkdir(parents=True, exist_ok=True)
                self._file = Path(log_dir) / "guardian.ndjson"
            except OSError as exc:
                log.error("cannot create %s: %s (events stay in memory)", log_dir, exc)

    def emit(self, kind: str, message: str, audit: bool = False, **data: Any) -> dict[str, Any]:
        event = {"ts": iso(self.clock()), "layer": "guardian", "kind": kind, "message": message, "data": data}
        self._events.append(event)
        if audit:
            self._audit.append(event)
        if self._file is not None:
            try:
                with self._file.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
                self._failed = False
            except OSError as exc:
                if not self._failed:
                    log.error("cannot write %s: %s", self._file, exc)
                self._failed = True
        return event

    def recent(self, limit: int = 200) -> list[dict[str, Any]]:
        return list(self._events)[-max(0, limit):]

    def audit_trail(self, limit: int = 200) -> list[dict[str, Any]]:
        return list(self._audit)[-max(0, limit):][::-1]
