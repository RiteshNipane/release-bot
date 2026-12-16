"""Queue, list, approve and reject manual release drafts."""
import hashlib
import logging
import os
from pathlib import Path

from bot import alerts, delivery, discord, state

log = logging.getLogger("bot.approval")
PENDING = Path("data/pending.json")


def draft_id(video_id: str, pending: dict) -> str:
    """Generate a stable short ID, expanding it on a hash collision."""
    digest = hashlib.sha256(video_id.encode()).hexdigest()
    for length in range(8, 65, 4):
        key = digest[:length]
        if key not in pending or pending[key]["video_id"] == video_id:
            return key
    raise state.StateError("Could not allocate a draft ID")


def queue(draft: dict, pending: dict, path: Path) -> bool:
    """Send admin preview, then persist the draft; no public delivery occurs."""
    try:
        webhook = os.environ.get("DISCORD_ADMIN_WEBHOOK_URL", "")
        if webhook and webhook == os.environ.get("DISCORD_WEBHOOK_URL"):
            raise ValueError("Admin webhook must differ from the public webhook")
        discord.send_preview(webhook, draft)
    except Exception as exc:
        log.error("Admin preview failed for %s: %s", draft["video_id"], exc)
        alerts.notify(draft["video_id"], "admin preview", exc)
        return False
    pending[draft["id"]] = draft
    state.save_pending(pending, path)
    log.info("Queued %s: %s", draft["id"], draft["title"])
    return True


def list_pending(path: Path = PENDING) -> int:
    """List drafts without changing state."""
    pending = state.load_pending(path)
    if not pending:
        print("No pending drafts.")
    for key, draft in pending.items():
        print(f"{key} | {draft['title']} | {', '.join(draft['payloads'])}")
    return 0


def _ensure_queued_mark(draft: dict, path: Path) -> None:
    """Recover a missing posted marker before removing a queued draft."""
    posted_path = path.with_name("posted.json")
    posted = state.load_posted(posted_path) or {}
    if draft["video_id"] not in posted:
        state.mark(posted, draft["video_id"])
        state.save_posted(posted, posted_path)


def approve(target: str | None, all_drafts: bool = False, path: Path = PENDING) -> int:
    """Publish stored payloads, retaining drafts only if all platforms fail."""
    pending = state.load_pending(path)
    if not all_drafts and target not in pending:
        log.error("Unknown pending ID: %s", target)
        return 1
    history = state.history_path(path)
    state.load_history(history)
    keys = list(pending) if all_drafts else [target]
    failures = 0
    for key in keys:
        draft = pending[key]
        _ensure_queued_mark(draft, path)
        successful, failed = delivery.publish(draft["video_id"], draft["payloads"],
                                               os.environ.get("DISCORD_WEBHOOK_URL", ""))
        failures += failed
        if successful:
            del pending[key]
            state.save_pending(pending, path)
            log.info("Approved %s; posted to %s", key, ", ".join(successful))
            try:
                state.record_delivery(draft, successful, history)
            except state.StateError as exc:
                log.error("Approved %s but history could not be saved: %s", key, exc)
                alerts.notify(draft["video_id"], "history", exc)
                failures += 1
        else:
            log.warning("Draft %s retained; no platform succeeded", key)
    return 1 if failures else 0


def reject(target: str, path: Path = PENDING) -> int:
    """Discard a draft without allowing the feed watcher to requeue it."""
    pending = state.load_pending(path)
    if target not in pending:
        log.error("Unknown pending ID: %s", target)
        return 1
    _ensure_queued_mark(pending[target], path)
    del pending[target]
    state.save_pending(pending, path)
    log.info("Rejected %s", target)
    return 0
