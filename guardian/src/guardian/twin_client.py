"""The Guardian's calls to the Twin: GET /topology, GET /quarantine, POST /tools/{action}. Every call has a
timeout; failures raise TwinUnreachable (never an HTTP error passed through). The Twin answers /tools/* with
HTTP 200 even for a refusal, so any HTTP error or transport failure is `twin_unreachable` for the caller.
"""
from __future__ import annotations

from typing import Any

import httpx


class TwinUnreachable(Exception):
    pass


class TwinClient:
    def __init__(self, base_url: str, tools_api_key: str = "", timeout_s: float = 3.0,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {"X-API-Key": tools_api_key} if tools_api_key else {}
        self._client = httpx.AsyncClient(timeout=timeout_s, transport=transport)
        self.reachable: bool | None = None

    async def close(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, path: str, **kw: Any) -> Any:
        if not self.base_url:
            raise TwinUnreachable("TWIN_URL is not set")
        try:
            resp = await self._client.request(method, f"{self.base_url}{path}", headers=self.headers, **kw)
        except httpx.HTTPError as exc:
            raise TwinUnreachable(f"{type(exc).__name__}: {exc}"[:200]) from exc
        if resp.status_code >= 400:
            raise TwinUnreachable(f"HTTP {resp.status_code} on {path}")
        try:
            return resp.json()
        except ValueError as exc:
            raise TwinUnreachable(f"non-JSON answer on {path}") from exc

    async def topology(self) -> dict[str, Any]:
        body = await self._request("GET", "/topology")
        if not isinstance(body, dict) or "sensors" not in body:
            raise TwinUnreachable("topology without sensors")
        return body

    async def quarantine(self) -> dict[str, str]:
        """device id -> mode, as the Twin sees it."""
        body = await self._request("GET", "/quarantine")
        try:
            return {d["device_id"]: d.get("mode", "") for d in body["devices"]}
        except (KeyError, TypeError) as exc:
            raise TwinUnreachable("unexpected /quarantine shape") from exc

    async def tool(self, action: str, call: dict[str, Any]) -> dict[str, Any]:
        body = await self._request("POST", f"/tools/{action}", json=call)
        if not isinstance(body, dict) or "status" not in body:
            raise TwinUnreachable(f"unexpected /tools/{action} answer")
        return body
