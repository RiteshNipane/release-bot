"""Command line interface."""
import argparse
import logging
import os
import sys
from pathlib import Path

from bot import ai, approval, digest, pipeline
from bot.config import MODES, TONES, Config, ConfigError, load_config, load_env
from bot.log import setup_logging
from bot.state import StateError

log = logging.getLogger("bot")

def build_parser() -> argparse.ArgumentParser:
    """Define every command and flag."""
    parser = argparse.ArgumentParser(prog="python -m bot", description="Announce new YouTube uploads.")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="check feeds and process new videos")
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--mode", choices=MODES)

    sub.add_parser("bootstrap", help="mark current feed entries as posted")

    gen = sub.add_parser("generate", help="title, description and hashtag ideas")
    gen.add_argument("topic")
    gen.add_argument("--tone", choices=TONES, default="cinematic")

    sub.add_parser("pending", help="list queued drafts")

    approve = sub.add_parser("approve", help="post a queued draft")
    target = approve.add_mutually_exclusive_group(required=True)
    target.add_argument("id", nargs="?")
    target.add_argument("--all", action="store_true")

    sub.add_parser("reject", help="discard a queued draft").add_argument("id")
    stats = sub.add_parser("digest", help="weekly stats summary")
    stats.add_argument("--dry-run", action="store_true")
    stats.add_argument("--scheduled", action="store_true", help="respect the configured UTC weekday")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point; returns the process exit code."""
    args = build_parser().parse_args(argv)
    load_env()
    setup_logging(args.verbose)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # emoji titles on Windows
    try:
        config = load_config(args.config)
        if args.command == "bootstrap":
            return pipeline.bootstrap(config)
        if args.command == "run":
            return _run(config, args)
        if args.command == "generate":
            return _generate(config, args)
        if args.command == "pending":
            return approval.list_pending()
        if args.command == "approve":
            return approval.approve(args.id, args.all)
        if args.command == "digest":
            return digest.run(config, dry_run=args.dry_run, scheduled=args.scheduled)
        if args.command == "reject":
            return approval.reject(args.id)
    except (ConfigError, StateError) as exc:
        log.error("%s", exc)
        return 2
    return 1


def _generate(config: Config, args: argparse.Namespace) -> int:
    """Print title, description and hashtag ideas."""
    try:
        result = ai.ideas(args.topic, args.tone, config.ai_max_retries)
    except ai.AIError as exc:
        log.error("Could not generate ideas: %s", exc)
        return 1
    print("Titles:")
    for number, title in enumerate(result.titles, 1):
        print(f"  {number}. {title}")
    print(f"\nDescription:\n{result.description}\n\n{' '.join(result.hashtags)}")
    return 0


def _run(config: Config, args: argparse.Namespace) -> int:
    """Run in the configured mode, allowing a CLI override."""
    mode = args.mode or config.mode
    return pipeline.run(config, os.environ.get("DISCORD_WEBHOOK_URL", ""),
                        dry_run=args.dry_run, mode=mode)
