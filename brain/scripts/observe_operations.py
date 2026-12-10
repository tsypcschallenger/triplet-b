"""Observe the real Twin and CIVIS on a dedicated local simulation stack."""

import argparse
import json
import os
import time

import httpx

CASES = {"ped-hit": "casualty_response", "car-crash": "collision_control",
         "building-fire": "fire_response", "flood": "flood_rescue"}


def run(twin, brain, case, expected, deadline):
    reset = twin.post("/live/control", json={"action": "load", "scenario": case, "seed": 42})
    reset.raise_for_status()
    run_id = reset.json()["run_id"]
    speed = twin.post("/live/control", json={"action": "speed", "speed": 8})
    speed.raise_for_status()
    end = time.monotonic() + deadline
    observed = set()
    while time.monotonic() < end:
        response = brain.get("/phase2/status")
        response.raise_for_status()
        data = response.json()
        assert data["actuation_enabled"] is False
        if data["twin_run_id"] == run_id:
            for incident in data["incidents"]:
                goals = {goal["id"] for goal in incident["assessment"]["objectives"]}
                observed.update(goals)
                if expected in goals and data["resource_snapshot_fresh"]:
                    return {"scenario": case, "run_id": data["run_id"], "goal": expected,
                            "objectives": sorted(goals), "status": incident["status"],
                            "plans": [{"action": p["action"], "unit": p["params"].get("unit_type"),
                                       "status": p["status"], "reason_codes": p["reason_codes"]}
                                      for p in incident["responses"]]}
        time.sleep(0.4)
    raise AssertionError(f"{case}: expected {expected}; observed {sorted(observed)}")


def compound(twin, brain, building, deadline):
    flood = run(twin, brain, "flood", "flood_rescue", deadline)
    fire = twin.post("/simulators/ignite_fire", json={"building_id": building})
    fire.raise_for_status()
    end = time.monotonic() + 30
    while time.monotonic() < end:
        response = brain.get("/phase2/status")
        response.raise_for_status()
        data = response.json()
        if data["run_id"] != flood["run_id"]:
            raise AssertionError("Compound scenario run unexpectedly changed")
        goals = {goal["id"]: incident for incident in data["incidents"]
                 for goal in incident["assessment"]["objectives"]}
        if {"fire_response", "flood_rescue"} <= goals.keys() and data["resource_snapshot_fresh"]:
            fire_choices = [{"objective": name, "status": p["status"], "unit": p["resource_id"],
                             "reason_codes": p["reason_codes"]}
                            for name, decision in goals.items() for p in decision["responses"]
                            if p["params"].get("unit_type") == "fire"]
            assignments = [p["unit"] for p in fire_choices if p["status"] == "candidate_only" and p["unit"]]
            assert not data["actuation_enabled"] and len(assignments) == len(set(assignments))
            return {"scenario": "compound_fire_and_flood", "run_id": data["run_id"], "choices": fire_choices}
        time.sleep(0.4)
    raise AssertionError("Native fire and flood reports did not overlap inside the observation window")


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--twin", required=True, help="Dedicated Twin test base URL")
    args.add_argument("--brain", required=True, help="CIVIS test base URL")
    args.add_argument("--case", action="append", choices=CASES)
    args.add_argument("--compound-building", help="Twin building ID to ignite after a native flood report")
    args.add_argument("--deadline", type=float, default=75, help="Real seconds per native case")
    opts = args.parse_args()
    with (httpx.Client(base_url=opts.twin, headers={"X-Operator-Key": os.environ["TWIN_OPERATOR_KEY"]}) as twin,
          httpx.Client(base_url=opts.brain, headers={"Authorization": f"Bearer {os.environ['BRAIN_SCENARIO_KEY']}"}) as brain):
        cases = opts.case or (() if opts.compound_building else CASES)
        for case in cases:
            print(json.dumps(run(twin, brain, case, CASES[case], opts.deadline)), flush=True)
        if opts.compound_building:
            print(json.dumps(compound(twin, brain, opts.compound_building, opts.deadline)), flush=True)


if __name__ == "__main__":
    main()
