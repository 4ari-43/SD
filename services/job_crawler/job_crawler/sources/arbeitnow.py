"""Arbeitnow free public JSON API job source."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from job_crawler.deadlines import extract_deadline_from_text, normalize_deadline
from job_crawler.models import JobListing
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.sources.http import HttpClient

ARBEITNOW_API_URL = "https://www.arbeitnow.com/api/job-board-api"


class ArbeitnowSource(JobSource):
    """Job source backed by Arbeitnow's free public job board API (remote jobs only)."""

    def __init__(
        self,
        api_url: str = ARBEITNOW_API_URL,
        timeout: float = 15.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        client: HttpClient | None = None,
    ) -> None:
        self.api_url = api_url
        self._client = client or HttpClient(
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
        )

    @property
    def name(self) -> str:
        return "arbeitnow"

    def fetch_jobs(self) -> list[JobListing]:
        payload = self._client.get_json(self.api_url, source_name=self.name)
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise SourceFetchError("Unexpected payload structure from Arbeitnow API")

        listings: list[JobListing] = []
        for item in payload["data"]:
            if not isinstance(item, dict):
                continue
            listing = self._parse_item(item)
            if listing is not None:
                listings.append(listing)
        return listings

    def _parse_item(self, item: dict[str, Any]) -> JobListing | None:
        slug = str(item.get("slug") or "").strip()
        title = str(item.get("title") or "").strip()
        if not slug or not title:
            return None

        tags = [str(t).strip() for t in (item.get("tags") or []) if str(t).strip()]
        is_remote = bool(item.get("remote")) or any(
            "remote" in t.lower() for t in tags
        )
        if not is_remote:
            return None

        posted_at = ""
        created_at = item.get("created_at")
        if created_at is not None:
            try:
                dt = datetime.fromtimestamp(float(created_at), tz=timezone.utc)
                posted_at = dt.isoformat().replace("+00:00", "Z")
            except (TypeError, ValueError, OSError):
                posted_at = str(created_at)

        url = str(item.get("url") or "").strip()
        description = str(item.get("description") or "").strip()
        deadline = (
            normalize_deadline(item.get("deadline"))
            or extract_deadline_from_text(description)
        )

        return JobListing(
            id=slug,
            source=self.name,
            title=title,
            company=str(item.get("company_name") or "").strip(),
            location=str(item.get("location") or "").strip() or "Remote",
            tags=tags,
            salary=None,
            description=description,
            posted_at=posted_at,
            application_deadline=deadline,
            url=url,
            apply_url=url,
        )
