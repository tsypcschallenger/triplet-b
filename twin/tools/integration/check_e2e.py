#!/usr/bin/env python3
"""Proves the triplet works end to end: runs one scenario and follows it through every hop, each read from the
layer that did it, not from the Twin's word alone.

  1. Twin       simulates the incident                     Twin timeline: sim_incident or sim_fire_started
  2. Twin  ->  Guardian   sends the signed readings         Twin /connection: Guardian link up, no error;
                                                            Twin timeline: emergency_call_reading or building_fire_reading
  3. Guardian   judges them                                 Twin /guardian/stats: new trusted incident reports;
                                                            Twin timeline: verdict_issued from the Guardian's own stream
  4. Twin  ->  Brain      the Brain sees the incident        Brain /phase2/status: an incident for this run
  5. Brain      decides a response                          Brain /phase2/status: a dispatch_unit it chose (candidate_only)
  6. Brain -> Guardian    the call is audited               Guardian /v1/actuator-calls: a new civis-* call, allowed
  7. Guardian -> Twin     the Twin carries it out           Guardian audit: twin_status ok; Twin timeline: unit_dispatched
  8. Twin       the unit reaches the scene                  Twin timeline: sim_unit_arrived
  9. Twin  ->  Brain      the Brain sees the outcome         Brain /phase2/status: Twin feedback on the incident

Run from twin/tools/integration with the stack up:  python3 check_e2e.py [t1|t2|t3|t4]
Exit code 0 only when every hop passed. Keys come from secrets.env and are never printed.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# the local stack by default; E2E_TWIN_URL, E2E_BRAIN_URL, E2E_GUARDIAN_URL and E2E_ENV (the env file holding the keys) point it at another one,
# for example the docker compose stack (README.md)
TWIN = os.environ.get("E2E_TWIN_URL", "http://127.0.0.1:8011")
BRAIN = os.environ.get("E2E_BRAIN_URL", "http://127.0.0.1:8012")
GUARDIAN = os.environ.get("E2E_GUARDIAN_URL", "http://127.0.0.1:8013")
TIMEOUT_S = 180
STARTS = ("sim_incident", "sim_fire_started")                              # how an incident begins in the Twin
REPORTS = ("emergency_call_reading", "building_fire_reading")             # the readings that report it
REPORT_TYPES = ("emergency_call", "building_fire", "cctv_anomaly")        # their sensor types at the Guardian


def judge(start: dict, end: dict, brain_seen: dict) -> list[tuple[str, bool, str]]:
    """start/end: snapshots before and after; brain_seen: the most the Brain reported during the run.
    Returns (hop, passed, evidence) for every hop."""
    events = end["events"]
    kinds = [(e.get("layer"), e.get("kind")) for e in events]
    count = lambda layer, kind: kinds.count((layer, kind))
    link = end["connection"].get("links", {}).get("guardian", {})
    calls_before = {c["call_id"] for c in start["calls"]}
    new_calls = [c for c in end["calls"] if c["call_id"] not in calls_before and str(c["call_id"]).startswith("civis-")]
    dispatches = [c for c in new_calls if c.get("action") == "dispatch_unit"]
    by_type = lambda snap: snap["gstats"].get("by_type", {})
    trusted = lambda snap: sum(by_type(snap).get(t, {}).get("trusted", 0) for t in REPORT_TYPES)
    starts = sum(count("twin", k) for k in STARTS)
    reports = sum(count("twin", k) for k in REPORTS)
    hops = [
        ("1 Twin simulates the incident", starts > 0, f"{starts} incident start(s)"),
        ("2 Twin -> Guardian: signed readings sent", link.get("reachable") is True and not link.get("last_error")
         and reports > 0,
         f"link reachable={link.get('reachable')}, last_error={link.get('last_error')}, {reports} incident report reading(s)"),
        ("3 Guardian judges them trusted", trusted(end) > trusted(start) and count("guardian", "verdict_issued") > 0,
         f"trusted incident reports {trusted(start)} -> {trusted(end)}, "
         f"{count('guardian', 'verdict_issued')} verdict(s) on the Guardian's stream"),
        ("4 Brain sees the incident", bool(brain_seen.get("incidents")),
         f"incidents {sorted(brain_seen.get('incidents', []))}"),
        ("5 Brain decides a response", bool(brain_seen.get("chosen")),
         f"chosen {sorted(brain_seen.get('chosen', []))}"),
        ("6 Guardian audits the Brain's call", any(c.get("decision") == "allowed" for c in dispatches),
         "; ".join(f"{c['action']} {c.get('actuator_id')}: {c.get('decision')}" for c in new_calls) or "no new call"),
        ("7 Twin carries it out", any(c.get("twin_status") == "ok" for c in dispatches) and count("twin", "unit_dispatched") > 0,
         "; ".join(f"{c['action']}: twin {c.get('twin_status')} {c.get('reason') or ''}".strip() for c in new_calls) or "no call"),
        ("8 The unit reaches the scene", count("twin", "sim_unit_arrived") > 0,
         f"{count('twin', 'sim_unit_arrived')} arrival(s)"),
        ("9 Brain sees the outcome", bool(brain_seen.get("feedback")),
         f"Twin feedback seen by the Brain: {sorted(brain_seen.get('feedback', [])) or 'none'}"),
    ]
    return hops


def brain_progress(status: dict, before: int, seen: dict) -> None:
    """Keeps the most the Brain reported for a Twin run newer than `before`, the one it was on before the start
    (it numbers runs its own way, a live reset counts too; and its view empties when the run ends)."""
    if not isinstance(status, dict) or not isinstance(status.get("twin_run_id"), int) or status["twin_run_id"] <= before:
        return
    for d in status.get("incidents") or []:
        seen.setdefault("incidents", set()).add(d.get("incident_id"))
        for r in d.get("responses") or []:
            # chosen, or chosen and already carried out: once the Brain has sent a response and the Twin's feedback shows it, the Brain
            # lists it as deferred with RESPONSE_ALREADY_OBSERVED, which a poll a moment late would otherwise miss
            if r.get("action") == "dispatch_unit" and (r.get("status") == "candidate_only"
                                                       or "RESPONSE_ALREADY_OBSERVED" in (r.get("reason_codes") or [])):
                seen.setdefault("chosen", set()).add(f"{d.get('incident_id')} {(r.get('params') or {}).get('unit_type')}")
        a = d.get("assessment") or {}
        if a.get("twin_reported_phase") or a.get("lifecycle") not in (None, "reports_under_assessment"):
            seen.setdefault("feedback", set()).add(f"{d.get('incident_id')} {a.get('twin_reported_phase') or a.get('lifecycle')}")


def http(method: str, url: str, headers: dict, body=None):
    req = urllib.request.Request(url, method=method, headers={"Content-Type": "application/json", **headers},
                                 data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        if e.code == 409:   # the Twin is still running a scenario
            return {"busy": True}
        raise SystemExit(f"{url.split('?')[0]} answered HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise SystemExit(f"cannot reach {url.split('?')[0]}: {e}")


def main() -> int:
    scenario = (sys.argv[1:] or ["t1"])[0]
    env = dict(l.split("=", 1) for l in Path(os.environ.get("E2E_ENV", "secrets.env")).read_text().splitlines() if "=" in l and not l.startswith("#"))
    op = {"X-Operator-Key": env["TWIN_OPERATOR_KEY"]}
    ops = {"X-API-Key": env["OPS_API_KEY"]}
    brain = {"Authorization": "Bearer " + env["BRAIN_SCENARIO_KEY"]}

    def snapshot(since: str | None):
        tl = http("GET", f"{TWIN}/timeline" + (f"?since={since}" if since else ""), op)
        return {"events": [e for e in tl.get("events", []) if not since or e.get("ts", "") >= since],
                "calls": http("GET", f"{GUARDIAN}/v1/actuator-calls?limit=500", ops).get("calls", []),
                "gstats": http("GET", f"{TWIN}/guardian/stats?window=3600", op),
                "connection": http("GET", f"{TWIN}/connection", op)}

    waited, said = time.time(), False
    while True:   # the baselines are taken right before the start, so nothing from an earlier run counts
        start = snapshot(None)
        brain_before = http("GET", f"{BRAIN}/phase2/status", brain).get("twin_run_id") or 0
        run = http("POST", f"{TWIN}/scenarios/{scenario}/run", op, {"speed": 4})
        if not run.get("busy") or time.time() - waited > TIMEOUT_S:
            break
        if not said:
            print("the Twin is still running a scenario: waiting for it to finish ...", flush=True)
            said = True
        time.sleep(3)
    if "run" not in run:
        print(f"could not start {scenario}: {run}")
        return 1
    print(f"{scenario}: {run.get('name')} (Twin run {run['run']}), following it for up to {TIMEOUT_S} s ...", flush=True)
    seen: dict = {}
    deadline = time.time() + TIMEOUT_S
    while time.time() < deadline:
        brain_progress(http("GET", f"{BRAIN}/phase2/status", brain), brain_before, seen)
        end = snapshot(run["started_at"])
        hops = judge(start, end, seen)
        if all(ok for _, ok, _ in hops):
            break
        time.sleep(2)
    width = max(len(h) for h, _, _ in hops)
    for hop, ok, evidence in hops:
        print(f"  {'PASS' if ok else 'FAIL'}  {hop:<{width}}  {evidence}")
    passed = sum(ok for _, ok, _ in hops)
    print(f"{passed}/{len(hops)} hops passed: {'END TO END OK' if passed == len(hops) else 'NOT end to end'}")
    return 0 if passed == len(hops) else 1


if __name__ == "__main__":
    sys.exit(main())
