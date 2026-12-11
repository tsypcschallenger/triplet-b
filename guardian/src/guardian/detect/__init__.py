"""The detection pipeline: small pure stages, each `check(reading, ctx) -> list[Finding]`.

A stage reads the reading and a read-only `Context` (what the Guardian remembers of the city and of this
sensor) and says what is wrong, never changes state: the service applies the verdict's consequences after
scoring. A Finding's penalty lowers the trust score; `hard=True` makes the reading untrusted whatever the score.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from guardian.registry import Registry, SensorType
from guardian.topology import Topology


@dataclass(frozen=True)
class Finding:
    code: str
    message: str
    penalty: float = 0.0
    hard: bool = False

    def reason(self) -> str:
        return f"{self.code}: {self.message}"


@dataclass
class Context:
    """Everything a stage may look at. Built once per reading by the service; stages must not mutate it."""
    now: float                                    # the Guardian's clock (epoch seconds)
    rules: dict[str, Any]
    registry: Registry
    topology: Topology
    memory: Any                                   # trust.state.CityMemory
    sensor: Any = None                            # trust.state.SensorRecord or None (first time seen)
    stype: SensorType | None = None               # set by schema when the type is known
    ts: float | None = None                       # the reading's timestamp, parsed (schema)
    schema_ok: bool = False
    hmac_ok: bool = False
    strict_unit_check: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


def rule(ctx: Context, key: str) -> Any:
    return ctx.rules[key]
