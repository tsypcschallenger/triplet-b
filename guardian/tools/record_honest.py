#!/usr/bin/env python3
"""Records an honest baseline: runs one of the Twin's Test Book scenarios (t1..t4) on a running Twin that pushes to
a running Guardian started with GUARDIAN_RECORD_FILE, then cuts the readings received during the run into
guardian/tests/fixtures/honest_<id>.ndjson and checks that none of them was judged untrusted, live and on replay.

    python guardian/tools/record_honest.py t1 --record /path/to/record.ndjson [--twin http://localhost:8001]
        [--guardian http://localhost:8003] [--key $TWIN_HMAC_SECRET]

Also writes tests/fixtures/topology.json (the Twin's GET /topology) once.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src"), str(HERE.parent)]
FIXTURES = HERE.parent / "tests" / "fixtures"


def _call(url: str, body: dict | None = None, key: str = "") -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", "X-Operator-Key": key})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.load(resp)


def run(scenario: str, record: Path, twin: str, guardian: str, key: str, operator_key: str) -> int:
    from tools.replay import load, replay

    FIXTURES.mkdir(parents=True, exist_ok=True)
    topo_path = FIXTURES / "topology.json"
    if not topo_path.exists():
        topo_path.write_text(json.dumps(_call(f"{twin}/topology")), encoding="utf-8")
    offset = record.stat().st_size if record.exists() else 0
    before = _call(f"{guardian}/health")
    started = _call(f"{twin}/scenarios/{scenario}/run", {"brain": "auto"}, operator_key)
    print(f"{scenario} started at {started['started_at']}")
    while True:
        time.sleep(1.0)
        status = _call(f"{twin}/scenarios", key=operator_key)
        last = status["last"]
        if status["current"] is None and last and last["id"] == scenario and last["finished_at"] >= started["started_at"]:
            break
    after = _call(f"{guardian}/health")
    with record.open("rb") as fh:
        fh.seek(offset)
        lines = [ln for ln in fh.read().decode().splitlines() if ln.strip()]
    out = FIXTURES / f"honest_{scenario}.ndjson"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    live_untrusted = after["untrusted"] - before["untrusted"]
    _, verdicts = replay(load(out), key, json.loads(topo_path.read_text()))
    bad = [v for v in verdicts if v["status"] != "trusted"]
    print(f"{scenario}: Twin result {last['result']}; {len(lines)} readings recorded to {out.name}; "
          f"untrusted live {live_untrusted}, on replay {len(bad)}")
    for v in bad[:10]:
        print("  ", v["reading_ref"], v["reasons"])
    return 0 if last["result"] == "PASS" and live_untrusted == 0 and not bad else 1


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("scenario")
    p.add_argument("--record", type=Path, default=Path(os.environ.get("GUARDIAN_RECORD_FILE", "guardian-record.ndjson")))
    p.add_argument("--twin", default=os.environ.get("TWIN_URL", "http://localhost:8001"))
    p.add_argument("--guardian", default=os.environ.get("GUARDIAN_URL", "http://localhost:8003"))
    p.add_argument("--key", default=os.environ.get("TWIN_HMAC_SECRET") or os.environ.get("TWIN_HMAC_KEY") or "dev-only-hmac-key")
    p.add_argument("--operator-key", default=os.environ.get("TWIN_OPERATOR_KEY", "dev-only-operator-key"))
    a = p.parse_args()
    return run(a.scenario, a.record, a.twin.rstrip("/"), a.guardian.rstrip("/"), a.key, a.operator_key)


if __name__ == "__main__":
    raise SystemExit(main())
