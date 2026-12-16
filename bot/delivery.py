"""Prepare and deliver frozen, credential-free platform payloads."""
import logging
import os

from bot import alerts, discord, telegram
from bot.config import Config
from bot.feed import Video

log = logging.getLogger("bot.delivery")


def prepare(config: Config, video: Video, text: str, hashtags: tuple[str, ...],
            kind: str, fallback: bool) -> dict:
    """Build only the enabled platforms' payloads."""
    result = {}
    if config.discord:
        result["discord"] = discord.payload(video, text, hashtags, kind, fallback)
    if config.telegram:
        result["telegram"] = telegram.payload(video, text, hashtags, kind, fallback)
    return result


def publish(video_id: str, payloads: dict, webhook_url: str) -> tuple[list[str], int]:
    """Attempt each platform independently; return successes and failure count."""
    successful = []
    failures = 0
    for platform, body in payloads.items():
        try:
            if platform == "discord":
                discord.send(webhook_url, body)
            elif platform == "telegram":
                telegram.send(os.environ.get("TELEGRAM_BOT_TOKEN", ""),
                              os.environ.get("TELEGRAM_CHAT_ID", ""), body)
            else:
                raise ValueError("unknown platform")
        except Exception as exc:
            log.error("%s failed for %s: %s", platform, video_id, exc)
            alerts.notify(video_id, platform, exc)
            failures += 1
        else:
            successful.append(platform)
    return successful, failures
