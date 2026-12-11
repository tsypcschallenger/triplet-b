"""The sensor registry (config/registry.json): which types exist, the exact `value` fields of each, their
ranges, cadence and id patterns. Data, not code: adding a type is a JSON change.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SensorType:
    name: str
    fields: dict[str, dict[str, Any]]
    cadence_s: float | None
    periodic: bool
    fixed_zone: bool
    id_patterns: tuple[re.Pattern[str], ...]
    exclude_patterns: tuple[re.Pattern[str], ...] = ()
    min_interval_s: float | None = None
    topology_type: str | None = None
    derived_from: str | None = None
    dynamic_ids: bool = False
    cadence_exempt: dict[str, Any] = field(default_factory=dict)

    def matches(self, sensor_id: str) -> bool:
        return any(p.search(sensor_id) for p in self.id_patterns) and not any(p.search(sensor_id) for p in self.exclude_patterns)


@dataclass
class Registry:
    contract_version: str
    types: dict[str, SensorType] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> "Registry":
        raw = json.loads(path.read_text(encoding="utf-8"))
        types = {}
        for name, spec in raw["types"].items():
            types[name] = SensorType(
                name=name, fields=spec["fields"], cadence_s=spec.get("cadence_s"), periodic=bool(spec.get("periodic")),
                fixed_zone=bool(spec.get("fixed_zone")), id_patterns=tuple(re.compile(p) for p in spec["id_patterns"]),
                exclude_patterns=tuple(re.compile(p) for p in spec.get("exclude_patterns", [])),
                min_interval_s=spec.get("min_interval_s"), topology_type=spec.get("topology_type"),
                derived_from=spec.get("derived_from"), dynamic_ids=bool(spec.get("dynamic_ids")),
                cadence_exempt=dict(spec.get("cadence_exempt") or {}))
        return cls(contract_version=raw["contract_version"], types=types)

    def get(self, sensor_type: str) -> SensorType | None:
        return self.types.get(sensor_type)

    def type_for_id(self, sensor_id: str) -> SensorType | None:
        return next((t for t in self.types.values() if t.matches(sensor_id)), None)

    def from_topology_type(self, twin_type: str) -> str | None:
        """The registry name of a type as GET /topology spells it (the Twin says `rainfall` for rain_gauge)."""
        for t in self.types.values():
            if twin_type in (t.name, t.topology_type):
                return t.name
        return None

    def periodic_types(self) -> set[str]:
        return {t.name for t in self.types.values() if t.periodic}
