"""Command-line interface for the remote job crawler."""

from __future__ import annotations

import argparse
import json
import os
import signal
from pathlib import Path
from threading import Event

from job_crawler.crawler import JobCrawler
from job_crawler.database import SqliteJobStore
from job_crawler.logging_config import configure_logging
from job_crawler.sources.registry import build_sources

DEFAULT_INTERVAL_SECONDS = 900  # 15 minutes (within 15-20 minute schedule)


def _parse_csv_list(raw_values: list[str] | None, env_value: str | None) -> list[str]:
    values: list[str] = []
    if raw_values:
        for entry in raw_values:
            values.extend(part.strip() for part in entry.split(","))
    elif env_value:
        values.extend(part.strip() for part in env_value.split(","))
    return [value for value in values if value]


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="job-crawler",
        description=(
            "Collect remote job listings from free APIs and RSS feeds, "
            "filter expired deadlines, and store in a persistent SQLite database."
        ),
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single crawl cycle and exit (useful for cron or systemd timers).",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Print database statistics as JSON and exit.",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=int(os.environ.get("CRAWL_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS)),
        help=(
            "Seconds between crawl cycles in periodic mode "
            f"(default: {DEFAULT_INTERVAL_SECONDS}s / 15m or CRAWL_INTERVAL_SECONDS)."
        ),
    )
    parser.add_argument(
        "--tags",
        action="append",
        help="Optional tag filter (comma-separated or repeated, e.g. --tags python,backend).",
    )
    parser.add_argument(
        "--sources",
        action="append",
        help="Optional comma-separated source names to enable (default: all built-in sources).",
    )
    parser.add_argument(
        "--rss-url",
        action="append",
        help="Additional RSS/Atom seed feed URL to crawl (repeatable).",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(os.environ.get("DATA_DIR", "data")),
        help="Directory for jobs.db and crawler.log (default: data).",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Optional custom SQLite database path (default: <data-dir>/jobs.db).",
    )
    parser.add_argument(
        "--log-level",
        default=os.environ.get("LOG_LEVEL", "INFO"),
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging verbosity (default: INFO).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=15.0,
        help="HTTP request timeout in seconds (default: 15.0).",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Maximum retry attempts on failed HTTP requests (default: 3).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.interval <= 0:
        parser.error("--interval must be a positive integer")

    data_dir: Path = args.data_dir
    db_path: Path = args.db_path or (data_dir / "jobs.db")
    store = SqliteJobStore(db_path)

    try:
        if args.stats:
            print(json.dumps(store.get_stats(), indent=2))
            return 0

        configure_logging(data_dir / "crawler.log", level=args.log_level)

        tags = _parse_csv_list(args.tags, os.environ.get("CRAWL_TAGS"))
        enabled_sources = _parse_csv_list(args.sources, os.environ.get("CRAWL_SOURCES"))
        sources = build_sources(
            enabled_names=enabled_sources or None,
            extra_rss_urls=args.rss_url,
            timeout=args.timeout,
            max_retries=args.max_retries,
        )
        crawler = JobCrawler(sources=sources, store=store, tags=tags)

        if args.once:
            summary = crawler.run_once()
            return 1 if summary.errors and summary.fetched_count == 0 else 0

        stop_event = Event()

        def _handle_signal(signum: int, _frame: object) -> None:
            stop_event.set()

        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)

        crawler.run_forever(interval_seconds=args.interval, stop_event=stop_event)
        return 0
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
