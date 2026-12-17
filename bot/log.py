"""Logging setup with secret redaction."""
import logging
import os

SECRET_VARS = (
    "AI_API_KEY",
    "AI_BACKUP_API_KEY",
    "DISCORD_WEBHOOK_URL",
    "DISCORD_ADMIN_WEBHOOK_URL",
    "TELEGRAM_BOT_TOKEN",
    "YOUTUBE_API_KEY",
)


def redact(text: str) -> str:
    """Mask the value of every known secret found in text."""
    values = [os.environ.get(name, "") for name in SECRET_VARS]
    for value in sorted(values, key=len, reverse=True):
        if len(value) >= 6:
            text = text.replace(value, "***")
    return text


class RedactingFormatter(logging.Formatter):
    """Redact the final output, so tracebacks are covered too."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def setup_logging(verbose: bool = False) -> None:
    """Send redacted logs to stderr."""
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=[handler], force=True)
    # urllib3 DEBUG lines include request paths, which can carry tokens.
    logging.getLogger("urllib3").setLevel(logging.WARNING)
