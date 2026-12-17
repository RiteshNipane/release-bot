"""Orchestrate a run."""
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bot import ai, alerts, approval, delivery, shorts, state
from bot.config import Channel, Config
from bot.feed import Video, fetch_videos

log = logging.getLogger("bot.pipeline")


def _fetch_all(config: Config) -> tuple[list[tuple[Video, Channel]], int]:
    """Fetch every channel; one bad feed does not stop the others."""
    videos, failures = [], 0
    for channel in config.channels:
        try:
            videos += [(video, channel) for video in fetch_videos(channel.channel_id)]
        except Exception as exc:
            log.error("Feed failed for %s: %s", channel.name, exc)
            failures += 1
    return videos, failures


def bootstrap(config: Config, path: Path = state.POSTED) -> int:
    """Mark everything currently in the feeds as posted, sending nothing."""
    videos, failures = _fetch_all(config)
    if failures:
        log.error("Nothing saved, because a feed failed. Run bootstrap again.")
        return 1
    posted = state.load_posted(path) or {}
    for video, _ in videos:
        state.mark(posted, video.id)
    state.save_posted(posted, path)
    log.info("Bootstrapped: %d videos marked as posted.", len(videos))
    return 0


def _kind(config: Config, video: Video, cache: dict[str, bool]) -> str:
    """'short' or 'video', remembering definite answers."""
    if not config.shorts_enabled:
        return "video"
    if video.id not in cache:
        result = shorts.is_short(video.id)
        if result is None:
            return "video"
        cache[video.id] = result
    return "short" if cache[video.id] else "video"


def _compose(config: Config, video: Video, tone: str, kind: str,
             dry_run: bool) -> tuple[str, tuple[str, ...], bool] | None:
    """Compose text and track whether the AI fallback was used."""
    try:
        result = ai.announce(video, tone, kind, config.ai_max_retries)
    except Exception as exc:
        if not dry_run:
            alerts.notify(video.id, "AI", exc)
        if not config.ai_fallback_to_plain:
            log.error("AI failed for %s: %s", video.id, exc)
            return None
        log.warning("AI failed for %s (%s); using plain message (ai_fallback).", video.id, exc)
        return f"New video: {video.title} {video.link}", (), True
    return result.text, result.hashtags, False


def run(config: Config, webhook_url: str, dry_run: bool = False,
        path: Path = state.POSTED, mode: str | None = None) -> int:
    """Process fresh videos oldest first; manual mode queues immutable drafts."""
    mode = mode or config.mode
    pending_path = path.with_name("pending.json")
    pending = state.load_pending(pending_path)
    posted = state.load_posted(path)
    if posted is None:
        log.warning("First run: marking the backlog as posted instead of sending it.")
        if dry_run:
            log.info("Dry run: nothing sent or saved.")
            return 0
        return bootstrap(config, path)

    history = state.history_path(path)
    if mode == "auto" and not dry_run:
        state.load_history(history)  # fail before sending if history is damaged

    # Recover a queued video if a previous run stopped before marking it posted.
    for draft in pending.values():
        if draft["video_id"] not in posted:
            state.mark(posted, draft["video_id"])
            if not dry_run:
                state.save_posted(posted, path)
    videos, failures = _fetch_all(config)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=config.max_age_hours)
    cache_path = path.with_name("shorts.json")
    cache = state.load_cache(cache_path)
    sent = old = 0
    attempted: set[str] = set()
    for video, channel in sorted(videos, key=lambda pair: pair[0].published):
        if video.id in posted or video.id in attempted:
            continue
        if video.published < cutoff:
            old += 1
            continue
        # Overlapping channel entries must not replay a failed/uncertain delivery
        # during the same run. Unconfirmed releases remain eligible next run.
        attempted.add(video.id)
        kind = _kind(config, video, cache)
        if not dry_run:
            state.save_posted(cache, cache_path)
        composed = _compose(config, video, channel.tone, kind, dry_run)
        if composed is None:
            failures += 1
            continue
        text, hashtags, fallback = composed
        payloads = delivery.prepare(config, video, text, hashtags, kind, fallback)
        draft = {"id": approval.draft_id(video.id, pending), "video_id": video.id,
                 "title": video.title, "link": video.link, "kind": kind,
                 "tone": channel.tone, "announcement": text, "hashtags": list(hashtags),
                 "ai_fallback": fallback, "payloads": payloads}
        if dry_run:
            print(f"[dry-run] {mode} ({kind}, {channel.tone}): {video.title}")
            for platform, body in payloads.items():
                print(f"{platform}: {json.dumps(body, ensure_ascii=False, indent=2)}")
        elif mode == "manual":
            if not approval.queue(draft, pending, pending_path):
                failures += 1
                continue
        else:
            successful, failed = delivery.publish(video.id, payloads, webhook_url)
            failures += failed
            if not successful:
                continue
            log.info("Posted %s to %s (ai_fallback=%s)", video.id, ", ".join(successful), fallback)
        state.mark(posted, video.id)
        if not dry_run:
            state.save_posted(posted, path)
        if not dry_run and mode == "auto":
            try:
                state.record_delivery(draft, successful, history)
            except state.StateError as exc:
                log.error("Posted %s but history could not be saved: %s", video.id, exc)
                alerts.notify(video.id, "history", exc)
                failures += 1
        sent += 1
    log.info("Done: %d %s, %d too old, %d failed stages.",
             sent, "would process" if dry_run else "queued" if mode == "manual" else "posted", old, failures)
    return 1 if failures else 0
