"""Stage 9, scoring. trust_score = clamp(1 - sum of penalties); any hard finding forces `untrusted` (and a
score of at most 0.2 so the number agrees). `trusted` iff the score reaches GUARDIAN_TRUST_THRESHOLD and
nothing is hard. Reasons are the findings in plain words, `<code>: <message>`.
"""
from __future__ import annotations

from guardian.detect import Finding


def score(findings: list[Finding], threshold: float) -> tuple[str, float, list[str]]:
    hard = any(f.hard for f in findings)
    value = max(0.0, min(1.0, 1.0 - sum(f.penalty for f in findings)))
    if hard:
        value = min(value, 0.2)
    status = "trusted" if not hard and value >= threshold else "untrusted"
    reasons = [f.reason() for f in findings]
    if status == "untrusted" and not hard:
        reasons.append(f"low_trust: score {value:.2f} below the threshold {threshold}")
    return status, round(value, 3), reasons
