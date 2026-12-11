#!/usr/bin/env python3
"""Measures the Guardian's latency over HTTP: POST /v1/readings with a 28-reading batch (one Twin tick) and
POST /v1/verdicts/request. Prints p50/p95/max in milliseconds.

    python guardian/tools/measure_latency.py [--guardian http://localhost:8003] [--n 300]
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

import httpx

sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
from tools.attack_injector import Attacker  # noqa: E402


def pct(values: list[float], p: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(round(p / 100 * (len(values) - 1))))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--guardian", default=os.environ.get("GUARDIAN_URL", "http://localhost:8003"))
    ap.add_argument("--n", type=int, default=300)
    a = ap.parse_args()
    key = os.environ.get("TWIN_HMAC_SECRET") or os.environ.get("TWIN_HMAC_KEY") or "dev-only-hmac-key"
    headers = {"X-API-Key": os.environ.get("TWIN_API_KEY", "dev-only-twin-key")}
    atk = Attacker(key)
    batch_ms, ask_ms = [], []
    with httpx.Client(base_url=a.guardian.rstrip("/"), timeout=5.0) as c:
        for i in range(a.n):
            batch = [atk.envelope(f"rain-dip-{90 + j}-{90 + j}", "rain_gauge", "zone-03", {"rainfall_mm_h": 0.0}, i + 1, reset=(i == 0))
                     for j in range(28)]
            t0 = time.perf_counter()
            r = c.post("/v1/readings", json=batch, headers=headers)
            batch_ms.append((time.perf_counter() - t0) * 1000)
            assert r.status_code == 200 and len(r.json()["results"]) == 28
            t0 = time.perf_counter()
            c.post("/v1/verdicts/request", json={"sensor_id": "rain-dip-90-90", "sequence_no": i + 1})
            ask_ms.append((time.perf_counter() - t0) * 1000)
    for name, v in (("POST /v1/readings (28 readings)", batch_ms), ("POST /v1/verdicts/request", ask_ms)):
        print(f"{name}: n={len(v)} p50={statistics.median(v):.1f} ms p95={pct(v, 95):.1f} ms max={max(v):.1f} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
