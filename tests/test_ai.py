import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from bot import ai, shorts
from bot.feed import Video

VIDEO = Video("a", "Title", "", "https://youtu.be/a", "", datetime.now(timezone.utc))
GOOD = json.dumps({"announcement": "Out now.", "hashtags": ["#a", "b", "#c"]})


@pytest.fixture(autouse=True)
def no_backup(monkeypatch):
    for suffix in ("BASE_URL", "API_KEY", "MODEL"):
        monkeypatch.delenv(f"AI_BACKUP_{suffix}", raising=False)


def replies(monkeypatch, *values):
    queue = list(values)
    monkeypatch.setattr(ai, "_chat", lambda *_: queue.pop(0))


def test_retries_malformed_json(monkeypatch):
    replies(monkeypatch, "oops", f"```json\n{GOOD}\n```")
    assert ai.announce(VIDEO, "hype").hashtags == ("#a", "#b", "#c")


def test_gives_up_after_retry(monkeypatch):
    replies(monkeypatch, "oops", "{}")
    with pytest.raises(ai.AIError):
        ai.announce(VIDEO, "minimal")


def test_missing_key(monkeypatch):
    monkeypatch.delenv("AI_API_KEY", raising=False)
    with pytest.raises(ai.AIError):
        ai.ideas("rain", "cinematic")


def test_ideas(monkeypatch):
    replies(monkeypatch, json.dumps({"titles": list("abcde"), "description": "d", "hashtags": list("xyz")}))
    assert len(ai.ideas("rain", "cinematic").titles) == 5


@pytest.mark.parametrize("status,expected", [(200, True), (303, False), (204, None)])
def test_shorts_detection(monkeypatch, status, expected):
    monkeypatch.setattr(shorts, "request", lambda *a, **k: SimpleNamespace(status_code=status))
    assert shorts.is_short("a") is expected
