"""Fetch a channel's RSS feed, optionally falling back to the Data API."""
import logging
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime

from bot.http import HttpError, request

log = logging.getLogger("bot.feed")
FEED_URL = "https://www.youtube.com/feeds/videos.xml"
UPLOADS_API = "https://www.googleapis.com/youtube/v3/playlistItems"
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


@dataclass(frozen=True)
class Video:
    id: str
    title: str
    description: str
    link: str
    thumbnail: str
    published: datetime


def parse_feed(xml: bytes) -> list[Video]:
    """Return the feed's videos, newest first. Broken entries are skipped."""
    videos = []
    for entry in ET.fromstring(xml).findall("atom:entry", NS):
        try:
            video_id = entry.findtext("yt:videoId", "", NS)
            if not video_id:
                raise ValueError("no video id")
            link = entry.find("atom:link[@rel='alternate']", NS)
            thumb = entry.find("media:group/media:thumbnail", NS)
            videos.append(Video(
                id=video_id,
                title=entry.findtext("atom:title", "", NS),
                description=entry.findtext("media:group/media:description", "", NS),
                link=link.get("href") if link is not None else f"https://www.youtube.com/watch?v={video_id}",
                thumbnail=thumb.get("url", "") if thumb is not None else "",
                published=datetime.fromisoformat(entry.findtext("atom:published", "", NS)),
            ))
        except ValueError as exc:
            log.warning("Skipping a broken feed entry: %s", exc)
    return sorted(videos, key=lambda v: v.published, reverse=True)


def fetch_api_videos(channel_id: str, key: str) -> list[Video]:
    """Fetch recent public uploads from the channel's uploads playlist.

    The standard uploads playlist uses UU in place of the channel ID's UC.
    Only public entries with a real publication timestamp are eligible.
    """
    try:
        items = request("GET", UPLOADS_API, params={
            "part": "snippet,contentDetails,status",
            "playlistId": "UU" + channel_id[2:],
            "maxResults": 15,
            "key": key,
        }).json()["items"]
        if not isinstance(items, list):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HttpError("Malformed YouTube uploads response") from None

    videos = []
    for item in items:
        try:
            if item["status"]["privacyStatus"] != "public":
                continue
            details = item["contentDetails"]
            snippet = item["snippet"]
            video_id = details["videoId"]
            if not isinstance(video_id, str) or not video_id:
                raise ValueError
            published = datetime.fromisoformat(details["videoPublishedAt"])
            if published.tzinfo is None:
                raise ValueError
            thumbnails = snippet.get("thumbnails", {})
            thumb = next((thumbnails[size]["url"] for size in
                          ("high", "medium", "default", "standard", "maxres")
                          if size in thumbnails and thumbnails[size].get("url")), "")
            videos.append(Video(
                id=video_id, title=snippet["title"],
                description=snippet.get("description", ""),
                link=f"https://www.youtube.com/watch?v={video_id}",
                thumbnail=thumb, published=published,
            ))
        except (ValueError, TypeError, KeyError, AttributeError):
            log.warning("Skipping incomplete YouTube uploads API entry")
    return sorted(videos, key=lambda v: v.published, reverse=True)


def fetch_videos(channel_id: str) -> list[Video]:
    """Prefer RSS; use the uploads API only on an empty or failed feed."""
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    try:
        videos = parse_feed(request("GET", FEED_URL, params={"channel_id": channel_id}).content)
    except (HttpError, ET.ParseError):
        if not key:
            raise
        log.warning("RSS unavailable for %s; trying YouTube Data API", channel_id)
    else:
        if videos or not key:
            return videos
        log.info("RSS empty for %s; trying YouTube Data API", channel_id)
    videos = fetch_api_videos(channel_id, key)
    log.info("YouTube Data API fallback found %d public videos for %s", len(videos), channel_id)
    return videos
