"""Core crawler orchestration, deadline filtering, and periodic scheduling."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from threading import Event
from typing import Protocol

from job_crawler.deadlines import is_deadline_expired
from job_crawler.filters import matches_tags, normalize_tags
from job_crawler.models import JobListing, utc_now_iso
from job_crawler.sources.base import JobSource, SourceFetchError

logger = logging.getLogger(__name__)
FETCH_INTERVALS = {"remotive": 21600, "jobicy": 3600}


class JobStoreProtocol(Protocol):
    """Minimal storage interface supported by JobCrawler."""

    @property
    def known_count(self) -> int: ...


@dataclass
class CrawlSummary:
    """Summary metrics for a single crawl cycle."""

    fetched_count: int = 0
    expired_filtered_count: int = 0
    filtered_count: int = 0
    new_count: int = 0
    updated_count: int = 0
    expired_purged_count: int = 0
    errors: list[str] = field(default_factory=list)


class JobCrawler:
    """Fetches, filters (tags + deadlines), deduplicates, and persists remote job listings."""

    def __init__(
        self,
        sources: Sequence[JobSource],
        store: JobStoreProtocol,
        tags: Sequence[str] | None = None,
    ) -> None:
        self.sources = list(sources)
        self.store = store
        self.tags = normalize_tags(tags)

    def run_once(self) -> CrawlSummary:
        """Execute a single crawl across all configured sources."""
        started_at = utc_now_iso()
        summary = CrawlSummary()
        source_names = [source.name for source in self.sources]
        logger.info(
            "Starting crawl cycle (sources=%d, tags=%s, known_jobs=%d)",
            len(source_names),
            self.tags or "all",
            self.store.known_count,
        )

        collected: list[JobListing] = []
        expired: list[JobListing] = []
        for source in self.sources:
            interval = FETCH_INTERVALS.get(source.name)
            if interval and hasattr(self.store, "claim_source") and not self.store.claim_source(source.name, interval):
                continue
            try:
                source_listings = source.fetch_jobs()
            except SourceFetchError as exc:
                msg = f"{source.name}: {exc}"
                logger.error("Source fetch failed: %s", msg)
                summary.errors.append(msg)
                continue
            except Exception as exc:  # pragma: no cover - defensive guard
                msg = f"{source.name}: unexpected error: {exc}"
                logger.exception("Unexpected error fetching from %s", source.name)
                summary.errors.append(msg)
                continue

            summary.fetched_count += len(source_listings)
            logger.info("Fetched %d jobs from %s", len(source_listings), source.name)

            # Filter out expired opportunities; retain unknown deadlines with deadline_status='unknown'.
            active_listings: list[JobListing] = []
            for job in source_listings:
                if is_deadline_expired(job.application_deadline):
                    summary.expired_filtered_count += 1
                    expired.append(job)
                    continue
                job.deadline_status = "known" if job.application_deadline else "unknown"
                active_listings.append(job)

            if self.tags:
                matched = [job for job in active_listings if matches_tags(job, self.tags)]
                logger.info(
                    "Tag filter (%s) matched %d/%d active jobs from %s",
                    ",".join(self.tags),
                    len(matched),
                    len(active_listings),
                    source.name,
                )
            else:
                matched = active_listings

            summary.filtered_count += len(matched)
            collected.extend(matched)

        if hasattr(self.store, "upsert_jobs"):
            if hasattr(self.store, "remove_expired_jobs"):
                self.store.remove_expired_jobs(expired)
            upsert_result = self.store.upsert_jobs(collected)
            new_listings = upsert_result.inserted
            summary.updated_count = upsert_result.updated_count
            if hasattr(self.store, "purge_expired"):
                summary.expired_purged_count = self.store.purge_expired()
        else:
            new_listings = self.store.save_new(collected)  # type: ignore[attr-defined]

        summary.new_count = len(new_listings)

        for listing in new_listings:
            logger.info(
                "New job discovered [%s:%s] %s @ %s [deadline=%s:%s] (%s)",
                listing.source,
                listing.id,
                listing.title,
                listing.company or "Unknown company",
                listing.deadline_status,
                listing.application_deadline or "none",
                listing.apply_url or listing.url,
            )

        finished_at = utc_now_iso()
        if hasattr(self.store, "record_crawl_run"):
            self.store.record_crawl_run(
                started_at=started_at,
                finished_at=finished_at,
                sources=source_names,
                fetched_count=summary.fetched_count,
                expired_filtered_count=summary.expired_filtered_count,
                inserted_count=summary.new_count,
                updated_count=summary.updated_count,
                expired_purged_count=summary.expired_purged_count,
                errors_count=len(summary.errors),
            )

        logger.info(
            "Crawl cycle finished: fetched=%d, expired_filtered=%d, matched=%d, "
            "new=%d, updated=%d, purged=%d, total_stored=%d, errors=%d",
            summary.fetched_count,
            summary.expired_filtered_count,
            summary.filtered_count,
            summary.new_count,
            summary.updated_count,
            summary.expired_purged_count,
            self.store.known_count,
            len(summary.errors),
        )
        return summary

    def run_forever(
        self,
        interval_seconds: int,
        stop_event: Event | None = None,
    ) -> None:
        """Run crawl cycles periodically until stop_event is set."""
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be a positive integer")

        stopper = stop_event or Event()
        logger.info("Periodic crawler started (interval=%ds)", interval_seconds)
        while not stopper.is_set():
            self.run_once()
            if stopper.wait(interval_seconds):
                break
        logger.info("Periodic crawler stopped")
