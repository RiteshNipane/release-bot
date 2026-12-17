from datetime import datetime, timezone

import pytest

from bot import feed, pipeline, state, ai, discord, shorts
from bot.config import Config, Channel
from bot.http import HttpError

CID = 'UC' + 'a' * 22
EMPTY = b'<feed xmlns="http://www.w3.org/2005/Atom"/>'
RSS = b'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"><entry><yt:videoId>rss</yt:videoId><title>RSS</title><published>2026-12-16T10:00:00Z</published></entry></feed>'

class Response:
    def __init__(self, content=EMPTY, items=None):
        self.content = content
        self.items = items
    def json(self):
        return {"items": self.items}


def item(vid='demo', privacy='public'):
    return {"status": {"privacyStatus": privacy},
            "contentDetails": {"videoId": vid, "videoPublishedAt": datetime.now(timezone.utc).isoformat()},
            "snippet": {"title": "Demo", "description": "description", "thumbnails": {"high": {"url": "https://example.com/thumb"}}}}


@pytest.fixture(autouse=True)
def api_key(monkeypatch):
    monkeypatch.setenv('YOUTUBE_API_KEY', 'mock-key')


def test_rss_preferred(monkeypatch):
    calls = []
    def request(method, url, **kwargs):
        calls.append(url)
        return Response(RSS)
    monkeypatch.setattr(feed, 'request', request)
    assert [v.id for v in feed.fetch_videos(CID)] == ['rss']
    assert calls == [feed.FEED_URL]


@pytest.mark.parametrize('rss_failure', [False, True, 'malformed'])
def test_fallback(monkeypatch, rss_failure):
    def request(method, url, **kwargs):
        if url == feed.FEED_URL:
            if rss_failure is True:
                raise HttpError('HTTP 503')
            return Response(b'<broken' if rss_failure == 'malformed' else EMPTY)
        assert kwargs['params']['playlistId'] == 'UU' + CID[2:]
        assert kwargs['params']['key'] == 'mock-key'
        return Response(items=[item(), item('private', 'private'), item('unlisted', 'unlisted')])
    monkeypatch.setattr(feed, 'request', request)
    [video] = feed.fetch_videos(CID)
    assert video.id == 'demo' and video.thumbnail.endswith('thumb')
    assert video.published.tzinfo is not None


def test_no_key_preserves_rss_only(monkeypatch):
    monkeypatch.delenv('YOUTUBE_API_KEY')
    monkeypatch.setattr(feed, 'request', lambda *a, **k: Response())
    assert feed.fetch_videos(CID) == []
    def fail(*a, **k):
        raise HttpError('HTTP 503')
    monkeypatch.setattr(feed, 'request', fail)
    with pytest.raises(HttpError):
        feed.fetch_videos(CID)


def test_api_error_not_silenced(monkeypatch):
    monkeypatch.setattr(feed, 'request', lambda *a, **k: Response(items=None))
    with pytest.raises(HttpError, match='Malformed YouTube uploads response'):
        feed.fetch_videos(CID)


def test_missing_publication_date_skipped(monkeypatch):
    bad = item('bad')
    del bad['contentDetails']['videoPublishedAt']
    monkeypatch.setattr(feed, 'request', lambda *a, **k: Response(items=[bad]))
    assert feed.fetch_videos(CID) == []


def test_pipeline_dry_run_and_dedupe_after_rss_recovery(monkeypatch, tmp_path):
    config = Config((Channel('Demo', CID, 'minimal'),), 'auto', 72, True, False, True, 1, True, True, 'monday')
    path = tmp_path / 'posted.json'
    state.save_posted({}, path)
    monkeypatch.delenv('DISCORD_ADMIN_WEBHOOK_URL', raising=False)
    monkeypatch.setattr(shorts, 'is_short', lambda _: False)
    def no_ai(*args):
        raise ai.AIError('offline')
    monkeypatch.setattr(ai, 'announce', no_ai)
    sent = []
    monkeypatch.setattr(discord, 'send', lambda *args: sent.append(args))
    api_item = item()
    monkeypatch.setattr(feed, 'request', lambda m, url, **k: Response() if url == feed.FEED_URL else Response(items=[api_item]))
    before = path.read_bytes()
    assert pipeline.run(config, 'hook', dry_run=True, path=path) == 0
    assert path.read_bytes() == before and not sent
    assert pipeline.run(config, 'hook', path=path) == 0
    assert len(sent) == 1
    rss = f'<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015"><entry><yt:videoId>demo</yt:videoId><title>Demo</title><published>{api_item["contentDetails"]["videoPublishedAt"]}</published></entry></feed>'.encode()
    monkeypatch.setattr(feed, 'request', lambda *a, **k: Response(rss))
    assert pipeline.run(config, 'hook', path=path) == 0
    assert len(sent) == 1
