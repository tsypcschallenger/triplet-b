"""Traffic cameras: one at every signalised junction, looking down its streets.

A camera sees vehicles within CAMERA_RANGE_M with a clear line of sight (witnesses.Corridors).
Every tick it updates:
  - traffic counts (vehicles in view, mean speed) for the periodic traffic_camera reading;
  - congestion, 0 to 1: per street segment in view, how full it is (vehicles over the number its lanes hold
    in view, one per VEHICLE_SPACING_M) times how slow (1 minus the mean speed over the segment's free-flow
    speed); the camera reports its worst segment. Slowness alone does not work at a signalised junction: a
    lone car there is nearly always braking, waiting or pulling away, so an empty road would read as a jam;
  - anomalies, each flagged after a detection delay and then kept until it clears:
      collision        a crashed vehicle (DETECT_COLLISION_S after it stopped)
      stopped_vehicle  a vehicle on the road (not parked) standing still for STOPPED_S,
                       e.g. stuck in a queue behind a wreck. Not raised at a red light:
                       a car waiting for its signal is normal.
An anomaly's `since_t` is when the camera flagged it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from twin.engine.witnesses import Corridors

CAMERA_RANGE_M = 45.0
VEHICLE_SPACING_M = 7.5   # a car's length plus the gap in a standing queue: a full lane holds one per 7.5 m
DETECT_COLLISION_S = 2.0
STOPPED_S = 30.0


@dataclass
class Camera:
    id: str
    node: int
    x: float
    y: float
    vehicle_count: int = 0
    avg_speed_ms: float = 0.0
    congestion: float = 0.0
    anomalies: dict[str, dict] = field(default_factory=dict)  # vehicle id -> anomaly


def build_cameras(graph, light_nodes) -> list[Camera]:
    return [Camera(id=f"cam-n{n}", node=n, x=graph.nodes[n]["x"], y=graph.nodes[n]["y"]) for n in sorted(light_nodes)]


def segment_capacity(lanes: int, length_m: float) -> float:
    """How many vehicles the part of a segment a camera sees holds when it is full."""
    return max(1, lanes) * max(min(length_m, CAMERA_RANGE_M), VEHICLE_SPACING_M) / VEHICLE_SPACING_M


def congestion(vehicles: list[dict]) -> float:
    """The congestion of what a camera sees, 0 to 1: per segment ("edge"), its occupancy (vehicles over "capacity")
    times its slowness (1 - mean speed / "free_flow_ms"), and the worst segment of them."""
    by_segment: dict[tuple, list[dict]] = {}
    for v in vehicles:
        by_segment.setdefault(v["edge"], []).append(v)
    worst = 0.0
    for on_it in by_segment.values():
        occupancy = min(1.0, len(on_it) / on_it[0]["capacity"])
        mean_speed = sum(v["speed"] for v in on_it) / len(on_it)
        slowness = max(0.0, min(1.0, 1.0 - mean_speed / max(on_it[0]["free_flow_ms"], 0.1)))
        worst = max(worst, occupancy * slowness)
    return worst


def update(cameras: list[Camera], corridors: Corridors, vehicles: list[dict], t: float) -> list[dict]:
    """`vehicles`: dicts with id, x, y, speed, status, stopped_since (t or None), at_red (bool), and for congestion: edge (u, v),
    free_flow_ms (the speed of a lone car on that edge) and capacity (segment_capacity of that edge).
    Returns the anomalies raised this tick (for the timeline)."""
    raised = []
    for cam in cameras:
        seen = [v for v in vehicles
                if math.hypot(v["x"] - cam.x, v["y"] - cam.y) <= CAMERA_RANGE_M
                and corridors.line_of_sight(cam.x, cam.y, v["x"], v["y"])]
        moving = [v for v in seen if v["status"] not in ("parked",)]
        cam.vehicle_count = len(moving)
        cam.avg_speed_ms = sum(v["speed"] for v in moving) / len(moving) if moving else 0.0
        cam.congestion = congestion(moving)
        current = {}
        for v in moving:
            if v["stopped_since"] is None:
                continue
            still = t - v["stopped_since"]
            if v["status"] == "crashed" and still >= DETECT_COLLISION_S:
                kind, confidence = "collision", 0.9
            elif v["status"] != "crashed" and not v["at_red"] and still >= STOPPED_S:
                kind, confidence = "stopped_vehicle", 0.7
            else:
                continue
            old = cam.anomalies.get(v["id"])
            if old and old["anomaly_type"] == kind:
                current[v["id"]] = old
                continue
            anomaly = {"anomaly_id": f"{cam.id}-{v['id']}-{kind}", "anomaly_type": kind, "confidence": confidence,
                       "vehicle_id": v["id"], "x": round(v["x"], 1), "y": round(v["y"], 1), "since_t": round(t, 2)}
            current[v["id"]] = anomaly
            raised.append({"camera_id": cam.id, **anomaly})
        cam.anomalies = current
    return raised
