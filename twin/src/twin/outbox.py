"""What the Twin sent the Guardian, message by message, for the UI's "what the Twin sends" view (GET /outbox).

A bounded log of the signed envelopes as they left (partners/guardian_push.py), newest last, each with what
came back: the Guardian's verdict, its error, or why the batch never arrived. The signature is shown as a
fingerprint, its first FINGERPRINT_CHARS hex characters: enough to tell two messages apart and to match one
against the Guardian's logs, and the full value is never served.
"""
from __future__ import annotations

from collections import deque
from typing import Any

from twin.contract import now_iso

CAPACITY = 1000
FINGERPRINT_CHARS = 12


def fingerprint(signature: str | None) -> str | None:
    return signature[:FINGERPRINT_CHARS] if signature else None


class Outbox:
    def __init__(self, capacity: int = CAPACITY) -> None:
        self.capacity = capacity
        self._sent: deque[dict[str, Any]] = deque(maxlen=capacity)
        self._number = 0

    def record(self, to: str, envelopes: list[dict[str, Any]], results: list[Any] | None = None,
               failure: str | None = None) -> None:
        """One batch: `results` in the order of the envelopes (the Guardian's answer), or `failure` when none came."""
        at = now_iso()
        for i, envelope in enumerate(envelopes):
            self._number += 1
            result = results[i] if results is not None and i < len(results) else None
            self._sent.append({"n": self._number, "at": at, "to": to, **_message(envelope), "outcome": _outcome(result, failure)})

    def page(self, limit: int = 100, after: int = 0) -> dict[str, Any]:
        """Up to `limit` messages numbered above `after`, newest first."""
        newer = [m for m in self._sent if m["n"] > after]
        return {"capacity": self.capacity, "latest": self._number, "messages": list(reversed(newer[-limit:])) if limit else []}


def _message(envelope: dict[str, Any]) -> dict[str, Any]:
    shown = {k: v for k, v in envelope.items() if k != "hmac"}
    return {**shown, "hmac_fingerprint": fingerprint(envelope.get("hmac"))}


def _outcome(result: Any, failure: str | None) -> dict[str, Any]:
    if failure is not None:
        return {"status": "not_delivered", "error": failure[:200]}
    if isinstance(result, dict) and isinstance(result.get("verdict"), dict):
        verdict = result["verdict"]
        return {"status": "verdict", "trust": verdict.get("status"), "verdict_id": verdict.get("verdict_id")}
    if isinstance(result, dict) and "error" in result:
        error = result["error"] if isinstance(result["error"], dict) else {"error": str(result["error"])}
        return {"status": "refused", "error": error.get("error"), "message": str(error.get("message", ""))[:200]}
    return {"status": "no_answer"}
