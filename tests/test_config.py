import copy
import logging
import os

import pytest
import yaml

from bot.config import ConfigError, load_config, load_env
from bot.log import RedactingFormatter


BASE = {
    "channels": [{"name": "A", "channel_id": "UC" + "a" * 22, "tone": "cinematic"}],
    "mode": "auto",
    "max_age_hours": 72,
    "platforms": {"discord": True, "telegram": True},
    "shorts": {"enabled": True},
    "ai": {"max_retries": 1, "fallback_to_plain": True},
    "digest": {"enabled": True, "day": "monday"},
}


def write(tmp_path, **changes):
    data = copy.deepcopy(BASE)
    data.update(changes)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_valid_config(tmp_path):
    cfg = load_config(write(tmp_path))
    assert cfg.channels[0].tone == "cinematic"
    assert cfg.max_age_hours == 72


def test_placeholder_is_rejected(tmp_path):
    channel = {"name": "A", "channel_id": "UC" + "x" * 22, "tone": "hype"}
    with pytest.raises(ConfigError, match="placeholder"):
        load_config(write(tmp_path, channels=[channel]))


def test_all_errors_reported_together(tmp_path):
    with pytest.raises(ConfigError) as err:
        load_config(write(tmp_path, mode="yolo", max_age_hours=-1, typo=1))
    for word in ("mode", "max_age_hours", "typo"):
        assert word in str(err.value)


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_env_file_does_not_override(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {"AI_MODEL": "real"})
    env = tmp_path / ".env"
    env.write_text('AI_MODEL=file\nexport AI_BASE_URL="http://x"\nAI_API_KEY=\n')
    load_env(env)
    assert os.environ == {"AI_MODEL": "real", "AI_BASE_URL": "http://x"}


def test_secrets_are_redacted(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:SECRET")
    record = logging.LogRecord("t", logging.ERROR, "f", 1, "url /bot%s/x", ("123456:SECRET",), None)
    assert RedactingFormatter("%(message)s").format(record) == "url /bot***/x"
