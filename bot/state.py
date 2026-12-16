"""Persist which videos have been posted."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

POSTED = Path("data/posted.json")


class StateError(Exception):
    """The state file is unreadable."""


def load_posted(path: Path = POSTED) -> dict[str, str] | None:
    """Return {video_id: timestamp}, or None if there is no state yet."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError) as exc:
        # Treating a damaged file as empty would repost everything.
        raise StateError(f"Cannot read {path}: {exc}") from None
    if not isinstance(data, dict):
        raise StateError(f"{path} must contain a JSON object")
    return data


def mark(posted: dict[str, str], video_id: str) -> None:
    """Record a video as posted."""
    posted.setdefault(video_id, datetime.now(timezone.utc).isoformat(timespec="seconds"))


def load_cache(path: Path) -> dict[str, bool]:
    """Return the Shorts cache. It can be rebuilt, so damage is not fatal."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def save_posted(posted: dict[str, str], path: Path = POSTED) -> None:
    """Write atomically so a crash cannot leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(posted, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def load_pending(path: Path = Path("data/pending.json")) -> dict:
    """Read the draft queue; refuse damaged state rather than silently lose drafts."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        raise StateError(f"Cannot read {path}") from None
    if not isinstance(data, dict) or any(
        not isinstance(draft, dict) or draft.get("id") != key
        or not isinstance(draft.get("video_id"), str)
        or not isinstance(draft.get("title"), str)
        or not isinstance(draft.get("payloads"), dict) or not draft["payloads"]
        or any(p not in {"discord", "telegram"} or not isinstance(b, dict)
               for p, b in draft["payloads"].items())
        for key, draft in data.items()
    ):
        raise StateError(f"Invalid draft queue in {path}")
    return data


def save_pending(pending: dict, path: Path = Path("data/pending.json")) -> None:
    """Atomically persist the draft queue."""
    save_posted(pending, path)


HISTORY = Path("docs/history.json")


def history_path(state_path: Path) -> Path:
    """Use docs/ beside data/; custom flat state directories stay isolated."""
    parent = state_path.parent
    return parent.parent / "docs/history.json" if parent.name == "data" else parent / "history.json"


def load_history(path: Path = HISTORY) -> list[dict]:
    """Read successful deliveries, refusing damaged or malformed history."""
    if not path.exists():
        return []
    try:
        rows = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list):
            raise ValueError
        for row in rows:
            if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in
                    ("video_id", "title", "link", "kind", "tone", "announcement", "timestamp")):
                raise ValueError
            if (datetime.fromisoformat(row["timestamp"]).tzinfo is None
                    or not isinstance(row.get("ai_fallback"), bool)
                    or not isinstance(row.get("platforms"), list)
                    or not row["platforms"]
                    or any(p not in ("discord", "telegram") for p in row["platforms"])):
                raise ValueError
        return rows
    except (ValueError, OSError, TypeError):
        raise StateError(f"Invalid history in {path}; restore it before posting") from None


def record_delivery(draft: dict, platforms: list[str], path: Path = HISTORY) -> None:
    """Append one actual delivery, never a preview, rejection or bootstrap entry."""
    from bot.log import redact

    rows = load_history(path)
    row = {key: redact(str(draft.get(key, ""))) for key in
           ("video_id", "title", "link", "kind", "tone", "announcement")}
    row.update(platforms=list(platforms), ai_fallback=bool(draft.get("ai_fallback")),
               hashtags=[redact(str(tag)) for tag in draft.get("hashtags", [])],
               timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    rows.append(row)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, path)
    except OSError:
        raise StateError(f"Could not save history in {path}") from None
