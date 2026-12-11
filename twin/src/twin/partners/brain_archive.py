"""A copy of the City Brain's decisions, kept by the Twin (GET /brain/decisions).

The Brain keeps only its latest events (1000 in memory), so a decision made early in a long run would vanish
from its GET /events. This polls that feed every POLL_S seconds and keeps every decision event it has not
seen, up to CAPACITY, oldest dropped first. Decision events are the real Brain's incident candidates and
response plans, and the mock Brain's incident reports and actuator calls. Brain events carry no id: one is
known by its time, kind and content.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import deque
from typing import Any

import httpx

from twin.contract import now_iso

log = logging.getLogger("twin.brain_archive")

DECISION_KINDS = frozenset({"incident_candidate", "response_plan_updated", "incident_reported", "actuator_called"})
CAPACITY = 20_000
POLL_S = 5.0
PAGE = 1000          # the most the Brain's GET /events gives
TIMEOUT_S = 3.0


def _key(event: dict[str, Any]) -> str:
    return json.dumps([event.get("ts"), event.get("kind"), event.get("message"), event.get("data")], sort_keys=True, default=str)


class BrainArchive:
    def __init__(self, url: str, capacity: int = CAPACITY) -> None:
        self.url = url.rstrip("/")
        self._kept: deque[dict[str, Any]] = deque()
        self._keys: set[str] = set()
        self.capacity = capacity
        self.dropped = 0                       # decisions let go to stay within the capacity
        self.last_poll: str | None = None
        self.error: str | None = None

    def take(self, events: list[Any]) -> int:
        """Keeps the decisions in one answer of GET /events that are new. Returns how many."""
        oldest = self._kept[0]["ts"] if self._kept else ""
        added = 0
        for event in events:
            if not isinstance(event, dict) or event.get("kind") not in DECISION_KINDS or not isinstance(event.get("ts"), str):
                continue
            key = _key(event)
            if key in self._keys or event["ts"] < oldest:    # seen, or older than what was already let go
                continue
            self._kept.append({"ts": event["ts"], "kind": event["kind"], "message": event.get("message", ""),
                               "data": event.get("data") or {}})
            self._keys.add(key)
            added += 1
        if added:
            ordered = sorted(self._kept, key=lambda e: e["ts"])
            self._kept = deque(ordered)
        while len(self._kept) > self.capacity:
            self._keys.discard(_key(self._kept.popleft()))
            self.dropped += 1
        return added

    async def poll(self, client: httpx.AsyncClient) -> None:
        try:
            resp = await client.get(f"{self.url}/events", params={"limit": PAGE}, timeout=TIMEOUT_S)
            resp.raise_for_status()
            self.take(resp.json()["events"])
            self.error = None
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            self.error = f"{type(exc).__name__}: {exc}"[:200]
        self.last_poll = now_iso()

    async def run(self) -> None:
        async with httpx.AsyncClient() as client:
            while True:
                await self.poll(client)
                await asyncio.sleep(POLL_S)

    def page(self, limit: int = 200, since: str = "", kind: str | None = None) -> dict[str, Any]:
        """Decisions at or after `since`, oldest first, the last `limit` of them."""
        chosen = [e for e in self._kept if e["ts"] >= since and (kind is None or e["kind"] == kind)]
        return {"decisions": chosen[-limit:] if limit else [], "kept": len(self._kept), "capacity": self.capacity,
                "dropped": self.dropped, "oldest": self._kept[0]["ts"] if self._kept else None,
                "last_poll": self.last_poll, "reachable": None if self.last_poll is None else self.error is None,
                "error": self.error}
