"""HMAC rule shared by readings (Twin signs, we verify) and verdicts (we sign `provenance`).

SHA-256 over the parsed object minus the signature field, serialised as
json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(). We always verify the
parsed object, never the raw bytes, so floats re-serialise exactly as the Twin's Python wrote them.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any


def canonical(body: dict[str, Any], drop: str) -> bytes:
    return json.dumps({k: v for k, v in body.items() if k != drop}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode()


def reading_hmac(envelope: dict[str, Any], key: str) -> str:
    return hmac.new(key.encode(), canonical(envelope, "hmac"), hashlib.sha256).hexdigest()


def reading_signature_ok(envelope: dict[str, Any], key: str) -> bool:
    given = envelope.get("hmac")
    if not isinstance(given, str):
        return False
    try:
        expected = reading_hmac(envelope, key)
    except (TypeError, ValueError):   # unserialisable content cannot have been signed
        return False
    return hmac.compare_digest(given.encode(), expected.encode())


def sign_verdict(verdict: dict[str, Any], key: str) -> dict[str, Any]:
    """The verdict with `provenance: {signed_by: guardian, hmac}` over everything else."""
    mac = hmac.new(key.encode(), canonical(verdict, "provenance"), hashlib.sha256).hexdigest()
    return {**verdict, "provenance": {"signed_by": "guardian", "hmac": mac}}


def verdict_signature_ok(verdict: dict[str, Any], key: str) -> bool:
    given = (verdict.get("provenance") or {}).get("hmac", "")
    mac = hmac.new(key.encode(), canonical(verdict, "provenance"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(str(given).encode(), mac.encode())


def keys_equal(given: str | None, expected: str) -> bool:
    """Constant-time API key comparison. An empty expected key means the door is open."""
    if not expected:
        return True
    return hmac.compare_digest((given or "").encode(), expected.encode())
