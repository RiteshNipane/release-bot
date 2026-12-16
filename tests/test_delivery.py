"""Phase 3: all network interactions are mocked."""
import json
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from bot import ai, alerts, approval, discord, pipeline, shorts, state, telegram
from bot.config import Channel, Config
from bot.feed import Video
from bot.http import HttpError

CONFIG = Config((Channel("A", "UC" + "a" * 22, "hype"),), "auto", 72, True, True,
                True, 1, True, True, "monday")
VIDEO = Video("abc", "Rock & <Roll>", "", "https://youtu.be/abc?a=1&b=2",
              "https://example.com/thumb.jpg", datetime.now(timezone.utc))
ANN = ai.Announcement("Watch <this> & enjoy.", ("#rock", "#music", "#new"))


@pytest.fixture
def setup(tmp_path, monkeypatch):
    public, previews, admin = [], [], []
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "public")
    monkeypatch.setenv("DISCORD_ADMIN_WEBHOOK_URL", "admin")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "test-chat")
    monkeypatch.setattr(pipeline, "fetch_videos", lambda _: [VIDEO])
    monkeypatch.setattr(shorts, "is_short", lambda _: False)
    monkeypatch.setattr(ai, "announce", lambda *_: ANN)

    def discord_send(url, body):
        (admin if url == "admin" else public).append(("discord", body))

    monkeypatch.setattr(discord, "send", discord_send)
    monkeypatch.setattr(discord, "send_preview", lambda url, draft: previews.append(draft))
    monkeypatch.setattr(telegram, "send", lambda token, chat, body: public.append(("telegram", body)))
    path = tmp_path / "posted.json"
    state.save_posted({}, path)
    return path, public, previews, admin


def test_auto_sends_both_once(setup):
    path, public, previews, admin = setup
    assert pipeline.run(CONFIG, "public", path=path) == 0
    assert pipeline.run(CONFIG, "public", path=path) == 0
    assert [platform for platform, _ in public] == ["discord", "telegram"]
    embed = public[0][1]["embeds"][0]
    assert embed["title"] == VIDEO.title and embed["thumbnail"]["url"] == VIDEO.thumbnail
    assert embed["footer"]["text"] == "#rock #music #new"
    assert public[1][1]["parse_mode"] == "HTML"
    assert not previews and not admin


def test_telegram_html_escaping():
    result = telegram.payload(VIDEO, ANN.text, ANN.hashtags, "short")
    assert "Rock &amp; &lt;Roll&gt;" in result["text"]
    assert "Watch &lt;this&gt; &amp; enjoy." in result["text"]
    assert 'href="https://youtu.be/abc?a=1&amp;b=2"' in result["text"]
    assert "Watch the Short" in result["text"]


def test_short_embed_color():
    normal = discord.payload(VIDEO, ANN.text, ANN.hashtags, "video")["embeds"][0]
    short = discord.payload(VIDEO, ANN.text, ANN.hashtags, "short")["embeds"][0]
    assert normal["color"] != short["color"]


def test_manual_queues_and_approval_uses_exact_payload(setup, monkeypatch, capsys):
    path, public, previews, admin = setup
    assert pipeline.run(CONFIG, "public", path=path, mode="manual") == 0
    assert pipeline.run(CONFIG, "public", path=path, mode="manual") == 0
    pending_path = path.with_name("pending.json")
    pending = state.load_pending(pending_path)
    [key] = pending
    assert not public and len(previews) == 1 and VIDEO.id in state.load_posted(path)
    assert previews[0] == pending[key]
    approval.list_pending(pending_path)
    assert key in capsys.readouterr().out
    monkeypatch.setattr(ai, "announce", lambda *_: pytest.fail("approval must not regenerate"))
    assert approval.approve(key, path=pending_path) == 0
    assert dict(public) == pending[key]["payloads"]
    assert not state.load_pending(pending_path)
    assert approval.approve(key, path=pending_path) == 1
    assert len(public) == 2


def test_reject_never_requeues(setup):
    path, public, previews, _ = setup
    config = replace(CONFIG, mode="manual")
    pipeline.run(config, "public", path=path)
    pending_path = path.with_name("pending.json")
    [key] = state.load_pending(pending_path)
    assert approval.reject(key, pending_path) == 0
    assert pipeline.run(config, "public", path=path) == 0
    assert not public and len(previews) == 1 and not state.load_pending(pending_path)


def fail(*_):
    raise HttpError("HTTP 500")


def test_partial_delivery_marks_posted_and_alerts(setup, monkeypatch):
    path, public, _, admin = setup
    monkeypatch.setattr(telegram, "send", fail)
    assert pipeline.run(CONFIG, "public", path=path) == 1
    assert VIDEO.id in state.load_posted(path)
    assert pipeline.run(CONFIG, "public", path=path) == 0
    assert len(public) == 1 and len(admin) == 1
    assert "telegram" in admin[0][1] and VIDEO.id in admin[0][1]


def test_ai_fallback_alert_and_plain_post(setup, monkeypatch):
    path, public, _, admin = setup
    monkeypatch.setattr(ai, "announce", fail)
    assert pipeline.run(CONFIG, "public", path=path) == 0
    assert public[0][1]["content"] == f"New video: {VIDEO.title} {VIDEO.link}"
    assert "New video:" in public[1][1]["text"] and "AI" in admin[0][1]


def test_dry_run_never_sends_alert_or_writes(setup, monkeypatch, capsys):
    path, public, previews, admin = setup
    monkeypatch.setattr(ai, "announce", fail)
    before = {p.name: p.read_bytes() for p in path.parent.iterdir()}
    assert pipeline.run(CONFIG, "", dry_run=True, mode="manual", path=path) == 0
    assert not public and not previews and not admin
    assert before == {p.name: p.read_bytes() for p in path.parent.iterdir()}
    output = capsys.readouterr().out
    assert "discord:" in output and "telegram:" in output


def test_approval_total_failure_retains_draft(setup, monkeypatch):
    path, public, _, _ = setup
    pipeline.run(CONFIG, "public", path=path, mode="manual")
    pending_path = path.with_name("pending.json")
    before = state.load_pending(pending_path)
    monkeypatch.setattr(discord, "send", fail)
    monkeypatch.setattr(telegram, "send", fail)
    assert approval.approve(None, True, pending_path) == 1
    assert state.load_pending(pending_path) == before and not public


def test_alert_errors_never_raise(monkeypatch):
    monkeypatch.setenv("DISCORD_ADMIN_WEBHOOK_URL", "admin")
    monkeypatch.setattr(discord, "send", fail)
    alerts.notify("abc", "AI", ValueError("test"))


def test_alert_redacts_secret(monkeypatch):
    sent = []
    monkeypatch.setenv("DISCORD_ADMIN_WEBHOOK_URL", "admin")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:SECRET")
    monkeypatch.setattr(discord, "send", lambda url, body: sent.append(body))
    alerts.notify("abc", "telegram", ValueError("123456:SECRET"))
    assert "123456:SECRET" not in sent[0] and "***" in sent[0]


def test_admin_preview_failure_does_not_mark(setup, monkeypatch):
    path, public, _, admin = setup
    monkeypatch.setattr(discord, "send_preview", fail)
    assert pipeline.run(CONFIG, "public", path=path, mode="manual") == 1
    assert not public and admin and not state.load_posted(path)


def test_telegram_checks_api_ok(monkeypatch):
    calls = []
    def request(*args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(json=lambda: {"ok": False})
    monkeypatch.setattr(telegram, "request", request)
    with pytest.raises(HttpError):
        telegram.send("fake", "chat", {"text": "hi", "parse_mode": "HTML"})
    assert calls[0][1]["json"]["chat_id"] == "chat"


def test_preview_attachment_contains_exact_payloads(monkeypatch):
    calls = []
    monkeypatch.setattr(discord, "request", lambda *a, **kw: calls.append(kw))
    bodies = {"discord": discord.payload(VIDEO, ANN.text, ANN.hashtags, "video"),
              "telegram": telegram.payload(VIDEO, ANN.text, ANN.hashtags, "video")}
    discord.send_preview("admin", {"id": "123", "payloads": bodies})
    assert json.loads(calls[0]["files"]["files[0]"][1]) == bodies
    assert json.loads(calls[0]["data"]["payload_json"])["embeds"] == bodies["discord"]["embeds"]


def test_approve_all_success(setup):
    path, public, _, _ = setup
    pipeline.run(CONFIG, "public", path=path, mode="manual")
    pending_path = path.with_name("pending.json")
    assert approval.approve(None, True, pending_path) == 0
    assert len(public) == 2 and not state.load_pending(pending_path)


def test_telegram_only(setup):
    path, public, _, _ = setup
    assert pipeline.run(replace(CONFIG, discord=False), "", path=path) == 0
    assert [platform for platform, _ in public] == ["telegram"]


def test_same_admin_and_public_webhook_is_blocked(setup, monkeypatch):
    path, public, previews, admin = setup
    monkeypatch.setenv("DISCORD_ADMIN_WEBHOOK_URL", "public")
    assert pipeline.run(CONFIG, "public", path=path, mode="manual") == 1
    assert not public and not previews and not admin
    assert not state.load_posted(path)
