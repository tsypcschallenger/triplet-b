"""A city's citizen profile: what its residents say about traffic, as aggregates, with a labelled fallback.

The file `<city dir>/<slug>/profiles.json` is written offline by `tools/profiles/build_profiles.py` (YouTube comments,
labelled by Groq). It holds counts and a few AI-written sample messages, never a comment, a name or a link to either.
The Twin validates it on load and does the arithmetic (risk, role counts); the browser only draws the result.

The risk ranges are ASSUMPTIONS, not sourced figures. The rule can only err low: with fewer than MIN_STANCE_COMMENTS
comments that take a side there is no nudge, otherwise the evidence is the lower end of a 95% Wilson interval, and the
result never exceeds the top of the range. They are shown as an estimate; the engine does not use them yet.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from twin.citygen import package

FORMAT_VERSION = 1
PROFILE_FILE = "profiles.json"
MIN_STANCE_COMMENTS = 30
MAX_MESSAGE_CHARS = 200
STANCES = ("violation_common", "violation_rare", "neutral", "unclear")
RANGES = {                              # name: (LOW, HIGH), the share of road users
    "car_crash_risk": (0.01, 0.05),     # cars that run red lights or do not wait at junctions
    "ped_hit_risk": (0.02, 0.06),       # cars that do not yield, walkers who ignore signals
}
# Roles come from an age mix assumed for the city, not from the comments: they say nothing about who wrote them.
ROLE_PRIORS = (("School age", 0.22), ("Young adults", 0.15), ("Working age", 0.55), ("Retired", 0.08))

_TOP = {"format", "kind", "built_at", "source", "stances", "messages"}
_SOURCE = {"label", "videos", "comments_read", "about_traffic"}
_MESSAGE = {"text", "topic", "language"}


class ProfileError(ValueError):
    """A profile file that is not the aggregates-only format."""


def wilson_lower(successes: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = successes / n
    d = 1 + z * z / n
    centre = p + z * z / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - margin) / d)


def risk_parameters(common: int, rare: int) -> dict:
    n = common + rare
    evidence = wilson_lower(common, n)
    enough = n >= MIN_STANCE_COMMENTS
    return {
        "stance_comments": n, "common": common, "rare": rare,
        "raw_share": round(common / n, 3) if n else None,
        "evidence_lower_bound": round(evidence, 3), "nudge_applied": enough,
        "ranges": {k: list(v) for k, v in RANGES.items()},
        "risks": {k: round(lo + (hi - lo) * evidence, 4) if enough else lo for k, (lo, hi) in RANGES.items()},
    }


def validate(data: dict) -> dict:
    """Refuse anything that could hold a comment or a name: unknown keys, long messages, another version."""
    if not isinstance(data, dict) or data.get("format") != FORMAT_VERSION:
        raise ProfileError(f"not a profile of format {FORMAT_VERSION}")
    extra = set(data) - _TOP
    if extra:
        raise ProfileError(f"unexpected keys: {sorted(extra)}")
    if data.get("kind") != "youtube_groq":
        raise ProfileError("kind must be youtube_groq")
    if set(data.get("source", {})) - _SOURCE:
        raise ProfileError("unexpected keys in source")
    stances = data.get("stances", {})
    if set(stances) - set(STANCES) or not all(isinstance(v, int) and v >= 0 for v in stances.values()):
        raise ProfileError("stances must be counts")
    for m in data.get("messages", []):
        if set(m) - _MESSAGE or not isinstance(m.get("text"), str) or len(m["text"]) > MAX_MESSAGE_CHARS:
            raise ProfileError("a message is a short text with a topic and a language, nothing else")
    return data


def _roles(residents: int) -> list[dict]:
    counts = [int(round(residents * share)) for _, share in ROLE_PRIORS]
    counts[2] += residents - sum(counts)             # rounding goes to the biggest group so the total is exact
    return [{"role": name, "share": share, "count": c} for (name, share), c in zip(ROLE_PRIORS, counts)]


def for_city(slug: str, root: Path | None = None) -> dict:
    """The profile of a built city: its file if valid, else the synthetic one. FileNotFoundError: no such package."""
    base = (root or package.city_dir()) / package.check_slug(slug)
    meta_path = base / package.META_FILE
    if not meta_path.is_file():
        raise FileNotFoundError(slug)
    residents = int(((json.loads(meta_path.read_text(encoding="utf-8")).get("population") or {}).get("residents")) or 0)
    roles = {"roles": _roles(residents), "roles_basis": "assumed age mix, not measured", "residents": residents}
    try:
        data = validate(json.loads((base / PROFILE_FILE).read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ProfileError):
        return {"kind": "synthetic", "built_at": None,
                "source": {"label": "assumed: synthetic profile from population and age priors, no comments read"},
                "stances": None, "risk": risk_parameters(0, 0), "messages": [], **roles}
    st = data["stances"]
    return {"kind": data["kind"], "built_at": data["built_at"], "source": data["source"], "stances": st,
            "risk": risk_parameters(st.get("violation_common", 0), st.get("violation_rare", 0)),
            "messages": [{**m, "ai_generated": True} for m in data.get("messages", [])], **roles}
