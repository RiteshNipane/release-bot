"""Regression tests for bounded retries and persisted release state (no live HTTP)."""
import json
import subprocess
from types import SimpleNamespace

import pytest
import yaml

from bot import ai, cli, discord, http, pipeline, state
from test_config import BASE, write
from test_delivery import CONFIG, VIDEO, setup


def response(code, content=None, headers=None):
    return SimpleNamespace(status_code=code, ok=code < 400, headers=headers or {},
                           json=lambda: {"choices": [{"message": {"content": content}}]})


@pytest.mark.parametrize("method,code", [("GET", 503), ("POST", 429)])
def test_http_retry_limit_and_timeout(monkeypatch, method, code):
    calls, sleeps = [], []
    monkeypatch.setattr(http.time, "sleep", sleeps.append)
    def request(*args, **kwargs):
        calls.append(kwargs)
        return response(code, headers={"Retry-After": "NaN"})
    monkeypatch.setattr(http.requests, "request", request)
    with pytest.raises(http.HttpError):
        http.request(method, "https://example.invalid")
    assert len(calls) == 3 and all(c["timeout"] == 15 for c in calls)
    assert sleeps == [1, 2]


def test_post_redirect_not_replayed_or_counted_as_success(monkeypatch):
    calls = []
    def request(*args, **kwargs):
        calls.append(kwargs)
        return response(307)
    monkeypatch.setattr(http.requests, "request", request)
    with pytest.raises(http.HttpError, match="HTTP 307"):
        http.request("POST", "https://example.invalid", allow_redirects=True)
    assert len(calls) == 1 and calls[0]["allow_redirects"] is False


def test_ai_transport_and_validation_share_budget(monkeypatch):
    for prefix in ("AI", "AI_BACKUP"):
        monkeypatch.setenv(prefix + "_BASE_URL", f"https://{prefix.lower()}.invalid/v1")
        monkeypatch.setenv(prefix + "_API_KEY", "mock-key")
        monkeypatch.setenv(prefix + "_MODEL", "mock-model")
    good = json.dumps({"announcement": "Ready!", "hashtags": ["a", "b", "c"]})
    outcomes = iter([response(429), response(200, "bad"), response(429),
                     response(429), response(200, "bad"), response(200, good)])
    calls = []
    monkeypatch.setattr(http.time, "sleep", lambda _: None)
    def request(method, url, **kwargs):
        calls.append((url, kwargs))
        return next(outcomes)
    monkeypatch.setattr(http.requests, "request", request)
    assert ai.announce(VIDEO, "hype", retries=2).text == "Ready!"
    assert [url.split('/')[2] for url, _ in calls] == ["ai.invalid"] * 3 + ["ai_backup.invalid"] * 3
    assert all(kw["timeout"] == 60 for _, kw in calls)


def test_config_rejects_excessive_retries(tmp_path):
    from bot.config import ConfigError, load_config
    with pytest.raises(ConfigError, match="from 0 to 2"):
        load_config(write(tmp_path, ai={"max_retries": 3, "fallback_to_plain": True}))


def test_duplicate_feed_entry_not_retried_same_run(setup, monkeypatch):
    path, public, previews, admin = setup
    monkeypatch.setattr(pipeline, "fetch_videos", lambda _: [VIDEO, VIDEO])
    attempts = []
    monkeypatch.setattr(pipeline.delivery, "publish", lambda *args: (attempts.append(args) or ([], 1)))
    assert pipeline.run(CONFIG, "public", path=path) == 1
    assert len(attempts) == 1 and not state.load_posted(path)


def test_first_run_dry_run_does_not_create_state(tmp_path, monkeypatch):
    path = tmp_path / "data" / "posted.json"
    def fail(*args, **kwargs):
        pytest.fail("first-run dry-run must not fetch or send")
    monkeypatch.setattr(pipeline, "fetch_videos", fail)
    assert pipeline.run(CONFIG, "", dry_run=True, path=path) == 0
    assert not path.parent.exists()


def test_approve_and_reject_from_fresh_checkout(tmp_path, monkeypatch):
    source, clone = tmp_path / "source", tmp_path / "checkout"
    source.mkdir()
    (source / "config.yaml").write_text(yaml.safe_dump(BASE), encoding="utf-8")
    state.save_posted({}, source / "data/posted.json")
    drafts = {}
    for key, vid in [("approve-me", "video-a"), ("reject-me", "video-b")]:
        drafts[key] = {"id": key, "video_id": vid, "title": "Demo", "link": "https://youtu.be/" + vid,
                       "kind": "video", "tone": "hype", "announcement": "Demo", "ai_fallback": False,
                       "payloads": {"discord": {"content": vid}}}
    state.save_pending(drafts, source / "data/pending.json")
    def git(*args, cwd=source):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)
    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
    git("clone", "-q", str(source), str(clone), cwd=tmp_path)
    monkeypatch.chdir(clone)
    monkeypatch.setattr(cli, "setup_logging", lambda *_: None)
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "mock")
    calls = []
    monkeypatch.setattr(discord, "send", lambda url, body: calls.append(body))
    monkeypatch.setattr(ai, "announce", lambda *_: pytest.fail("approval must not regenerate"))
    assert cli.main(["approve", "approve-me"]) == 0
    assert cli.main(["reject", "reject-me"]) == 0
    assert calls == [{"content": "video-a"}]
    assert set(state.load_posted()) == {"video-a", "video-b"}
    assert state.load_pending() == {}
    assert [r["video_id"] for r in state.load_history()] == ["video-a"]
    assert cli.main(["approve", "approve-me"]) == 1
    assert len(calls) == 1
