"""Mock YouTube and delivery; no test sends network requests."""
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from bot import digest
from bot.http import HttpError
from test_delivery import CONFIG

NOW = datetime(2026, 12, 14, 9, tzinfo=timezone.utc)  # Monday


def row(id, days=1, title=None):
    return {'video_id': id, 'title': title or id, 'link': 'https://youtu.be/'+id,
            'kind': 'video', 'tone': 'hype', 'announcement': 'Watch',
            'platforms': ['discord'], 'ai_fallback': False,
            'timestamp': (NOW - timedelta(days=days)).isoformat()}


def test_recent_dedupes_and_ignores_old_future():
    rows = [row('old', 8), row('a', 3), row('a', 1), row('edge', 7), row('future', -1)]
    assert {r['video_id']: r['timestamp'] for r in digest.recent(rows, NOW)} == {
        'a': row('a')['timestamp'], 'edge': row('edge', 7)['timestamp']}


def test_rank_views_then_likes_missing_last():
    rows = [row(x) for x in 'abcd']
    stats = {'a': (100, 4), 'b': (200, None), 'c': (100, 8)}
    assert [r[0]['video_id'] for r in digest.rank(rows, stats)] == ['b', 'c', 'a', 'd']


def test_fetch_batches_and_missing_statistics(monkeypatch):
    calls = []
    def request(method, url, **kwargs):
        params = kwargs['params']
        ids = params['id'].split(',')
        calls.append(ids)
        assert method == 'GET' and params['part'] == 'statistics' and params['key'] == 'test'
        return SimpleNamespace(json=lambda: {'items': [{'id': i, 'statistics': {'viewCount': '12'}} for i in ids]})
    monkeypatch.setattr(digest, 'request', request)
    result = digest.fetch_statistics([str(i) for i in range(101)], 'test')
    assert [len(c) for c in calls] == [50, 50, 1]
    assert len(result) == 101 and result['0'] == (12, None)


def test_dry_run_and_live_delivery(tmp_path, monkeypatch, capsys):
    path = tmp_path/'history.json'
    path.write_text(json.dumps([row('a', title='A & <B>'), row('b')]))
    before = path.read_bytes()
    monkeypatch.setenv('YOUTUBE_API_KEY', 'test-key')
    monkeypatch.setattr(digest, 'fetch_statistics', lambda ids, key: {'a': (100, 3), 'b': (1, None)})
    published = []
    monkeypatch.setattr(digest.delivery, 'publish', lambda *args: (published.append(args) or (['discord','telegram'], 0)))
    assert digest.run(CONFIG, True, path=path, now=NOW) == 0
    assert not published and path.read_bytes() == before
    output = capsys.readouterr().out
    assert '100 views' in output and 'N/A likes' in output and '&lt;B&gt;' in output
    assert digest.run(CONFIG, path=path, now=NOW) == 0
    assert len(published) == 1 and published[0][0] == 'weekly-digest'
    assert path.read_bytes() == before


def test_disabled_wrong_day_and_empty_skip_api(tmp_path, monkeypatch):
    def fail(*args):
        raise AssertionError('Unexpected network call')
    monkeypatch.setattr(digest, 'fetch_statistics', fail)
    path = tmp_path/'history.json'
    path.write_text(json.dumps([row('a')]))
    assert digest.run(replace(CONFIG, digest_enabled=False), path=path, now=NOW) == 0
    assert digest.run(replace(CONFIG, digest_day='tuesday'), scheduled=True, path=path, now=NOW) == 0
    assert digest.run(CONFIG, path=tmp_path/'missing.json', now=NOW) == 0


def test_api_error_alert_only_on_live(tmp_path, monkeypatch):
    path = tmp_path/'history.json'
    path.write_text(json.dumps([row('a')]))
    monkeypatch.setenv('YOUTUBE_API_KEY', 'test-key')
    def fail(*args):
        raise HttpError('HTTP 403')
    monkeypatch.setattr(digest, 'fetch_statistics', fail)
    alerts = []
    monkeypatch.setattr(digest.alerts, 'notify', lambda *args: alerts.append(args))
    assert digest.run(CONFIG, True, path=path, now=NOW) == 1 and not alerts
    assert digest.run(CONFIG, path=path, now=NOW) == 1 and len(alerts) == 1


def test_message_size_limit():
    rows = [(row(str(i), title='<'*120), i, i) for i in range(100)]
    bodies = digest.payloads(CONFIG, rows)
    assert len(bodies['discord']['content']) <= 2000
    assert len(bodies['telegram']['text']) <= 4096
    assert 'more releases' in bodies['discord']['content']
