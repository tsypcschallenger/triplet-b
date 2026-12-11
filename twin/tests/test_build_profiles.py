"""The offline profile builder: it writes aggregates only, never a comment, and reads its keys without printing them."""
import importlib.util
import json
from pathlib import Path

import pytest

from twin import profiles

SPEC = importlib.util.spec_from_file_location("build_profiles", Path(__file__).resolve().parents[1] / "tools" / "profiles" / "build_profiles.py")
bp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bp)

COMMENTS = ["SECRET-COMMENT-ONE nobody stops at red", "SECRET-COMMENT-TWO les gens respectent le code"] * 40


def _fake_labels(texts):
    return [{"relevant": i % 4 != 3, "stance": ["violation_common", "violation_common", "violation_rare", "neutral"][i % 4]}
            for i in range(len(texts))]


def _fake_messages(summary):
    assert "SECRET" not in json.dumps(summary)                      # the writer is given counts, not comments
    return [{"text": "Le feu rouge est une suggestion ici.", "topic": "red_light", "language": "french"},
            {"text": "x" * 500, "topic": "other", "language": "french"}]      # too long: dropped


def test_the_profile_holds_counts_and_messages_and_no_comment(tmp_path):
    out = tmp_path / "town"
    out.mkdir()
    (out / "meta.json").write_text("{}")
    data = bp.build(["vid1", "vid2"], fetch=lambda vid, n: COMMENTS, classify=_fake_labels, write_messages=_fake_messages,
                    today="2026-12-11")
    profiles.validate(data)
    assert data["source"]["comments_read"] == 160 and data["source"]["videos"] == 2
    assert data["stances"]["violation_common"] == 80 and data["stances"]["violation_rare"] == 40
    assert [m["topic"] for m in data["messages"]] == ["red_light"]
    assert "SECRET" not in json.dumps(data)
    path = bp.write(data, "town", tmp_path)
    assert path == out / "profiles.json" and json.loads(path.read_text(encoding="utf-8")) == data


def test_a_video_that_fails_is_skipped_and_none_working_is_an_error():
    def fetch(vid, n):
        if vid == "bad":
            raise RuntimeError("HTTP 403 commentsDisabled")
        return COMMENTS
    data = bp.build(["bad", "ok"], fetch=fetch, classify=_fake_labels, write_messages=_fake_messages, today="2026-12-11")
    assert data["source"]["videos"] == 1
    with pytest.raises(SystemExit):
        bp.build(["bad"], fetch=fetch, classify=_fake_labels, write_messages=_fake_messages, today="2026-12-11")


def test_keys_come_from_the_environment_or_a_file_and_are_never_in_an_error(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("GROQ_API_KEY=gq-123\nYOUTUBE_API_KEY=yt-456\n")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    assert bp.load_keys(env) == {"GROQ_API_KEY": "gq-123", "YOUTUBE_API_KEY": "yt-456"}
    monkeypatch.setenv("GROQ_API_KEY", "from-env")
    assert bp.load_keys(env)["GROQ_API_KEY"] == "from-env"
    with pytest.raises(SystemExit) as e:
        bp.load_keys(tmp_path / "missing.env")
    assert "gq-" not in str(e.value)
