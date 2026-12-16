"""Summarize current YouTube statistics for releases posted in the past week."""
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

from bot import alerts, delivery, state
from bot.config import Config, DAYS
from bot.http import HttpError, request

log = logging.getLogger("bot.digest")
API = "https://www.googleapis.com/youtube/v3/videos"


def recent(history: list[dict], now: datetime) -> list[dict]:
    """Select unique releases by successful delivery time, not upload time."""
    selected = {}
    for row in sorted(history, key=lambda r: datetime.fromisoformat(r["timestamp"])):
        stamp = datetime.fromisoformat(row["timestamp"])
        if now - timedelta(days=7) <= stamp <= now:
            selected[row["video_id"]] = row
    return list(selected.values())


def fetch_statistics(ids: list[str], key: str) -> dict[str, tuple[int | None, int | None]]:
    """Fetch batches of at most 50 IDs; absent statistics remain unknown."""
    result = {}
    for start in range(0, len(ids), 50):
        batch = ids[start:start + 50]
        try:
            items = request("GET", API, params={"part": "statistics", "id": ",".join(batch),
                                                "key": key}).json()["items"]
            if not isinstance(items, list):
                raise ValueError
            for item in items:
                stats = item.get("statistics", {})
                def count(name: str) -> int | None:
                    value = stats.get(name)
                    return int(value) if value is not None else None
                if item["id"] in batch:
                    result[item["id"]] = (count("viewCount"), count("likeCount"))
        except (ValueError, TypeError, KeyError, AttributeError):
            raise HttpError("Malformed YouTube statistics response") from None
    return result


def rank(rows: list[dict], stats: dict) -> list[tuple[dict, int | None, int | None]]:
    """Sort by views, then likes, with missing counts last and stable ID ties."""
    ranked = [(row, *stats.get(row["video_id"], (None, None))) for row in rows]
    return sorted(ranked, key=lambda r: (-(r[1] if r[1] is not None else -1),
                                         -(r[2] if r[2] is not None else -1), r[0]["video_id"]))


def _count(value: int | None) -> str:
    return f"{value:,}" if value is not None else "N/A"


def payloads(config: Config, ranked: list[tuple[dict, int | None, int | None]]) -> dict:
    """Fit a ranked summary in one message per platform, with a shared cutoff."""
    heading = "Weekly release digest — last 7 days"
    intro = "Current lifetime views and likes of releases announced this week; ranked by views."
    plain = f"**{heading}**\n{intro}"
    html = f"<b>{heading}</b>\n{intro}"
    for i, (row, views, likes) in enumerate(ranked, 1):
        title = " ".join(row["title"].split())[:120]
        line = f"{i}. {title} — {_count(views)} views · {_count(likes)} likes"
        # Discord markdown titles may contain formatting; suppress mentions at send time.
        plain_line, html_line = "\n" + line, "\n" + escape(line)
        if len(plain + plain_line) > 1920 or len(html + html_line) > 3900:
            suffix = f"\n… and {len(ranked) - i + 1} more releases."
            plain += suffix
            html += suffix
            break
        plain += plain_line
        html += html_line
    result = {}
    if config.discord:
        result["discord"] = {"content": plain, "allowed_mentions": {"parse": []}}
    if config.telegram:
        result["telegram"] = {"text": html, "parse_mode": "HTML"}
    return result


def run(config: Config, dry_run: bool = False, scheduled: bool = False,
        path: Path = state.HISTORY, now: datetime | None = None) -> int:
    """Fetch and optionally send the digest without modifying release state."""
    now = now or datetime.now(timezone.utc)
    if not config.digest_enabled:
        log.info("Weekly digest disabled in config.")
        return 0
    if scheduled and DAYS[now.astimezone(timezone.utc).weekday()] != config.digest_day:
        log.info("Not the configured digest day (UTC).")
        return 0
    rows = recent(state.load_history(path), now)
    if not rows:
        log.info("No successful releases recorded in the last 7 days; no digest sent.")
        return 0
    try:
        key = os.environ.get("YOUTUBE_API_KEY", "")
        if not key:
            raise ValueError("YOUTUBE_API_KEY is required for the digest")
        stats = fetch_statistics([row["video_id"] for row in rows], key)
    except (HttpError, ValueError) as exc:
        log.error("Digest failed: %s", exc)
        if not dry_run:
            alerts.notify("weekly-digest", "YouTube statistics", exc)
        return 1
    bodies = payloads(config, rank(rows, stats))
    if dry_run:
        for platform, body in bodies.items():
            print(f"{platform}: {json.dumps(body, ensure_ascii=False, indent=2)}")
        return 0
    successful, failed = delivery.publish("weekly-digest", bodies, os.environ.get("DISCORD_WEBHOOK_URL", ""))
    log.info("Digest sent to %s", ", ".join(successful) or "no platforms")
    return 1 if failed else 0
