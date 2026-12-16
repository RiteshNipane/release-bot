"""Format Telegram messages independently of Discord."""
from html import escape

from bot.feed import Video
from bot.http import HttpError, request


def payload(video: Video, text: str, hashtags: tuple[str, ...], kind: str,
            fallback: bool = False) -> dict:
    """Build HTML with escaped user/AI content and a conservative length cap."""
    title = escape(video.title[:256])
    link = escape(video.link, quote=True)
    if fallback:
        message = f'New video: <b>{title}</b> <a href="{link}">Watch on YouTube</a>'
    else:
        label = "Watch the Short" if kind == "short" else "Watch on YouTube"
        message = (f'<b>{title}</b>\n\n{escape(text[:2800])}\n\n'
                   f'<a href="{link}">{label}</a>\n{escape(" ".join(hashtags)[:500])}')
    return {"text": message, "parse_mode": "HTML"}


def send(token: str, chat_id: str, body: dict) -> None:
    """Send HTML via the Bot API; never expose the token in an error."""
    if not token or not chat_id:
        raise ValueError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required")
    response = request("POST", f"https://api.telegram.org/bot{token}/sendMessage",
                       json={**body, "chat_id": chat_id})
    try:
        ok = response.json().get("ok") is True
    except (ValueError, AttributeError):
        ok = False
    if not ok:
        raise HttpError("Telegram did not confirm delivery")
