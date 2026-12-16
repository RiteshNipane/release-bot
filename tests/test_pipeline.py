from datetime import datetime, timedelta, timezone

import pytest

from bot import ai, discord, http, pipeline, shorts, state
from bot.config import Channel, Config
from bot.feed import Video, parse_feed
from bot.http import HttpError

CONFIG = Config((Channel("A", "UC" + "a" * 22, "hype"),), "auto", 72, True, False, True, 1, True, True, "monday")


def video(video_id, hours=1):
    published = datetime.now(timezone.utc) - timedelta(hours=hours)
    return Video(video_id, f"Title {video_id}", "", f"https://youtu.be/{video_id}", "", published)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    feed, sent = [], []
    monkeypatch.delenv("DISCORD_ADMIN_WEBHOOK_URL", raising=False)
    monkeypatch.setattr(pipeline, "fetch_videos", lambda _: list(feed))
    monkeypatch.setattr(discord, "send", lambda _, text: sent.append(text))
    def no_ai(*_):
        raise ai.AIError("off")

    monkeypatch.setattr(ai, "announce", no_ai)
    monkeypatch.setattr(shorts, "is_short", lambda _: False)
    path = tmp_path / "posted.json"
    state.save_posted({}, path)
    return feed, sent, path


def test_dedupe(setup):
    feed, sent, path = setup
    feed.append(video("a"))
    assert pipeline.run(CONFIG, "hook", path=path) == 0
    assert pipeline.run(CONFIG, "hook", path=path) == 0
    assert len(sent) == 1


def test_old_videos_ignored(setup):
    feed, sent, path = setup
    feed.append(video("a", hours=100))
    pipeline.run(CONFIG, "hook", path=path)
    assert sent == []


def test_bootstrap_and_first_run_send_nothing(setup, tmp_path):
    feed, sent, path = setup
    feed.append(video("a"))
    pipeline.bootstrap(CONFIG, path)
    pipeline.run(CONFIG, "hook", path=path)
    fresh = tmp_path / "new.json"
    pipeline.run(CONFIG, "hook", path=fresh)
    assert sent == [] and "a" in state.load_posted(fresh)


def test_dry_run_changes_nothing(setup, capsys):
    feed, sent, path = setup
    feed.append(video("a"))
    before = path.read_text()
    pipeline.run(CONFIG, "", dry_run=True, path=path)
    assert sent == [] and path.read_text() == before
    assert "Title a" in capsys.readouterr().out


def test_one_failure_does_not_stop_others(setup, monkeypatch):
    feed, sent, path = setup
    feed.extend([video("bad", 2), video("good", 1)])

    def send(_, text):
        if "bad" in text["content"]:
            raise HttpError("HTTP 500")
        sent.append(text)

    monkeypatch.setattr(discord, "send", send)
    assert pipeline.run(CONFIG, "hook", path=path) == 1
    assert list(state.load_posted(path)) == ["good"]


def test_damaged_state_stops(tmp_path):
    path = tmp_path / "posted.json"
    path.write_text("{oops")
    with pytest.raises(state.StateError):
        state.load_posted(path)


def test_post_not_retried_after_read_timeout(monkeypatch):
    calls = []

    def fake(*args, **kwargs):
        calls.append(1)
        raise http.requests.ReadTimeout()

    monkeypatch.setattr(http.requests, "request", fake)
    with pytest.raises(HttpError):
        http.request("POST", "http://x")
    assert len(calls) == 1


def test_parse_feed():
    xml = b"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
      <entry><yt:videoId>abc</yt:videoId><title>Hi</title>
      <published>2026-12-16T10:00:00+00:00</published></entry></feed>"""
    [result] = parse_feed(xml)
    assert result.id == "abc" and result.link.endswith("v=abc")
