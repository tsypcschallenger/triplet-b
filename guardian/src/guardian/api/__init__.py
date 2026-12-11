"""HTTP and WebSocket doors. Thin: each module turns requests into calls on the Guardian service."""
from __future__ import annotations

from fastapi import HTTPException


def problem(status: int, code: str, message: str) -> HTTPException:
    """An HTTP error with the contract's body shape {error, message} (never a stack trace)."""
    return HTTPException(status, {"error": code, "message": message})
