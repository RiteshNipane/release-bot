"""Best-effort admin notifications; never interrupt a run."""
import logging
import os

from bot import discord
from bot.log import redact

log = logging.getLogger("bot.alerts")


def notify(video_id: str, stage: str, error: Exception) -> None:
    """Send a short, redacted diagnostic to the admin webhook, if configured."""
    try:
        webhook = os.environ.get("DISCORD_ADMIN_WEBHOOK_URL", "")
        if not webhook:
            log.warning("Admin alert not sent: DISCORD_ADMIN_WEBHOOK_URL is not set")
            return
        if webhook == os.environ.get("DISCORD_WEBHOOK_URL"):
            log.warning("Admin alert skipped: admin webhook must differ from public webhook")
            return
        message = redact(f"Release Bot failure | video: {video_id} | stage: {stage} | {error}")[:500]
        discord.send(webhook, message)
    except Exception as exc:
        log.warning("Admin alert failed: %s", redact(str(exc)))
