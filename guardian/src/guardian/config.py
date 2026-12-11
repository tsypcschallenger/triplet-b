"""Runtime configuration. Partner addresses and keys come from environment variables, thresholds from
config/rules.toml (each overridable by GUARDIAN_<KEY>), never from code. Defaults are dev-only and say so.

Key resolution for the Twin's signing key mirrors the Twin's own: TWIN_HMAC_SECRET, then TWIN_HMAC_KEY, then
the dev fallback, so both sides agree without extra configuration.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off", "")


def load_rules(config_dir: Path, env: dict[str, str] | None = None) -> dict[str, Any]:
    """rules.toml's [rules] table, each value overridden by GUARDIAN_<KEY> when set (same type as the default)."""
    env = os.environ if env is None else env
    with (config_dir / "rules.toml").open("rb") as fh:
        rules: dict[str, Any] = dict(tomllib.load(fh)["rules"])
    for key, default in list(rules.items()):
        raw = env.get(f"GUARDIAN_{key.upper()}")
        if raw is None or raw == "":
            continue
        if isinstance(default, bool):
            rules[key] = raw.strip().lower() not in ("0", "false", "no", "off")
        elif isinstance(default, int):
            rules[key] = int(float(raw))
        elif isinstance(default, float):
            rules[key] = float(raw)
        else:
            rules[key] = raw
    return rules


@dataclass(frozen=True)
class Settings:
    # partners
    twin_url: str = "http://twin:8001"
    brain_url: str = "http://brain:8002"
    brain_events_url: str = ""              # empty: no push to the Brain's timeline
    push_token: str = ""                    # bearer on that push (GUARDIAN_PUSH_TOKEN)
    # keys (empty api keys = that door is open: tests only)
    twin_hmac_key: str = "dev-only-hmac-key"
    guardian_hmac_key: str = "dev-only-guardian-secret"
    twin_api_key: str = "dev-only-twin-key"
    brain_api_key: str = "dev-only-brain-key"
    require_brain_key: bool = False
    twin_tools_api_key: str = ""
    ops_api_key: str = "dev-only-ops-key"
    # toggles
    strict_pump_check: bool = False
    strict_unit_check: bool = False
    auto_contain: bool = True
    # storage and logs
    log_dir: str = ""
    state_dir: str = ""
    config_dir: str = str(DEFAULT_CONFIG_DIR)
    record_file: str = ""                   # GUARDIAN_RECORD_FILE: append every received reading (tools/record_honest.py)
    # limits
    max_batch: int = 1000
    max_body_bytes: int = 4_000_000
    verdict_index_size: int = 50_000
    http_timeout_s: float = 3.0
    background: bool = True                 # liveness, reconcile, topology and push loops (off in unit tests)
    rules: dict[str, Any] = field(default_factory=dict, hash=False, compare=False)

    @classmethod
    def from_env(cls, **overrides: Any) -> "Settings":
        brain = os.environ.get("BRAIN_URL", cls.brain_url).rstrip("/")
        events = os.environ.get("GUARDIAN_BRAIN_EVENTS_URL")
        config_dir = os.environ.get("GUARDIAN_CONFIG_DIR", str(DEFAULT_CONFIG_DIR))
        values: dict[str, Any] = dict(
            twin_url=os.environ.get("TWIN_URL", cls.twin_url).rstrip("/"),
            brain_url=brain,
            brain_events_url=(f"{brain}/api/events" if brain else "") if events is None else events,
            push_token=os.environ.get("GUARDIAN_PUSH_TOKEN", ""),
            twin_hmac_key=os.environ.get("TWIN_HMAC_SECRET") or os.environ.get("TWIN_HMAC_KEY") or cls.twin_hmac_key,
            guardian_hmac_key=os.environ.get("GUARDIAN_HMAC_KEY") or cls.guardian_hmac_key,
            twin_api_key=os.environ.get("TWIN_API_KEY", cls.twin_api_key),
            brain_api_key=os.environ.get("BRAIN_API_KEY", cls.brain_api_key),
            require_brain_key=_flag("GUARDIAN_REQUIRE_BRAIN_KEY", False),
            twin_tools_api_key=os.environ.get("TWIN_TOOLS_API_KEY", ""),
            ops_api_key=os.environ.get("OPS_API_KEY", cls.ops_api_key),
            strict_pump_check=_flag("GUARDIAN_STRICT_PUMP_CHECK", False),
            strict_unit_check=_flag("GUARDIAN_STRICT_UNIT_CHECK", False),
            auto_contain=_flag("GUARDIAN_AUTO_CONTAIN", True),
            log_dir=os.environ.get("LOG_DIR", ""),
            state_dir=os.environ.get("GUARDIAN_STATE_DIR", "/data"),
            config_dir=config_dir,
            record_file=os.environ.get("GUARDIAN_RECORD_FILE", ""),
            verdict_index_size=int(os.environ.get("GUARDIAN_VERDICT_INDEX_SIZE", cls.verdict_index_size)),
            rules=load_rules(Path(config_dir)),
        )
        values.update(overrides)
        return cls(**values)

    @classmethod
    def for_tests(cls, **overrides: Any) -> "Settings":
        """Defaults with the rules file loaded and no environment read (deterministic tests)."""
        rules = load_rules(DEFAULT_CONFIG_DIR, env={})
        rules.update(overrides.pop("rule_overrides", {}))
        base: dict[str, Any] = dict(twin_url="http://twin.test", brain_url="", brain_events_url="", background=False, rules=rules)
        base.update(overrides)
        return cls(**base)

    def rule(self, key: str) -> Any:
        return self.rules[key]
