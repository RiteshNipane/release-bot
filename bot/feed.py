"""Fetch and parse a channel's RSS (Atom) feed."""
import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime

from bot.http import request

log = logging.getLogger("bot.feed")
FEED_URL = "https://www.youtube.com/feeds/videos.xml"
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


def fetch_videos(channel_id: str) -> list[Video]:
    """Download and parse one channel's feed."""
    return parse_feed(request("GET", FEED_URL, params={"channel_id": channel_id}).content)
