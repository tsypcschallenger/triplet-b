"""Evidence-based planning for the simulated city. This graph has no actuator clients."""

from datetime import datetime
from hashlib import sha256
from time import perf_counter
from typing import TypedDict

from jsonschema import Draft202012Validator, SchemaError
from langgraph.graph import END, START, StateGraph

POLICY_VERSION = "triplet-b-operations-v1"
GOALS = {
    "casualty_response": "Check and assist a reported casualty",
    "collision_control": "Keep access open for crews and manage the collision scene",
    "fire_response": "Contain the reported fire and watch for spread",
    "flood_rescue": "Reach reported trapped people and assess drainage",
    "road_obstruction": "Determine whether the stopped vehicle needs a response",
    "uncertain": "Collect a second observation before selecting a response",
}
OBJECTIVES = {
    "casualty_response": ("ambulance",),
    "collision_control": ("police", "barrier"),
    "fire_response": ("fire",),
    "flood_rescue": ("fire", "police", "pump"),
    "road_obstruction": (),
    "uncertain": (),
}
PRIORITY = {"flood_rescue": 0, "casualty_response": 0, "fire_response": 1, "collision_control": 2,
            "road_obstruction": 3, "uncertain": 4}
ROUTING_SOURCES = {"collision_camera", "building_fire"}
UNIT_STEPS = {"en_route", "on_scene", "returning"}
BLOCKER = "GUARDIAN_EXACT_APPROVAL_UNAVAILABLE"
OBJECTIVE_EVIDENCE = {
    "casualty_response": ("medical", "collision_camera"), "collision_control": ("crash", "collision_camera"),
    "fire_response": ("fire", "building_fire"), "flood_rescue": ("flood", None),
}
RESPONSE_REASONS = {
    "NOT_ADVERTISED": "The Twin does not offer this action to CIVIS.",
    "INCIDENT_ALREADY_CLEARED": "The Twin reports this incident is cleared or closed.",
    "RESPONSE_ALREADY_OBSERVED": "Twin feedback already shows this response.",
    "NO_DISCOVERED_STATION": "No compatible station was advertised.",
    "RESOURCE_STATUS_UNAVAILABLE": "A current unit snapshot for this run is unavailable.",
    "RESOURCE_PRIORITIZED_ELSEWHERE": "A higher ranked response already uses this unit in the provisional plan.",
    "RESOURCE_UNAVAILABLE": "No unassigned idle unit at a compatible station appears in the Twin snapshot.",
    "ROAD_IMPACT_UNCONFIRMED": "A same-zone collision camera observation is required before considering closure.",
    "DRAINAGE_TARGET_UNCONFIRMED": "A single advertised pump must match the reported location and current water evidence.",
    "TWIN_PARAMETER_MISMATCH": "The proposed parameters failed the Twin's advertised schema.",
    "TWIN_SCHEMA_INVALID": "The advertised parameter schema could not be validated.",
    "TWIN_SCHEMA_UNAVAILABLE": "The Twin's parameter schema is unavailable.",
    "PROVISIONAL_RESOURCE_MATCH": "The current Twin data supports this provisional response option.",
}


class OperationsState(TypedDict, total=False):
    now: datetime
    reports: list[dict]
    topology: dict
    offered: dict
    catalog: dict
    units: list[dict] | None
    feedback: dict
    areas: list[dict]
    assessments: list[dict]
    drafts: list[dict]
    decisions: list[dict]
    debug_trace: list[dict]


def _refs(rows):
    return sorted({row["reading_id"] for row in rows})


def _rule(code, text, rows=()):
    return {"code": code, "reason": text, "reading_ids": _refs(rows)}


def _assess(incident, zone_ids, now):
    fresh = [r for r in incident["reports"] if r.get("timestamp") is None
             or -2 <= (now - datetime.fromisoformat(r["timestamp"])).total_seconds() <= 30]
    if not fresh:
        if incident.get("unit_updates") and -2 <= (now - datetime.fromisoformat(incident["observed_at"])).total_seconds() <= 30:
            return {"incident": incident, "zone": None, "goals": [], "support": [], "exclusions": [],
                    "findings": [_rule("PROGRESS_ONLY", "Recent unit progress remains visible. The original reports have expired.")]}
        return None
    physical = [r for r in fresh if r["source"] in ROUTING_SOURCES]
    zones = {r["zone_id"] for r in (physical or fresh)}
    zone = next(iter(zones)) if len(zones) == 1 and zones <= zone_ids else None
    eligible = [r for r in fresh if r["zone_id"] == zone]
    findings, exclusions, goals = [], [], []
    if not zone:
        findings.append(_rule("LOCATION_UNRESOLVED", "Reports do not establish one known response zone.", fresh))
    for report in fresh:
        if zone and report not in eligible:
            exclusions.append(_rule("DIVERGENT_ZONE", "The source reports a different zone from the selected observations.", [report]))
    calls = [r for r in eligible if r["source"] == "emergency_call"]
    kinds = {r["category"] for r in calls}
    fires = [r for r in eligible if r["source"] == "building_fire"]
    collisions = [r for r in eligible if r["source"] == "collision_camera"]
    stopped = [r for r in eligible if r["source"] == "stopped_camera"]
    if fires and collisions:
        findings.append(_rule("OVERLAPPING_PHYSICAL_REPORTS", "Fire and collision share a reported incident. Their relationship is unresolved.", [*fires, *collisions]))
    elif fires:
        goals.append("fire_response")
        findings.append(_rule("SMOKE_SOURCE", "A building sensor reports smoke at the incident.", fires))
    elif collisions:
        findings.append(_rule("CAMERA_COLLISION", "A camera reports a collision. The reports do not establish the collision subtype or injury severity.", collisions))
        medical = [r for r in calls if r["category"] == "medical"]
        if medical:
            goals.append("casualty_response")
            findings.append(_rule("CASUALTY_REPORTED", "A medical witness report shares the camera's incident and zone.", medical))
        if not medical or "crash" in kinds:
            goals.append("collision_control")
    elif len(kinds) == 1:
        category = next(iter(kinds))
        goals.append({"medical": "casualty_response", "crash": "collision_control",
                      "fire": "fire_response", "flood": "flood_rescue"}[category])
        independent = len({r.get("source_instance", r["sensor_id"]) for r in calls})
        text = "Independent witness sources agree on the reported category." if independent >= 2 else "Only one independent witness source supports the category."
        findings.append(_rule("WITNESS_CORROBORATED" if independent >= 2 else "WITNESS_ONLY", text, calls))
    elif stopped and not kinds:
        goals.append("road_obstruction")
        findings.append(_rule("STOPPED_VEHICLE", "A stopped vehicle was reported. There is no collision or casualty evidence.", stopped))
    elif len(kinds) > 1:
        findings.append(_rule("CONFLICTING_WITNESSES", "Witnesses disagree on the incident type. A same-zone sensor report could resolve the conflict.", calls))
    if not goals:
        goals = ["uncertain"]
    supporting_categories = {OBJECTIVE_EVIDENCE[g][0] for g in goals if g in OBJECTIVE_EVIDENCE}
    supporting_sources = {OBJECTIVE_EVIDENCE[g][1] for g in goals if g in OBJECTIVE_EVIDENCE}
    if "road_obstruction" in goals:
        supporting_sources.add("stopped_camera")
    support = [r for r in eligible if r["source"] in supporting_sources or r["category"] in supporting_categories]
    for report in calls:
        if report not in support:
            exclusions.append(_rule("CATEGORY_UNCORROBORATED", "The witness category could not support this response.", [report]))
    return {"incident": incident, "zone": zone, "goals": goals, "support": support,
            "findings": findings, "exclusions": exclusions}


def assess(state: OperationsState):
    zones = {z["id"] for z in state["topology"].get("zones", [])}
    return {"assessments": [result for incident in state["reports"]
                            if (result := _assess(incident, zones, state["now"])) is not None]}


def draft(state: OperationsState):
    answer = []
    for assessment in state["assessments"]:
        incident, zone = assessment["incident"], assessment["zone"]
        corroboration_penalty = 3 if any(r["code"] == "WITNESS_ONLY" for r in assessment["findings"]) else 0
        used = set()
        for goal in assessment["goals"]:
            for response in OBJECTIVES[goal]:
                if response in used:
                    continue
                used.add(response)
                params = {"incident_id": incident["incident_id"]}
                unit_type, actuator = None, None
                if response == "barrier":
                    action = "set_barrier_state"
                    params["state"] = "closed"
                    actuator = f"set-barrier-state-{zone}"
                elif response == "pump":
                    action = "set_pump_state"
                    params["state"] = "on"
                    actuator = f"set-pump-state-{zone}"
                else:
                    action, unit_type = "dispatch_unit", response
                    params.update(unit_type=unit_type, zone_id=zone)
                answer.append({"assessment": assessment, "objective": goal, "response": response,
                               "action": action, "params": params, "unit_type": unit_type,
                               "actuator": actuator, "priority": PRIORITY[goal] + corroboration_penalty})
    return {"drafts": answer}


def _choose_station(item, state, used):
    facilities = [x for x in state["topology"].get("facilities", []) if x.get("unit_type") == item["unit_type"]]
    if not facilities:
        return None, None, "NO_DISCOVERED_STATION"
    current = state["units"]
    zone = item["params"]["zone_id"]
    adjacent = {end for start, end in state["topology"].get("adjacency", []) if start == zone}
    adjacent.update(start for start, end in state["topology"].get("adjacency", []) if end == zone)

    def rank(facility):
        station_zone = facility.get("zone_id")
        return (0 if station_zone == zone else 1 if station_zone in adjacent else 2, facility["id"])
    if current is None:
        return (min(facilities, key=rank)["actuator_id"] if len(facilities) == 1 else None,
                None, "RESOURCE_STATUS_UNAVAILABLE")
    rows = {unit["unit_id"]: unit for unit in current if unit.get("unit_type") == item["unit_type"]}
    available = [(facility, unit_id) for facility in facilities for unit_id, unit in rows.items()
                 if unit.get("station_id") == facility["id"] and unit.get("status") == "idle"
                 and not unit.get("incident_id")]
    free = [(facility, unit) for facility, unit in available if unit not in used]
    if not free:
        if available:
            return None, available[0][1], "RESOURCE_PRIORITIZED_ELSEWHERE"
        return None, None, "RESOURCE_UNAVAILABLE"
    facility, unit_id = min(free, key=lambda pair: (rank(pair[0]), pair[1]))
    return facility["actuator_id"], unit_id, None


def _refine(item, state, used):
    action = item["action"]
    assessment = item["assessment"]
    incident = assessment["incident"]
    response = item["response"]
    notes = []
    unit = None
    actuator = item["actuator"]
    params = item["params"]
    category, sensor_source = OBJECTIVE_EVIDENCE[item["objective"]]
    reading_ids = _refs([row for row in assessment["support"]
                         if row["source"] == sensor_source or row["category"] == category])
    feedback = state["feedback"].get(incident["incident_id"], {})
    if action not in state["offered"]:
        notes.append("NOT_ADVERTISED")
    elif feedback.get("phase") in {"closed", "cleared"}:
        notes.append("INCIDENT_ALREADY_CLEARED")
    elif response == "barrier" and feedback.get("road_closed") is True:
        notes.append("RESPONSE_ALREADY_OBSERVED")
    elif item["unit_type"]:
        units_reported = incident.get("unit_updates", {}).values()
        if any(u.get("unit_type") == item["unit_type"] and u.get("state") in UNIT_STEPS for u in units_reported):
            notes.append("RESPONSE_ALREADY_OBSERVED")
        else:
            actuator, unit, resource_note = _choose_station(item, state, used)
            if resource_note:
                notes.append(resource_note)
    elif response == "barrier" and not any(r["source"] == "collision_camera" for r in assessment["support"]):
        notes.append("ROAD_IMPACT_UNCONFIRMED")
    elif response == "pump":
        drainage = _resolve_drainage(assessment, state)
        if drainage is not None:
            pump, observed = drainage
            actuator, params = pump["actuator_id"], {"pump_id": pump["id"], "state": "on"}
            reading_ids = sorted(set(reading_ids) | set(observed))
        else:
            notes.append("DRAINAGE_TARGET_UNCONFIRMED")
    schema = state["catalog"].get(action)
    if schema is not None:
        try:
            Draft202012Validator.check_schema(schema)
            if not Draft202012Validator(schema).is_valid(params):
                notes.append("TWIN_PARAMETER_MISMATCH")
        except SchemaError:
            notes.append("TWIN_SCHEMA_INVALID")
    elif action in state["offered"]:
        notes.append("TWIN_SCHEMA_UNAVAILABLE")
    if unit and not notes:
        used[unit] = incident["decision_id"]
    codes = notes or ["PROVISIONAL_RESOURCE_MATCH"]
    return {"action": action, "actuator_id": actuator, "params": params, "objective": item["objective"],
            "status": "deferred" if notes else "candidate_only", "reading_ids": reading_ids,
            "reason_codes": codes, "reasons": [RESPONSE_REASONS[code] for code in codes], "resource_id": unit,
            "queue_priority": item["priority"],
            "competing_decision_id": used.get(unit) if "RESOURCE_PRIORITIZED_ELSEWHERE" in notes else None}


def _resolve_drainage(assessment, state):
    facilities = [f for f in state["topology"].get("facilities", []) if f.get("type") == "drainage_pump"]
    bounds_by_zone = {z["id"]: z.get("bounds_m") for z in state["topology"].get("zones", [])}
    locations = [r["location"] for r in assessment["support"] if r.get("location")]
    if locations:
        matched = []
        for location in locations:
            within = [f for f in facilities if _within_bounds(location, bounds_by_zone.get(f.get("zone_id")))]
            if len(within) != 1:
                return None
            matched.append(within[0])
        if len({f["id"] for f in matched}) != 1:
            return None
        facilities = [matched[0]]
    else:
        facilities = [f for f in facilities if assessment["zone"] in (f.get("zone_id"), f.get("flood_zone_id"))]
    if len(facilities) != 1:
        return None
    pump = facilities[0]
    observations = [a for a in state["areas"] if a.get("pump_id") == pump["id"] and a.get("pump_on") is False
                    and a["condition"] in {"water_rising", "water_on_road"}]
    return (pump, {ref for observation in observations for ref in observation["reading_ids"]}) if observations else None


def _within_bounds(location, bounds):
    if not isinstance(bounds, dict) or any(type(bounds.get(k)) not in (int, float)
                                          for k in ("x_min", "x_max", "y_min", "y_max")):
        return False
    return bounds["x_min"] <= location["x"] <= bounds["x_max"] and bounds["y_min"] <= location["y"] <= bounds["y_max"]


def evaluate(state: OperationsState):
    ranked = sorted(state["drafts"], key=lambda item: (item["priority"],
                    item["assessment"]["incident"]["first_observed_at"], item["assessment"]["incident"]["decision_id"]))
    used = {}
    responses: dict[str, list[dict]] = {}
    for proposal in ranked:
        decision_id = proposal["assessment"]["incident"]["decision_id"]
        responses.setdefault(decision_id, []).append(_refine(proposal, state, used))
    decisions = []
    for item in state["assessments"]:
        inc = item["incident"]
        plan = responses.get(inc["decision_id"], [])
        evidence = [dict(row) for row in item["support"]]
        current = state["feedback"].get(inc["incident_id"], {}).get("phase")
        feedback = current if isinstance(current, str) else None
        progress = {u["state"] for u in inc.get("unit_updates", {}).values()}
        lifecycle = ("closed_in_twin" if feedback == "closed" else "returning" if progress == {"returning"}
                     else "on_scene" if "on_scene" in progress else "en_route" if "en_route" in progress
                     else "reports_under_assessment")
        absent = [{"code": "NO_CORRELATED_GUARDIAN_VERDICT", "condition": "A verified Guardian verdict for each selected reading."},
                  {"code": BLOCKER, "condition": "An approval the Twin validates for this exact command, evidence and run."}]
        if not item["zone"]:
            absent.insert(0, {"code": "LOCATION_UNRESOLVED", "condition": "Reports resolving to one known response zone."})
        elif item["goals"] == ["uncertain"]:
            absent.insert(0, {"code": "INCIDENT_UNRESOLVED", "condition": "A matching camera, sensor or independent witness report."})
        decision = {**inc, "responses": plan, "assessment": {
            "policy_version": POLICY_VERSION, "location": item["zone"],
            "objectives": [{"id": goal, "goal": GOALS[goal]} for goal in item["goals"]],
            "evidence": evidence, "findings": item["findings"], "excluded": item["exclusions"],
            "conditions_for_reconsideration": absent, "twin_reported_phase": feedback,
            "lifecycle": lifecycle,
            "evidence_status": "awaiting_guardian", "execution_status": "blocked",
        }}
        decisions.append(decision)
    return {"decisions": decisions}


def _measured_node(name, fn, output_key):
    def execute(state):
        if "debug_trace" not in state:
            return fn(state)
        started = perf_counter()
        result = fn(state)
        elapsed = (perf_counter() - started) * 1000
        return {**result, "debug_trace": [*state["debug_trace"], {
            "node": name, "duration_ms": round(elapsed, 3),
            "output_count": len(result.get(output_key, [])),
        }]}
    return execute


def compile_operations():
    graph = StateGraph(OperationsState)
    graph.add_node("assess_evidence", _measured_node("assess_evidence", assess, "assessments"))
    graph.add_node("draft_responses", _measured_node("draft_responses", draft, "drafts"))
    graph.add_node("resolve_resources_and_explain", _measured_node("resolve_resources_and_explain", evaluate, "decisions"))
    graph.add_edge(START, "assess_evidence")
    graph.add_conditional_edges("assess_evidence", lambda s: bool(s["assessments"]),
                                {True: "draft_responses", False: END})
    graph.add_edge("draft_responses", "resolve_resources_and_explain")
    graph.add_edge("resolve_resources_and_explain", END)
    return graph.compile()


def area_assessments(history, now):
    """Explain measured trends and keep area observations separate from incidents."""
    result = []
    groups = {"level_m": ("water_rising", "water_falling"), "pm25_ugm3": ("pm25_rising", "pm25_falling"),
              "congestion_score": ("congestion_rising", "congestion_falling")}
    for (sensor, metric), recent in history.items():
        if metric == "road_depth_m" and recent:
            row = recent[-1]
            if row["value"] > 0 and -2 <= (now - datetime.fromisoformat(row["timestamp"])).total_seconds() <= 30:
                result.append({"sensor_id": sensor, "zone_id": row["zone_id"], "condition": "water_on_road",
                               "metric": metric, "unit": row["unit"], "value": row["value"],
                               "pump_id": row.get("pump_id"), "pump_on": row.get("pump_on"),
                               "evidence_status": "awaiting_guardian", "reading_ids": _refs([row])})
        if metric not in groups:
            continue
        current = [r for r in recent if -2 <= (now - datetime.fromisoformat(r["timestamp"])).total_seconds() <= 30]
        if len(current) < 3:
            continue
        previous, middle, last = current[-3:]
        up = previous["value"] < middle["value"] < last["value"]
        down = previous["value"] > middle["value"] > last["value"]
        if not (up or down):
            continue
        elapsed = (datetime.fromisoformat(last["timestamp"]) - datetime.fromisoformat(previous["timestamp"])).total_seconds()
        if elapsed <= 0:
            continue
        condition = groups[metric][int(down)]
        references = _refs([previous, middle, last])
        rain = None
        if metric == "level_m" and sensor.startswith("wl-"):
            rain_samples = history.get(("rain-" + sensor[3:], "mm_per_hr"), [])
            if rain_samples:
                sample = rain_samples[-1]
                delta_t = abs((datetime.fromisoformat(last["timestamp"]) - datetime.fromisoformat(sample["timestamp"])).total_seconds())
                if delta_t <= 10:
                    rain = {"value": sample["value"], "unit": sample["unit"], "reading_id": sample["reading_id"]}
        result.append({"sensor_id": sensor, "zone_id": last["zone_id"], "condition": condition,
                       "assessment_id": sha256(f"{last['reading_id']}:{condition}".encode()).hexdigest()[:24],
                       "metric": metric, "unit": last["unit"], "delta": round(last["value"] - previous["value"], 6),
                       "elapsed_seconds": round(elapsed, 3), "pump_id": last.get("pump_id"),
                       "pump_on": last.get("pump_on"), "rain_context": rain,
                       "evidence_status": "awaiting_guardian", "reading_ids": references})
    return sorted(result, key=lambda row: (row["condition"], row["sensor_id"]))
