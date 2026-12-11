"""Live citizen messages in free play (plan 7.4), written by a language model on the Twin's side only.

The browser never sees a key and never calls the model. Seeded and test runs use the pre-generated pool in the city's
profile; this worker is only for free play and is off unless TWIN_LIVE_MESSAGES=1 and GROQ_API_KEY are set.

  - rate limit: at most `per_minute` model calls a minute, and `daily_budget` a day (a day is 86400 s of the clock),
  - cache: the same city is not asked again for `cache_s` seconds,
  - kill switch: `kill()` stops every call at once until `revive()`,
  - only aggregates go to the model (counts and the profile's source label), never a comment or a name,
  - a failed call shows nothing: the answer is an empty list and a state, never an invented message,
  - every message it returns is labelled `ai_generated` and `live`.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-20b"
MAX_MESSAGES, MAX_CHARS = 5, 200
SHARED = ("kind", "stances", "residents", "roles_basis")


def aggregates(profile: dict) -> dict:
    """What the model may see: the profile's counts and basis, nothing else."""
    return {k: profile[k] for k in SHARED if k in profile}


class LiveMessages:
    def __init__(self, ask, enabled=False, per_minute=4, daily_budget=50, cache_s=120, clock=time.monotonic):
        self.ask, self.enabled, self.per_minute, self.daily_budget, self.cache_s, self.clock = ask, enabled, per_minute, daily_budget, cache_s, clock
        self._killed = False
        self._recent: list[float] = []
        self._day_start, self._day_calls = None, 0
        self._cache: dict[str, tuple[float, list[dict]]] = {}

    def kill(self):
        self._killed = True

    def revive(self):
        self._killed = False

    def status(self):
        return {"enabled": self.enabled, "killed": self._killed, "calls_today": self._day_calls, "daily_budget": self.daily_budget}

    def messages(self, city: str, profile: dict) -> dict:
        if not self.enabled:
            return {"messages": [], "state": "off"}
        if self._killed:
            return {"messages": [], "state": "killed"}
        now = self.clock()
        hit = self._cache.get(city)
        if hit and now - hit[0] < self.cache_s:
            return {"messages": hit[1], "state": "cached"}
        if self._day_start is None or now - self._day_start >= 86400:
            self._day_start, self._day_calls = now, 0
        if self._day_calls >= self.daily_budget:
            return {"messages": [], "state": "budget_spent"}
        self._recent = [t for t in self._recent if now - t < 60]
        if len(self._recent) >= self.per_minute:
            return {"messages": [], "state": "rate_limited"}
        self._recent.append(now)
        self._day_calls += 1
        try:
            raw = self.ask(aggregates(profile))
        except Exception:   # noqa: BLE001  whatever went wrong, the answer is the same: nothing is shown
            return {"messages": [], "state": "unavailable"}
        out = [{"text": t.strip()[:MAX_CHARS], "ai_generated": True, "live": True}
               for t in (raw or []) if isinstance(t, str) and t.strip()][:MAX_MESSAGES]
        if not out:
            return {"messages": [], "state": "unavailable"}
        self._cache[city] = (now, out)
        return {"messages": out, "state": "live"}


def groq_ask(key: str):
    """The model call: a short list of what residents of this city might post about road safety. Returns a list of texts."""
    system = ("You write short, plain social media style posts that residents of a city might make about road safety. "
              "Use only the counts you are given. Invent no names, places or statistics. Reply as JSON: {\"messages\": [..]} "
              f"with at most {MAX_MESSAGES} posts of at most {MAX_CHARS} characters.")

    def ask(summary: dict) -> list[str]:
        body = {"model": MODEL, "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(summary)}],
                "response_format": {"type": "json_object"}, "temperature": 0.8}
        req = urllib.request.Request(GROQ_URL, data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "twin-live/1"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(json.load(r)["choices"][0]["message"]["content"]).get("messages", [])
        except (urllib.error.URLError, OSError, ValueError, KeyError):
            raise RuntimeError("live message call failed") from None   # the URL, which could carry detail, is not kept
    return ask


def from_env() -> LiveMessages:
    key = os.environ.get("GROQ_API_KEY", "")
    on = os.environ.get("TWIN_LIVE_MESSAGES") == "1" and bool(key)
    return LiveMessages(groq_ask(key) if on else (lambda _p: []), enabled=on,
                        per_minute=int(os.environ.get("TWIN_LIVE_MESSAGES_PER_MIN", "4")),
                        daily_budget=int(os.environ.get("TWIN_LIVE_MESSAGES_DAILY", "50")))
