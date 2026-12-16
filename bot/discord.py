"""Format and send Discord webhook messages."""
import json

from bot.feed import Video
from bot.http import request

COLORS = {"video": 0x5865F2, "short": 0xED4245}


def plain_message(video: Video) -> str:
    """Preserve the link even when the title needs shortening."""
    tail = f" {video.link}"
    return f"New video: {video.title}"[:max(0, 2000 - len(tail))] + tail


def payload(video: Video, text: str, hashtags: tuple[str, ...], kind: str,
            fallback: bool = False) -> dict:
    """Build the exact public webhook payload, without credentials."""
    result = {"allowed_mentions": {"parse": []}}
    if fallback:
        return {**result, "content": plain_message(video)}
    embed = {"title": video.title[:256] or "New video", "url": video.link,
             "description": text[:4096], "color": COLORS[kind],
             "footer": {"text": " ".join(hashtags)[:2048]},
             "author": {"name": "YouTube Short" if kind == "short" else "New upload"}}
    # Keep the aggregate embed text within Discord's 6000-character limit.
    remaining = 6000 - len(embed["title"]) - len(embed["footer"]["text"]) - len(embed["author"]["name"])
    embed["description"] = embed["description"][:remaining]
    if video.thumbnail:
        embed["thumbnail"] = {"url": video.thumbnail}
    return {**result, "embeds": [embed]}


def send(webhook_url: str, content: dict | str) -> None:
    """Post a prepared payload or a plain alert, with mentions disabled."""
    if not webhook_url:
        raise ValueError("DISCORD_WEBHOOK_URL is not set")
    body = {"content": content} if isinstance(content, str) else content
    request("POST", webhook_url, json={**body, "allowed_mentions": {"parse": []}})


def send_preview(webhook_url: str, draft: dict) -> None:
    """Show the Discord embed and attach the complete public payloads for review."""
    if not webhook_url:
        raise ValueError("DISCORD_ADMIN_WEBHOOK_URL is not set")
    public = draft["payloads"]
    discord_body = public.get("discord", {})
    content = f"Pending release `{draft['id']}` — review attached exact payloads.\nApprove: `python -m bot approve {draft['id']}`"
    if "telegram" in public:
        content += "\nTelegram HTML is included in the attachment."
    body = {"content": content, "allowed_mentions": {"parse": []},
            "attachments": [{"id": 0, "filename": "preview.json"}]}
    if "embeds" in discord_body:
        body["embeds"] = discord_body["embeds"]
    request("POST", webhook_url, data={"payload_json": json.dumps(body)},
            files={"files[0]": ("preview.json", json.dumps(public, indent=2, ensure_ascii=False).encode("utf-8"), "application/json")})
