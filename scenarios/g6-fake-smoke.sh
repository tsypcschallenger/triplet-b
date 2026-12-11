#!/usr/bin/env bash
# G6 fake-smoke: the Guardian's scenario (guardian/docs/TESTBOOK-guardian.md). Needs the triplet running (docker compose up).
# The logic lives in Python so it also runs on Windows: python guardian/tools/run_scenario.py g6
# The Python runner writes logs/g6-<UTC time>.log itself, ending with "# result: PASS" or "# result: FAIL".
set -euo pipefail
ID="${ID:-G6}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if [ -f "$ROOT/.env" ]; then set -a; . "$ROOT/.env"; set +a; fi
mkdir -p "$ROOT/logs"
export GUARDIAN_URL="${GUARDIAN_PUBLIC_URL:-http://localhost:8003}" TWIN_URL="${TWIN_PUBLIC_URL:-http://localhost:8001}"

trigger() { python3 "$ROOT/guardian/tools/run_scenario.py" g6; }

trigger
