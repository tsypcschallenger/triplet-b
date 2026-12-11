"""Sends the responses CIVIS itself chose to the Guardian, which audits them and forwards them to the Twin.

CIVIS holds a chosen response as `candidate_only`: it has a typed action, its actuator, its parameters and the readings
that support it. The Guardian (NexaGuard) offers the route CIVIS lacked, `POST /v1/actuator-calls`: it audits the call
against a trusted verdict (`trust_ref`) and forwards it to the Twin's `/tools/{action}`. This module connects the two and
decides nothing:

  - only `candidate_only` responses are sent, never `deferred` or `blocked` ones;
  - the trust_ref is the Guardian's own verdict on one of the response's evidence readings, asked for by sensor and
    sequence number (`POST /v1/verdicts/request`); no trusted verdict, no call, the response stays a candidate;
  - the Guardian may still deny the call and the Twin may still refuse it: the outcome is recorded, not assumed;
  - one call per decision, action and target: the call id is derived from them, so a repeat is a replay the Guardian
    answers from memory.

It is off unless CIVIS_PHASE2_EXECUTE=1 and the Guardian URL and key are configured (phase2_app.py).
"""

import hashlib
import json
from collections import OrderedDict

import httpx

SEND = "candidate_only"
MAX_ATTEMPTS = 3
MAX_REMEMBERED = 2_000
TRANSIENT = {"twin_unreachable", None}   # no answer, or the Twin was down: worth another try; any other refusal is final


def call_key(decision_id, response):
    """One stable id per decision, action and target."""
    params = response.get("params") or {}
    target = [decision_id, response.get("action"), response.get("actuator_id"), params.get("incident_id"),
              params.get("unit_type"), params.get("state"), response.get("resource_id")]
    return "civis-" + hashlib.sha256(json.dumps(target, sort_keys=True).encode()).hexdigest()[:20]


def evidence_for(decision, response):
    """The response's evidence readings with their sensor and sequence number, newest first."""
    wanted = set(response.get("reading_ids") or [])
    rows = [row for row in (decision.get("assessment", {}).get("evidence") or []) + (decision.get("reports") or [])
            if row.get("reading_id") in wanted and row.get("sensor_id") and isinstance(row.get("sequence_no"), int)]
    seen, out = set(), []
    for row in sorted(rows, key=lambda row: row.get("timestamp") or "", reverse=True):
        if (row["sensor_id"], row["sequence_no"]) not in seen:
            seen.add((row["sensor_id"], row["sequence_no"]))
            out.append(row)
    return out


def guardian_call(call_id, decision, response, trust_ref):
    params = dict(response.get("params") or {})
    incident = params.get("incident_id") or decision.get("incident_id")
    findings = ", ".join(f.get("code", "") for f in decision.get("assessment", {}).get("findings") or [] if isinstance(f, dict))
    return {"call_id": call_id, "actuator_id": response.get("actuator_id"), "action": response["action"], "params": params,
            "zone_id": params.get("zone_id") or (evidence_for(decision, response) or [{}])[0].get("zone_id"),
            "requesting_layer": "brain", "trust_ref": trust_ref, "incident_id": incident,
            "justification": f"CIVIS decision {decision['decision_id']}: {response.get('objective') or ''} ({findings})"[:480]}


class GuardianDispatcher:
    """`client`: an httpx.AsyncClient with the Guardian's base URL. `record(kind, message, **fields)`: the Brain's event log."""

    def __init__(self, client, api_key, record):
        self.client, self.record = client, record
        self.headers = {"X-API-Key": api_key}
        self.done = set()
        self.attempts = {}
        self.results = OrderedDict()   # call key -> what happened, newest last

    async def _post(self, path, body):
        try:
            response = await self.client.post(path, json=body, headers=self.headers)
            answer = response.json()
        except (httpx.HTTPError, ValueError):
            return None
        return answer if isinstance(answer, dict) else None

    async def trust_ref(self, decision, response):
        for row in evidence_for(decision, response)[:6]:
            verdict = await self._post("/v1/verdicts/request", {"sensor_id": row["sensor_id"], "sequence_no": row["sequence_no"]})
            if verdict and verdict.get("status") == "trusted" and verdict.get("verdict_id"):
                return verdict["verdict_id"]
        return None

    async def run_once(self, decisions):
        """Sends every chosen response not sent yet. Returns how many calls it made."""
        sent = 0
        for decision in decisions:
            for response in decision.get("responses") or []:
                if response.get("status") != SEND or not response.get("action"):
                    continue
                key = call_key(decision["decision_id"], response)
                if key in self.done:
                    continue
                ref = await self.trust_ref(decision, response)
                if ref is None:
                    continue   # no trusted verdict on its evidence (yet): the response stays a candidate
                attempt = self.attempts.get(key, 0) + 1
                self.attempts[key] = attempt
                call_id = key if attempt == 1 else f"{key}-{attempt}"
                answer = await self._post("/v1/actuator-calls", guardian_call(call_id, decision, response, ref)) or {}
                sent += 1
                outcome = {"call_id": call_id, "decision_id": decision["decision_id"], "incident_id": decision.get("incident_id"),
                           "action": response["action"], "actuator_id": response.get("actuator_id"), "attempt": attempt,
                           "outcome": answer.get("status") or "no_answer", "guardian": (answer.get("audit") or {}).get("decision"),
                           "reason": answer.get("reason")}
                self.results[key] = outcome
                while len(self.results) > MAX_REMEMBERED:
                    self.results.popitem(last=False)
                self.record("actuator_called", f"CIVIS asked the Guardian to carry out {response['action']} for {decision.get('incident_id')}.",
                            refs=list(response.get("reading_ids") or []), **outcome)
                if answer.get("status") == "ok" or answer.get("reason") not in TRANSIENT or attempt >= MAX_ATTEMPTS:
                    self.done.add(key)
        return sent
