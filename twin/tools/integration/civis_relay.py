#!/usr/bin/env python3
"""Delivers the City Brain's (CIVIS) decisions to the Guardian, which audits them and forwards them to the Twin.

CIVIS decides, for each incident, the response it would execute (GET /phase2/status: `responses` with action,
actuator, parameters and the evidence readings). It holds a chosen response as `candidate_only`, with the code
GUARDIAN_EXACT_APPROVAL_UNAVAILABLE: it has no route to an approval. The Guardian (NexaGuard) offers that route:
POST /v1/actuator-calls audits a call against a trusted verdict (`trust_ref`) and forwards it to the Twin's
/tools/{action}. This relay connects the two and decides nothing:

  - only responses CIVIS marked `candidate_only` are sent; `deferred` ones never are,
  - the trust_ref is the Guardian's own verdict on one of the response's evidence readings, asked for by sensor
    and sequence number (POST /v1/verdicts/request); no trusted verdict, no call,
  - the Guardian may still deny the call (its audit), and the Twin may still refuse it,
  - one call per decision, action and target: its call_id is derived from them, so a repeat is a replay the
    Guardian answers from memory.

Run from twin/tools/integration (stack.sh starts it): reads BRAIN_SCENARIO_KEY and BRAIN_API_KEY from secrets.env.
This is integration glue until CIVIS calls the Guardian itself; see brain/docs/PHASE_2.md, open item 2.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SEND = "candidate_only"
MAX_ATTEMPTS = 3
TRANSIENT = {"twin_unreachable", None}   # no answer, or the Twin was down: worth another try; any other refusal is final


def call_key(decision_id: str, response: dict) -> str:
    """One stable id per decision, action and target."""
    params = response.get("params") or {}
    target = [decision_id, response.get("action"), response.get("actuator_id"), params.get("incident_id"),
              params.get("unit_type"), params.get("state"), response.get("resource_id")]
    return "civis-" + hashlib.sha256(json.dumps(target, sort_keys=True).encode()).hexdigest()[:20]


def evidence_for(decision: dict, response: dict) -> list[dict]:
    """The response's evidence readings with their sensor and sequence number, newest first."""
    wanted = set(response.get("reading_ids") or [])
    rows = [r for r in (decision.get("assessment", {}).get("evidence") or []) + (decision.get("reports") or [])
            if r.get("reading_id") in wanted and r.get("sensor_id") and isinstance(r.get("sequence_no"), int)]
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: r.get("timestamp") or "", reverse=True):
        if (r["sensor_id"], r["sequence_no"]) not in seen:
            seen.add((r["sensor_id"], r["sequence_no"]))
            out.append(r)
    return out


def pending_calls(status: dict) -> list[tuple[str, dict, dict]]:
    """(call key, decision, response) for every response CIVIS would execute."""
    out = []
    for decision in status.get("incidents") or []:
        for response in decision.get("responses") or []:
            if response.get("status") == SEND and response.get("action"):
                out.append((call_key(decision["decision_id"], response), decision, response))
    return out


def guardian_call(call_id: str, decision: dict, response: dict, trust_ref: str) -> dict:
    params = dict(response.get("params") or {})
    incident = params.get("incident_id") or decision.get("incident_id")
    findings = ", ".join(f.get("code", "") for f in decision.get("assessment", {}).get("findings") or [] if isinstance(f, dict))
    return {"call_id": call_id, "actuator_id": response.get("actuator_id"), "action": response["action"], "params": params,
            "zone_id": params.get("zone_id") or (evidence_for(decision, response) or [{}])[0].get("zone_id"),
            "requesting_layer": "brain", "trust_ref": trust_ref, "incident_id": incident,
            "justification": f"CIVIS decision {decision['decision_id']}: {response.get('objective') or ''} ({findings})"[:480]}


class Relay:
    def __init__(self, brain_url: str, brain_key: str, guardian_url: str, guardian_key: str = "", http=None, log=print) -> None:
        self.brain_url, self.brain_key = brain_url.rstrip("/"), brain_key
        self.guardian_url, self.guardian_key = guardian_url.rstrip("/"), guardian_key
        self.http = http or _http
        self.log = log
        self.done: set[str] = set()
        self.attempts: dict[str, int] = {}

    def trust_ref(self, decision: dict, response: dict) -> str | None:
        headers = {"X-API-Key": self.guardian_key} if self.guardian_key else {}
        for row in evidence_for(decision, response)[:6]:
            verdict = self.http("POST", self.guardian_url + "/v1/verdicts/request",
                                {"sensor_id": row["sensor_id"], "sequence_no": row["sequence_no"]}, headers)
            if isinstance(verdict, dict) and verdict.get("status") == "trusted" and verdict.get("verdict_id"):
                return verdict["verdict_id"]
        return None

    def once(self) -> int:
        status = self.http("GET", self.brain_url + "/phase2/status", None, {"Authorization": "Bearer " + self.brain_key})
        if not isinstance(status, dict):
            return 0
        sent = 0
        for key, decision, response in pending_calls(status):
            if key in self.done:
                continue
            ref = self.trust_ref(decision, response)
            if ref is None:
                continue   # no trusted verdict on its evidence (yet): CIVIS's call stays a candidate
            n = self.attempts.get(key, 0) + 1
            self.attempts[key] = n
            call_id = key if n == 1 else f"{key}-{n}"
            headers = {"X-API-Key": self.guardian_key} if self.guardian_key else {}
            answer = self.http("POST", self.guardian_url + "/v1/actuator-calls", guardian_call(call_id, decision, response, ref), headers)
            answer = answer if isinstance(answer, dict) else {}
            decision_txt = (answer.get("audit") or {}).get("decision", "no answer")
            self.log(f"{call_id} {response['action']} {response.get('actuator_id')} {response.get('params')} trust_ref={ref}: "
                     f"guardian {decision_txt}, twin {answer.get('status')} {answer.get('reason') or answer.get('unit_id') or ''}")
            sent += 1
            if answer.get("status") == "ok" or answer.get("reason") not in TRANSIENT or n >= MAX_ATTEMPTS:
                self.done.add(key)
        return sent


def _http(method: str, url: str, body, headers: dict):
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method,
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read() or b"null")
        except ValueError:
            return None
    except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError):
        return None


def main() -> int:
    env = dict(line.strip().split("=", 1) for line in Path("secrets.env").read_text().splitlines() if "=" in line and not line.startswith("#"))
    relay = Relay(os.environ.get("BRAIN_URL", "http://127.0.0.1:8012"), env["BRAIN_SCENARIO_KEY"],
                  os.environ.get("GUARDIAN_URL", "http://127.0.0.1:8013"), env.get("BRAIN_API_KEY", ""),
                  log=lambda m: print(time.strftime("%H:%M:%S"), m, flush=True))
    print("relay: CIVIS decisions -> Guardian audit -> Twin", flush=True)
    while True:
        relay.once()
        time.sleep(1.0)


if __name__ == "__main__":
    sys.exit(main())
