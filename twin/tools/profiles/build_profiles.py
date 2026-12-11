"""Build a city's citizen profile offline: YouTube comments about traffic, labelled by Groq, kept as aggregates.

    python build_profiles.py --city <package slug> --videos ID1,ID2,... [--env path/to/.env] [--per-video 100]

Writes `<city dir>/<slug>/profiles.json` (the city dir is TWIN_CITY_DIR, default ./cities). Needs only the Python standard
library and two keys, GROQ_API_KEY and YOUTUBE_API_KEY, taken from the environment or an untracked env file.
Keys are never printed or written. Comment text stays in memory: the file holds counts and a few short messages that the
model writes from those counts alone, so no comment, name or link ends up in it. Run it by hand, once per city.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from twin import profiles  # noqa: E402

YT_API = "https://youtube.googleapis.com/youtube/v3"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-20b"
BATCH = 10
MESSAGES = 12
TOPICS = ["red_light", "speeding", "jaywalking", "enforcement", "parking", "distraction", "general_traffic", "other"]
_KEYS: dict[str, str] = {}


def load_keys(env_file: Path | None) -> dict[str, str]:
    """GROQ_API_KEY and YOUTUBE_API_KEY from the environment first, else the env file. Never echoes a value."""
    file_values: dict[str, str] = {}
    if env_file is not None and Path(env_file).is_file():
        for line in Path(env_file).read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Z_]+)=(.*)$", line.strip())
            if m:
                file_values[m[1]] = m[2].strip().strip('"').strip("'")
    keys = {k: os.environ.get(k) or file_values.get(k, "") for k in ("GROQ_API_KEY", "YOUTUBE_API_KEY")}
    missing = [k for k, v in keys.items() if not v]
    if missing:
        raise SystemExit(f"missing {', '.join(missing)}: set it in the environment or in the env file (--env)")
    return keys


def _request(req: urllib.request.Request, what: str) -> dict:
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 5:
                time.sleep(float(e.headers.get("retry-after", "10")) + 0.5)
                continue
            reason = ""
            try:
                err = json.loads(e.read().decode(errors="replace"))["error"]
                reason = (err.get("errors") or [{}])[0].get("reason") or str(err.get("message", ""))[:200]
            except Exception:
                pass
            raise RuntimeError(f"{what}: HTTP {e.code} {reason}".strip()) from None       # the URL, which has the key, is not in it
    raise RuntimeError(f"{what}: rate limited")


def youtube_comments(video_id: str, limit: int) -> list[str]:
    got, token = [], None
    while len(got) < limit:
        params = dict(part="snippet", videoId=video_id, maxResults=100, order="relevance", textFormat="plainText",
                      key=_KEYS["YOUTUBE_API_KEY"])
        if token:
            params["pageToken"] = token
        req = urllib.request.Request(f"{YT_API}/commentThreads?{urllib.parse.urlencode(params)}", headers={"User-Agent": "twin-profiles/1"})
        d = _request(req, f"youtube comments of {video_id}")
        got += [" ".join(it["snippet"]["topLevelComment"]["snippet"]["textDisplay"].split())[:300] for it in d.get("items", [])]
        token = d.get("nextPageToken")
        if not token:
            break
    return got[:limit]


def _groq(system: str, user: str, schema: dict) -> dict:
    body = {"model": MODEL, "temperature": 0, "reasoning_effort": "low",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "out", "strict": True, "schema": schema}}}
    req = urllib.request.Request(GROQ_URL, data=json.dumps(body).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {_KEYS['GROQ_API_KEY']}", "Content-Type": "application/json",
                                          "User-Agent": "twin-profiles/1"})
    return json.loads(_request(req, "groq")["choices"][0]["message"]["content"])


_LABEL_SCHEMA = {"type": "object", "properties": {"results": {"type": "array", "items": {
    "type": "object", "properties": {"id": {"type": "integer"}, "relevant": {"type": "boolean"},
                                     "stance": {"type": "string", "enum": list(profiles.STANCES)}},
    "required": ["id", "relevant", "stance"], "additionalProperties": False}}},
    "required": ["results"], "additionalProperties": False}
_LABEL_SYSTEM = (
    "You label short YouTube comments from one city. They may be French, Arabic, or Arabic in Latin letters. For each give "
    "relevant (true only if about road traffic, driving, road safety or crossing the street) and stance (violation_common: says "
    "people break traffic rules often; violation_rare: says people mostly follow them; neutral; unclear). One result per "
    "comment, same ids.")


def groq_classify(texts: list[str]) -> list[dict]:
    out: dict[int, dict] = {}
    for i in range(0, len(texts), BATCH):
        chunk = texts[i:i + BATCH]
        res = _groq(_LABEL_SYSTEM, "\n".join(f"{i + j}: {t}" for j, t in enumerate(chunk)), _LABEL_SCHEMA)
        out.update({r["id"]: r for r in res["results"]})
    return [out.get(i, {"relevant": False, "stance": "unclear"}) for i in range(len(texts))]


_MSG_SCHEMA = {"type": "object", "properties": {"messages": {"type": "array", "items": {
    "type": "object", "properties": {"text": {"type": "string"}, "topic": {"type": "string"}, "language": {"type": "string"}},
    "required": ["text", "topic", "language"], "additionalProperties": False}}},
    "required": ["messages"], "additionalProperties": False}


def groq_messages(summary: dict) -> list[dict]:
    """Short invented messages in the register of the residents. The model sees counts only, no comment."""
    system = (f"Topic is one of {', '.join(TOPICS)}; language is french, arabizi or english. "
              f"Write {MESSAGES} short, varied messages (under 140 characters each) that residents of a city might post about "
              "traffic, in French, Arabic written in Latin letters, or English. They are invented examples: no names, no "
              "links, no real people. The mix of opinion should follow the shares you are given.")
    out = []
    for m in _groq(system, json.dumps(summary), _MSG_SCHEMA)["messages"]:
        topic, lang = str(m.get("topic", "")), str(m.get("language", ""))
        out.append({"text": str(m.get("text", "")).strip(), "topic": topic if topic in TOPICS else "other",
                    "language": lang if lang in ("french", "arabizi", "english") else "other"})
    return out


def build(videos: list[str], fetch=youtube_comments, classify=groq_classify, write_messages=groq_messages,
          per_video: int = 100, today: str | None = None) -> dict:
    texts, used = [], 0
    for vid in videos:
        try:
            got = fetch(vid, per_video)
        except RuntimeError as err:
            print(f"skipped a video: {err}", file=sys.stderr)
            continue
        texts += got
        used += 1
    if not texts:
        raise SystemExit("no comments could be read: nothing to build")
    labels = classify(texts)
    read = len(texts)
    about = [l for l in labels if l["relevant"]]
    stances = Counter(l["stance"] for l in about)
    counts = {k: stances.get(k, 0) for k in profiles.STANCES}
    del texts, labels                                              # the comments end here
    total = sum(counts.values()) or 1
    summary = {"stance_share_percent": {k: round(100 * v / total) for k, v in counts.items()}}
    messages = [m for m in write_messages(summary) if 0 < len(m["text"]) <= profiles.MAX_MESSAGE_CHARS]
    label = "YouTube comments about traffic, labelled by an AI model; messages are AI-written examples"
    return {"format": profiles.FORMAT_VERSION, "kind": "youtube_groq", "built_at": today or time.strftime("%Y-%m-%d"),
            "source": {"label": label, "videos": used, "comments_read": read, "about_traffic": len(about)},
            "stances": counts, "messages": messages}


def write(data: dict, slug: str, root: Path | None = None) -> Path:
    from twin.citygen import package  # noqa: PLC0415
    folder = (root or package.city_dir()) / package.check_slug(slug)
    if not (folder / package.META_FILE).is_file():
        raise SystemExit(f"no built city {slug!r} in {folder.parent}")
    profiles.validate(data)
    path = folder / profiles.PROFILE_FILE
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--city", required=True, help="slug of a built city package")
    ap.add_argument("--videos", required=True, help="comma separated YouTube video ids")
    ap.add_argument("--env", type=Path, default=Path(".env"))
    ap.add_argument("--per-video", type=int, default=100)
    a = ap.parse_args()
    _KEYS.update(load_keys(a.env))
    data = build([v for v in a.videos.split(",") if v], per_video=a.per_video)
    path = write(data, a.city)
    print(f"wrote {path}: {data['source']['about_traffic']} comments about traffic, {len(data['messages'])} sample messages")


if __name__ == "__main__":
    main()
