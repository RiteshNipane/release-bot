"""Tell Shorts apart from full uploads."""
import logging

from bot.http import HttpError, request

log = logging.getLogger("bot.shorts")


def is_short(video_id: str) -> bool | None:
    """True for a Short (HTTP 200), False if redirected, None if unknown."""
    try:
        response = request("GET", f"https://www.youtube.com/shorts/{video_id}", allow_redirects=False)
    except HttpError as exc:
        log.warning("Shorts check failed for %s: %s", video_id, exc)
        return None
    if response.status_code == 200:
        return True
    return False if 300 <= response.status_code < 400 else None
