"""Load and validate config.yaml and .env."""
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

TONES = ("hype", "cinematic", "minimal")
MODES = ("auto", "manual")
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")


class ConfigError(Exception):
    """The config file is missing or invalid."""


@dataclass(frozen=True)
class Channel:
    name: str
    channel_id: str
    tone: str


@dataclass(frozen=True)
class Config:
    channels: tuple[Channel, ...]
    mode: str
    max_age_hours: float
    discord: bool
    telegram: bool
    shorts_enabled: bool
    ai_max_retries: int
    ai_fallback_to_plain: bool
    digest_enabled: bool
    digest_day: str


def load_env(path: Path = Path(".env")) -> None:
    """Read KEY=VALUE lines into the environment. Real env vars win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip().removeprefix("export ")
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if value:
            os.environ.setdefault(key, value)


def load_config(path: Path) -> Config:
    """Return a validated Config, or raise ConfigError listing every problem."""
    try:
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"Config file not found: {path}") from None
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path} is not valid YAML: {exc}") from None
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must contain a mapping of settings")

    errors: list[str] = []

    def check(ok: bool, message: str) -> None:
        if not ok:
            errors.append(message)

    def section(name: str, keys: set[str]) -> dict[str, Any]:
        value = raw.get(name)
        if not isinstance(value, dict):
            errors.append(f"'{name}' must be a section with keys: {', '.join(sorted(keys))}")
            return {}
        for key in value.keys() - keys:
            errors.append(f"unknown key '{name}.{key}' (typo?)")
        return value

    def boolean(data: dict, key: str, label: str) -> bool:
        check(isinstance(data.get(key), bool), f"'{label}' must be true or false")
        return data.get(key) is True

    top = {"channels", "mode", "max_age_hours", "platforms", "shorts", "ai", "digest"}
    for key in raw.keys() - top:
        errors.append(f"unknown key '{key}' (typo?)")

    channels: list[Channel] = []
    entries = raw.get("channels")
    check(isinstance(entries, list) and bool(entries), "'channels' must be a non-empty list")
    for i, entry in enumerate(entries if isinstance(entries, list) else []):
        label = f"channels[{i}]"
        if not isinstance(entry, dict):
            errors.append(f"'{label}' must have name, channel_id and tone")
            continue
        name, cid, tone = (entry.get(k) for k in ("name", "channel_id", "tone"))
        check(isinstance(name, str) and bool(name.strip()), f"'{label}.name' is required")
        if isinstance(cid, str) and cid == "UC" + "x" * 22:
            errors.append(f"'{label}.channel_id' is still the placeholder; set your real channel ID")
        else:
            check(isinstance(cid, str) and bool(CHANNEL_ID.fullmatch(cid)),
                  f"'{label}.channel_id' must be 24 characters starting with UC (not an @handle)")
        check(tone in TONES, f"'{label}.tone' must be one of: {', '.join(TONES)}")
        channels.append(Channel(str(name), str(cid), str(tone)))

    mode = raw.get("mode")
    check(mode in MODES, f"'mode' must be one of: {', '.join(MODES)}")
    age = raw.get("max_age_hours")
    check(type(age) in (int, float) and age > 0, "'max_age_hours' must be a positive number")

    platforms = section("platforms", {"discord", "telegram"})
    shorts = section("shorts", {"enabled"})
    ai = section("ai", {"max_retries", "fallback_to_plain"})
    digest = section("digest", {"enabled", "day"})

    discord = boolean(platforms, "discord", "platforms.discord")
    telegram = boolean(platforms, "telegram", "platforms.telegram")
    check(discord or telegram, "enable at least one of platforms.discord or platforms.telegram")
    shorts_enabled = boolean(shorts, "enabled", "shorts.enabled")
    retries = ai.get("max_retries")
    check(type(retries) is int and 0 <= retries <= 2, "'ai.max_retries' must be a whole number from 0 to 2")
    fallback = boolean(ai, "fallback_to_plain", "ai.fallback_to_plain")
    digest_enabled = boolean(digest, "enabled", "digest.enabled")
    day = digest.get("day")
    check(day in DAYS, "'digest.day' must be a weekday name in lowercase")

    if errors:
        raise ConfigError(f"Problems in {path}:\n  - " + "\n  - ".join(errors))
    return Config(tuple(channels), mode, float(age), discord, telegram,
                  shorts_enabled, retries, fallback, digest_enabled, day)
