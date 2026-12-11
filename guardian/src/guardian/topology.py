"""What the Guardian knows of the city's layout, from the Twin's GET /topology: zones, facilities (stations
and pumps with their actuator ids) and sensors. Cached in GUARDIAN_STATE_DIR so a Guardian that starts while
the Twin is down still knows the sensors. Flow meters are not in the topology: each `wl-dip-u-v` implies
`flow-dip-u-v` in the same zone (the Twin derives one reading from the other).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from guardian.registry import Registry


@dataclass
class Topology:
    loaded: bool = False
    source: str = "none"                                    # twin | cache | none
    zones: set[str] = field(default_factory=set)
    sensors: dict[str, dict[str, str]] = field(default_factory=dict)   # id -> {type (registry name), zone_id}
    stations: dict[str, dict[str, Any]] = field(default_factory=dict)  # actuator id -> facility
    pumps: dict[str, dict[str, Any]] = field(default_factory=dict)     # pump id -> facility
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_twin(cls, raw: dict[str, Any], registry: Registry, source: str = "twin") -> "Topology":
        topo = cls(loaded=True, source=source, raw=raw)
        topo.zones = {z["id"] for z in raw.get("zones", []) if isinstance(z, dict) and "id" in z}
        for s in raw.get("sensors", []):
            kind = registry.from_topology_type(str(s.get("type")))
            if kind is None:
                continue
            topo.sensors[s["id"]] = {"type": kind, "zone_id": s.get("zone_id", "")}
            if kind == "water_level" and str(s["id"]).startswith("wl-"):
                topo.sensors["flow-" + s["id"].removeprefix("wl-")] = {"type": "flow_meter", "zone_id": s.get("zone_id", "")}
        for f in raw.get("facilities", []):
            if f.get("type") == "drainage_pump":
                topo.pumps[f["id"]] = f
            elif f.get("actuator_id"):
                topo.stations[f["actuator_id"]] = f
        return topo

    def station_actuator(self, station: str | None) -> str | None:
        """`hospital` or `dispatch-hospital` -> `dispatch-hospital`; None when it names no station."""
        if not station:
            return None
        if station in self.stations or station.startswith("dispatch-"):
            return station
        for actuator_id, f in self.stations.items():
            if f.get("id") == station:
                return actuator_id
        return "dispatch-" + station.replace("_", "-")

    def level_sensor_for_pump(self, pump_id: str | None) -> str | None:
        if not pump_id:
            return None
        return "wl-dip-" + pump_id.removeprefix("pump-") if pump_id.startswith("pump-") else None


def save_cache(state_dir: str, raw: dict[str, Any]) -> None:
    if not state_dir:
        return
    path = Path(state_dir) / "topology.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(raw), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def load_cache(state_dir: str) -> dict[str, Any] | None:
    if not state_dir:
        return None
    try:
        return json.loads((Path(state_dir) / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
