"""Manual check: show the newest video in all three tones. Sends nothing."""
from pathlib import Path

from bot import ai
from bot.config import TONES, load_config, load_env
from bot.feed import fetch_videos

load_env()
video = fetch_videos(load_config(Path("config.yaml")).channels[0].channel_id)[0]
print(video.title)
for tone in TONES:
    try:
        result = ai.announce(video, tone)
        print(f"\n[{tone}] {result.text} {' '.join(result.hashtags)}")
    except ai.AIError as exc:
        print(f"\n[{tone}] failed: {exc}")
