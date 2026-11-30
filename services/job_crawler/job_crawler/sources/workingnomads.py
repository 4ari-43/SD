"""Working Nomads free public JSON API job source."""

from __future__ import annotations

import hashlib
from typing import Any

from job_crawler.deadlines import extract_deadline_from_text, normalize_deadline
from job_crawler.models import JobListing
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.sources.http import HttpClient

WORKINGNOMADS_API_URL = "https://www.workingnomads.com/api/exposed_jobs/"


class WorkingNomadsSource(JobSource):
    """Job source backed by Working Nomads' public exposed_jobs JSON API."""

    def __init__(
        self,
        api_url: str = WORKINGNOMADS_API_URL,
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
        return "workingnomads"

    def fetch_jobs(self) -> list[JobListing]:
        payload = self._client.get_json(self.api_url, source_name=self.name)
        if not isinstance(payload, list):
            raise SourceFetchError("Unexpected payload structure from Working Nomads API")

        listings: list[JobListing] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            listing = self._parse_item(item)
            if listing is not None:
                listings.append(listing)
        return listings

    def _parse_item(self, item: dict[str, Any]) -> JobListing | None:
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        if not title or not url:
            return None

        raw_id = item.get("id") or hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        raw_tags = item.get("tags") or ""
        if isinstance(raw_tags, str):
            tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
        elif isinstance(raw_tags, list):
            tags = [str(t).strip() for t in raw_tags if str(t).strip()]
        else:
            tags = []

        category = str(item.get("category_name") or "").strip()
        if category and category not in tags:
            tags.append(category)

        description = str(item.get("description") or "").strip()
        deadline = (
            normalize_deadline(item.get("expiry_date") or item.get("deadline"))
            or extract_deadline_from_text(description)
        )

        return JobListing(
            id=str(raw_id).strip(),
            source=self.name,
            title=title,
            company=str(item.get("company_name") or "").strip(),
            location=str(item.get("location") or "").strip() or "Remote",
            tags=tags,
            salary=None,
            description=description,
            posted_at=str(item.get("pub_date") or "").strip(),
            application_deadline=deadline,
            url=url,
            apply_url=url,
        )
