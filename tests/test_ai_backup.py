"""Independent AI provider failover; all network calls mocked."""
import json
from types import SimpleNamespace

import pytest

from bot import ai, pipeline
from bot.http import HttpError
from bot.log import redact
from test_delivery import CONFIG, VIDEO

GOOD = json.dumps({"announcement": "Watch now.", "hashtags": ["a", "b", "c"]})
IDEAS = json.dumps({"titles": list("abcde"), "description": "d", "hashtags": list("xyz")})


@pytest.fixture
def providers(monkeypatch):
    for prefix, host in (("AI", "primary"), ("AI_BACKUP", "backup")):
        monkeypatch.setenv(f"{prefix}_BASE_URL", f"https://{host}.example/v1")
        monkeypatch.setenv(f"{prefix}_API_KEY", f"mock-{host}-key")
        monkeypatch.setenv(f"{prefix}_MODEL", f"mock-{host}-model")


def fake_requests(monkeypatch, *outcomes):
    calls = []
    queue = iter(outcomes)

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        value = next(queue)
        if isinstance(value, Exception):
            raise value
        return SimpleNamespace(json=lambda: {"choices": [{"message": {"content": value}}]})

    monkeypatch.setattr(ai, "request", request)
    return calls


def test_primary_success_never_calls_backup(monkeypatch, providers):
    calls = fake_requests(monkeypatch, GOOD)
    assert ai.announce(VIDEO, "hype").text == "Watch now."
    assert len(calls) == 1 and "primary.example" in calls[0][1]


@pytest.mark.parametrize("error", ["HTTP 429", "HTTP 401", "HTTP 503", "ReadTimeout"])
def test_primary_failure_switches_provider(monkeypatch, providers, error, caplog):
    calls = fake_requests(monkeypatch, HttpError(error), GOOD)
    assert ai.announce(VIDEO, "hype").text == "Watch now."
    assert len(calls) == 2
    assert calls[1][1] == "https://backup.example/v1/chat/completions"
    assert calls[1][2]["headers"]["Authorization"] == "Bearer mock-backup-key"
    assert calls[1][2]["json"]["model"] == "mock-backup-model"
    assert calls[0][2]["json"]["messages"] == calls[1][2]["json"]["messages"]
    assert "mock-backup-key" not in caplog.text


def test_malformed_retries_on_each_provider(monkeypatch, providers):
    calls = fake_requests(monkeypatch, "bad", "{}", "bad", GOOD)
    assert ai.announce(VIDEO, "hype", retries=1).text == "Watch now."
    assert [c[1].split("/")[2] for c in calls] == ["primary.example"] * 2 + ["backup.example"] * 2


def test_bad_content_type(monkeypatch, providers):
    calls = fake_requests(monkeypatch, [], GOOD)
    assert ai.announce(VIDEO, "hype").text == "Watch now."
    assert len(calls) == 2


def test_missing_primary_key_uses_backup(monkeypatch, providers):
    monkeypatch.delenv("AI_API_KEY")
    calls = fake_requests(monkeypatch, GOOD)
    assert ai.announce(VIDEO, "hype").text == "Watch now."
    assert len(calls) == 1 and "backup.example" in calls[0][1]


def test_partial_backup_fails_safely(monkeypatch, providers):
    monkeypatch.delenv("AI_BACKUP_API_KEY")
    calls = fake_requests(monkeypatch, HttpError("HTTP 429"))
    with pytest.raises(ai.AIError):
        ai.announce(VIDEO, "hype")
    assert len(calls) == 1


def test_unconfigured_backup_is_optional(monkeypatch, providers):
    for suffix in ("BASE_URL", "API_KEY", "MODEL"):
        monkeypatch.delenv(f"AI_BACKUP_{suffix}")
    calls = fake_requests(monkeypatch, HttpError("HTTP 429"))
    with pytest.raises(ai.AIError):
        ai.announce(VIDEO, "hype")
    assert len(calls) == 1


def test_backup_works_for_ideas(monkeypatch, providers):
    fake_requests(monkeypatch, HttpError("HTTP 429"), IDEAS)
    assert len(ai.ideas("rain", "minimal").titles) == 5


def test_backup_success_not_marked_plain_fallback(monkeypatch, providers):
    fake_requests(monkeypatch, HttpError("HTTP 429"), GOOD)
    assert pipeline._compose(CONFIG, VIDEO, "hype", "video", True) == ("Watch now.", ("#a", "#b", "#c"), False)


def test_both_fail_preserves_plain_fallback(monkeypatch, providers):
    calls = fake_requests(monkeypatch, HttpError("HTTP 429"), HttpError("HTTP 503"))
    assert pipeline._compose(CONFIG, VIDEO, "hype", "video", True) == (f"New video: {VIDEO.title} {VIDEO.link}", (), True)
    assert len(calls) == 2


def test_backup_key_redacted(providers):
    assert redact("backup mock-backup-key") == "backup ***"
