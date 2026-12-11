"""How the Twin's links to the other layers are doing, measured where the messages leave and arrive (GET /connection).

Per link, over a rolling window of WINDOW_S seconds:
  guardian        our pushes of readings (POST /v1/readings). The Guardian answers each batch with its verdicts,
                  so the round trip of a push is the send-to-verdict time.
  brain_timeline  our pushes of events to the City Brain's timeline (POST /api/events): its round trip.
  brain_pull      the City Brain pulling readings (GET /readings or the MCP list_readings): no round trip of
                  ours to time, so when it last pulled and how many readings per second it took.
And the readings per second the Twin produced. A link is reachable when its last attempt succeeded (a pull
link: when the City Brain pulled within PULL_SILENCE_S); None when nothing was tried yet.
"""
from __future__ import annotations

import time
from collections import deque
from typing import Any, Callable

from twin.contract import now_iso

WINDOW_S = 60.0
PULL_SILENCE_S = 30.0
MAX_SAMPLES = 5000   # per link: a bound on memory whatever the rate


class Link:
    def __init__(self, name: str, kind: str, clock: Callable[[], float]) -> None:
        self.name, self.kind, self._clock = name, kind, clock
        self._round_trips: deque[tuple[float, float]] = deque(maxlen=MAX_SAMPLES)   # (when, ms)
        self._counts: deque[tuple[float, int]] = deque(maxlen=MAX_SAMPLES)          # (when, messages)
        self.last_success: str | None = None
        self.last_error: dict[str, str] | None = None
        self._last_ok_at: float | None = None
        self._last_outcome: bool | None = None

    def succeeded(self, round_trip_ms: float | None = None, count: int = 1) -> None:
        now = self._clock()
        if round_trip_ms is not None:
            self._round_trips.append((now, round_trip_ms))
        self._counts.append((now, count))
        self.last_success, self._last_ok_at, self._last_outcome = now_iso(), now, True

    def failed(self, error: str, answered_in_ms: float | None = None) -> None:
        """`answered_in_ms`: the partner answered, but refused (HTTP 4xx): it is reachable, the message was not taken."""
        self.last_error = {"at": now_iso(), "error": error[:200]}
        if answered_in_ms is None:
            self._last_outcome = False
        else:
            self._round_trips.append((self._clock(), answered_in_ms))
            self._last_outcome = True

    def as_dict(self, window_s: float) -> dict[str, Any]:
        now = self._clock()
        since = now - window_s
        trips = sorted(ms for t, ms in self._round_trips if t >= since)
        sent = sum(n for t, n in self._counts if t >= since)
        if self.kind == "pull":
            reachable = None if self._last_ok_at is None else now - self._last_ok_at <= PULL_SILENCE_S
        else:
            reachable = self._last_outcome
        return {"kind": self.kind, "reachable": reachable, "last_success": self.last_success, "last_error": self.last_error,
                "round_trip_ms": _stats(trips) if self.kind == "push" else None,
                "messages_per_s": round(sent / window_s, 2)}


def _stats(ms: list[float]) -> dict[str, Any] | None:
    if not ms:
        return None
    pick = lambda q: round(ms[min(len(ms) - 1, int(q * len(ms)))], 1)   # noqa: E731
    return {"count": len(ms), "mean": round(sum(ms) / len(ms), 1), "p50": pick(0.5), "p95": pick(0.95), "max": round(ms[-1], 1)}


class ConnectionMetrics:
    def __init__(self, window_s: float = WINDOW_S, clock: Callable[[], float] = time.monotonic) -> None:
        self.window_s, self._clock = window_s, clock
        self.links = {name: Link(name, kind, clock) for name, kind in
                      (("guardian", "push"), ("brain_timeline", "push"), ("brain_pull", "pull"))}
        self._produced: deque[tuple[float, int]] = deque(maxlen=MAX_SAMPLES)

    def produced(self, count: int) -> None:
        """Readings the Twin signed this tick."""
        self._produced.append((self._clock(), count))

    def as_dict(self) -> dict[str, Any]:
        since = self._clock() - self.window_s
        made = sum(n for t, n in self._produced if t >= since)
        return {"window_s": self.window_s, "readings_per_s": round(made / self.window_s, 2),
                "links": {name: link.as_dict(self.window_s) for name, link in self.links.items()}}


class Timer:
    """Milliseconds since it was made: `ms = Timer(); await ...; ms()`."""

    def __init__(self) -> None:
        self._start = time.perf_counter()

    def __call__(self) -> float:
        return (time.perf_counter() - self._start) * 1000.0
