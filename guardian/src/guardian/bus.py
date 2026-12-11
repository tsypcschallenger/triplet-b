"""Fan-out of timeline events to every WebSocket client (the Twin's GuardianTimeline, consoles), plus a
ring buffer of the latest ones. Messages follow the Twin's expected shape:

    {type, ts, sensor_id, zone_id, actuator_id, summary, data}   type in reading|verdict|containment|system|alert|error|action

A slow or dead client never blocks the pipeline: each has a bounded queue, and a client whose queue is full is
dropped (it reconnects and continues; the stream has no history by design).
"""
from __future__ import annotations

import asyncio
from collections import deque
from typing import Any, Callable

from guardian.audit.log import iso

TYPES = ("reading", "verdict", "containment", "system", "alert", "error", "action")


class Bus:
    def __init__(self, clock: Callable[[], float], queue_size: int = 2000, ring: int = 2000) -> None:
        self.clock = clock
        self.queue_size = queue_size
        self._clients: set[asyncio.Queue] = set()
        self.ring: deque[dict[str, Any]] = deque(maxlen=ring)
        self.dropped_clients = 0
        self.listeners: list[Callable[[dict[str, Any]], None]] = []

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=self.queue_size)
        self._clients.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._clients.discard(queue)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def publish(self, type_: str, summary: str, sensor_id: str | None = None, zone_id: str | None = None,
                actuator_id: str | None = None, **data: Any) -> dict[str, Any]:
        assert type_ in TYPES, type_
        message = {"type": type_, "ts": iso(self.clock()), "sensor_id": sensor_id, "zone_id": zone_id,
                   "actuator_id": actuator_id, "summary": summary[:300], "data": data}
        self.ring.append(message)
        for queue in list(self._clients):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                self._clients.discard(queue)
                self.dropped_clients += 1
                try:   # tell the writer to stop: it closes the socket
                    queue.get_nowait()
                    queue.put_nowait(None)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass
        for listener in self.listeners:
            listener(message)
        return message
