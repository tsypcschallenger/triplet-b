#!/usr/bin/env python3
"""Runs one Guardian scenario (g1..g7) against a running Guardian and Twin, and leaves its log in the triplet's
logs/ folder: logs/<id>-<UTC time>.log, ending with `# result: PASS` or `# result: FAIL` (as the Twin's logs).

    python guardian/tools/run_scenario.py g1          (works the same on Windows / PowerShell)

GUARDIAN_URL (default http://localhost:8003), TWIN_URL (http://localhost:8001), TWIN_HMAC_SECRET / TWIN_HMAC_KEY,
TWIN_API_KEY, OPS_API_KEY and BRAIN_API_KEY (sent only when GUARDIAN_REQUIRE_BRAIN_KEY=1) come from the environment;
the root scenarios/g*.sh wrappers load the root .env first. LOG_DIR overrides the logs folder.
"""
from __future__ import annotations

import importlib
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src"), str(HERE.parent)]

from scenarios.target import Check, LiveTarget  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].lower().startswith("g"):
        print(__doc__)
        return 2
    sid = sys.argv[1].lower()
    module = importlib.import_module(f"scenarios.{sid}")
    log_dir = Path(os.environ.get("LOG_DIR") or HERE.parent.parent / "logs")
    log_dir.mkdir(parents=True, exist_ok=True)
    path = log_dir / f"{sid}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.log"
    lines: list[str] = []

    def write(text: str) -> None:
        line = f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {text}"
        print(line, flush=True)
        lines.append(line)

    env = os.environ
    key = env.get("TWIN_HMAC_SECRET") or env.get("TWIN_HMAC_KEY") or "dev-only-hmac-key"
    target = LiveTarget(env.get("GUARDIAN_URL", "http://localhost:8003"), env.get("TWIN_URL", "http://localhost:8001"), key,
                        env.get("TWIN_API_KEY", "dev-only-twin-key"), env.get("OPS_API_KEY", "dev-only-ops-key"),
                        env.get("BRAIN_API_KEY", "") if env.get("GUARDIAN_REQUIRE_BRAIN_KEY") == "1" else "")
    target.attack_label = f"attack:{module.ID.lower()}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}"
    check = Check(write)
    write(f"START {module.ID} {module.NAME}  guardian={target.guardian} twin={target.twin}")
    try:
        module.run(target, check)
    except Exception as exc:  # noqa: BLE001 - a crash is a FAIL with its reason in the log
        check(False, f"scenario raised {type(exc).__name__}: {exc}")
        lines.append("".join(traceback.format_exc(limit=3)))
    finally:
        target.close()
    write(f"END {module.ID}: {sum(ok for ok, _ in check.results)}/{len(check.results)} checks passed")
    result = "PASS" if check.passed else "FAIL"
    lines.append(f"# result: {result}")
    print(f"# result: {result}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"log: {path}")
    return 0 if check.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
