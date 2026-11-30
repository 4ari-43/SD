"""Append-only JSONL persistence with ID-based deduplication."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from job_crawler.models import JobListing, utc_now_iso

logger = logging.getLogger(__name__)


class JsonlJobStore:
    """Stores deduplicated job listings in an append-only JSONL file."""

    def __init__(self, file_path: Path | str) -> None:
        self.file_path = Path(file_path)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self._seen_keys: set[tuple[str, str]] = set()
        self._load_existing_ids()

    @property
    def known_count(self) -> int:
        """Return the number of unique jobs already persisted."""
        return len(self._seen_keys)

    def _load_existing_ids(self) -> None:
        if not self.file_path.exists():
            return

        loaded = 0
        with self.file_path.open("r", encoding="utf-8") as handle:
            for line_num, line in enumerate(handle, start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    record = json.loads(stripped)
                except json.JSONDecodeError:
                    logger.warning(
                        "Skipping malformed JSON line %d in %s",
                        line_num,
                        self.file_path,
                    )
                    continue
                job_id = record.get("id")
                if job_id is None:
                    continue
                source = str(record.get("source", "remoteok"))
                self._seen_keys.add((source, str(job_id)))
                loaded += 1

        logger.debug("Loaded %d existing job IDs from %s", loaded, self.file_path)

    def save_new(self, listings: list[JobListing]) -> list[JobListing]:
        """Append only previously unseen listings to the JSONL file."""
        new_listings: list[JobListing] = []
        timestamp = utc_now_iso()

        for listing in listings:
            key = listing.dedup_key
            if key in self._seen_keys:
                continue
            if not listing.first_seen_at:
                listing.first_seen_at = timestamp
            self._seen_keys.add(key)
            new_listings.append(listing)

        if not new_listings:
            return []

        with self.file_path.open("a", encoding="utf-8") as handle:
            for listing in new_listings:
                handle.write(json.dumps(listing.to_dict(), ensure_ascii=False) + "\n")
            handle.flush()

        return new_listings
