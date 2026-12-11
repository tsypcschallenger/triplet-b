"""What a scenario talks to. `LiveTarget` drives a running Guardian (and reads the running Twin) over HTTP and listens
to the Guardian's WebSocket timeline; tests provide an in-process target with the same methods."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any


class Check:
    """Collects named pass/fail checks and writes them as log lines."""

    def __init__(self, write) -> None:
        self.write, self.results = write, []

    def __call__(self, ok: bool, label: str, detail: Any = "") -> bool:
        self.results.append((bool(ok), label))
        self.write(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"  [{str(detail)[:300]}]" if detail not in ("", None) else ""))
        return bool(ok)

    def note(self, text: str) -> None:
        self.write(f"      {text}"[:600])

    @property
    def passed(self) -> bool:
        return bool(self.results) and all(ok for ok, _ in self.results)


class LiveTarget:
    def __init__(self, guardian: str, twin: str, key: str, twin_api_key: str, ops_key: str, brain_key: str = "") -> None:
        self.guardian, self.twin, self.key = guardian.rstrip("/"), twin.rstrip("/"), key
        self.twin_api_key, self.ops_key, self.brain_key = twin_api_key, ops_key, brain_key
        self._events: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._ws = threading.Thread(target=self._listen, daemon=True)
        self._ws.start()
        time.sleep(0.5)

    # ---- plumbing ----
    def _http(self, method: str, url: str, body: Any = None, headers: dict[str, str] | None = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            return {"_http_error": exc.code, "body": exc.read().decode()[:300]}

    def _listen(self) -> None:
        from websockets.sync.client import connect
        url = "ws" + self.guardian[self.guardian.index("://"):] + "/v1/ws/timeline"
        while not self._stop.is_set():
            try:
                with connect(url, additional_headers={"X-API-Key": self.twin_api_key}, open_timeout=5) as ws:
                    while not self._stop.is_set():
                        try:
                            self._events.append(json.loads(ws.recv(timeout=1)))
                        except TimeoutError:
                            continue
            except Exception:  # noqa: BLE001 - reconnect
                time.sleep(1)

    def close(self) -> None:
        self._stop.set()

    # ---- the scenario interface ----
    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)          # the real Twin keeps feeding honest readings meanwhile

    attack_label: str | None = None     # run_scenario sets attack:<scenario>-<time>; the Guardian's metrics read it

    def post(self, readings: list[dict[str, Any]], attack: bool = True) -> list[dict[str, Any]]:
        """attack=False for the scenario's own honest readings: they then count as honest in the detection-quality figures."""
        headers = {"X-API-Key": self.twin_api_key}
        if attack and self.attack_label:
            headers["X-Guardian-Eval"] = self.attack_label
        return self._http("POST", f"{self.guardian}/v1/readings", readings, headers)["results"]

    def brain(self, call: dict[str, Any]) -> dict[str, Any]:
        return self._http("POST", f"{self.guardian}/v1/actuator-calls", call, {"X-API-Key": self.brain_key} if self.brain_key else {})

    def verdict(self, sensor_id: str, sequence_no: int | None = None) -> dict[str, Any]:
        return self._http("POST", f"{self.guardian}/v1/verdicts/request", {"sensor_id": sensor_id, "sequence_no": sequence_no})

    def sensors(self) -> dict[str, dict[str, Any]]:
        rows = self._http("GET", f"{self.guardian}/api/sensors", headers={"X-Operator-Key": self.ops_key}).get("sensors", [])
        return {r["sensor_id"]: r for r in rows}

    def readings(self, limit: int = 300) -> list[dict[str, Any]]:
        return self._http("GET", f"{self.guardian}/api/readings?limit={limit}", headers={"X-Operator-Key": self.ops_key}).get("items", [])

    def threat(self) -> dict[str, Any]:
        return self._http("GET", f"{self.guardian}/api/threat", headers={"X-Operator-Key": self.ops_key})

    def op_action(self, sensor_id: str, action: str, reason: str) -> dict[str, Any]:
        return self._http("POST", f"{self.guardian}/api/sensors/{sensor_id}/actions", {"action": action, "reason": reason},
                          {"X-Operator-Key": self.ops_key})

    def twin_sensor_ids(self) -> set[str]:
        """The sensor ids the Twin knows right now (its city changes between scenario runs)."""
        body = self._http("GET", f"{self.twin}/topology")
        return {x["id"] for x in body.get("sensors", [])} if isinstance(body, dict) else set()

    def twin_quarantine(self) -> dict[str, str]:
        body = self._http("GET", f"{self.twin}/quarantine")
        return {d["device_id"]: d["mode"] for d in body.get("devices", [])} if isinstance(body, dict) else {}

    def events(self) -> list[dict[str, Any]]:
        return list(self._events)

    def honest_twin(self) -> bool:
        return True
