"""The threat level, GREEN / AMBER / RED, over a sliding window: the share of untrusted verdicts, how many
sensors are contained, how many attack signatures (hard findings on signed readings, bad signatures) and denied
City Brain calls were seen. A change is a `system` event. Under RED the audit tightens through configuration
(red_* rules), read by audit/brain_calls.py; nothing else branches on the level.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Callable


class Threat:
    def __init__(self, rules: dict[str, Any], on_change: Callable[[str, str, dict[str, Any]], None]) -> None:
        self.rules, self.on_change = rules, on_change
        self.level = "GREEN"
        self.verdicts: deque[tuple[float, bool]] = deque(maxlen=20000)
        self.signatures: deque[tuple[float, str]] = deque(maxlen=5000)
        self.denied: deque[float] = deque(maxlen=5000)
        self.contained = 0
        self.last: dict[str, Any] = {}

    def note_verdict(self, now: float, untrusted: bool, signature: str | None) -> None:
        self.verdicts.append((now, untrusted))
        if signature:
            self.signatures.append((now, signature))

    def note_denied(self, now: float) -> None:
        self.denied.append(now)

    def evaluate(self, now: float, contained: int) -> str:
        w = self.rules["threat_window_s"]
        for q in (self.verdicts, self.signatures):     # time-ordered: drop what left the window, keep the scan short
            while q and now - q[0][0] > w:
                q.popleft()
        while self.denied and now - self.denied[0] > w:
            self.denied.popleft()
        recent = [u for t, u in self.verdicts if now - t <= w]
        ratio = sum(recent) / len(recent) if recent else 0.0
        sigs = sorted({s for t, s in self.signatures if now - t <= w})
        n_sigs = sum(1 for t, _ in self.signatures if now - t <= w)
        denied = sum(1 for t in self.denied if now - t <= w)
        if (ratio >= self.rules["red_untrusted_ratio"] or contained >= self.rules["red_contained"]
                or n_sigs >= self.rules["red_signatures"] or denied >= self.rules["red_denied_calls"]):
            level = "RED"
        elif ratio >= self.rules["amber_untrusted_ratio"] or contained >= 1 or n_sigs >= 1 or denied >= 1:
            level = "AMBER"
        else:
            level = "GREEN"
        self.last = {"level": level, "untrusted_ratio": round(ratio, 3), "verdicts_in_window": len(recent),
                     "contained": contained, "signatures": sigs, "signature_count": n_sigs, "denied_calls": denied,
                     "window_s": w}
        if level != self.level:
            old, self.level = self.level, level
            self.on_change(old, level, self.last)
        return level
