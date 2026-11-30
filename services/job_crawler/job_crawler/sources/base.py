"""Abstract base interface for job sources."""

from __future__ import annotations

from abc import ABC, abstractmethod

from job_crawler.models import JobListing


class SourceFetchError(RuntimeError):
    """Raised when a job source fails to fetch or parse listings."""


class JobSource(ABC):
    """Base class for pluggable free job listing sources."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Short identifier for this job source (used for attribution and deduplication)."""

    @abstractmethod
    def fetch_jobs(self) -> list[JobListing]:
        """Fetch and normalize current job listings from the source."""
