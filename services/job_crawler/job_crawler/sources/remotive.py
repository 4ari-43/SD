"""Remotive free public JSON API job source."""

from __future__ import annotations

from typing import Any

from job_crawler.deadlines import extract_deadline_from_text, normalize_deadline
from job_crawler.models import JobListing
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.sources.http import HttpClient

REMOTIVE_API_URL = "https://remotive.com/api/remote-jobs"


class RemotiveSource(JobSource):
    """Job source backed by Remotive's public remote jobs JSON API."""

    def __init__(
        self,
        api_url: str = REMOTIVE_API_URL,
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
        return "remotive"

    def fetch_jobs(self) -> list[JobListing]:
        payload = self._client.get_json(self.api_url, source_name=self.name)
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise SourceFetchError("Unexpected payload structure from Remotive API")

        listings: list[JobListing] = []
        for item in payload["jobs"]:
            if not isinstance(item, dict):
                continue
            listing = self._parse_item(item)
            if listing is not None:
                listings.append(listing)
        return listings

    def _parse_item(self, item: dict[str, Any]) -> JobListing | None:
        raw_id = item.get("id")
        title = str(item.get("title") or "").strip()
        if raw_id is None or not title:
            return None

        url = str(item.get("url") or "").strip()
        raw_tags = item.get("tags") or []
        tags = [str(tag).strip() for tag in raw_tags if str(tag).strip()]
        category = str(item.get("category") or "").strip()
        if category and category not in tags:
            tags.append(category)

        salary = str(item.get("salary") or "").strip() or None
        description = str(item.get("description") or "").strip()
        deadline = (
            normalize_deadline(item.get("deadline") or item.get("expiry_date"))
            or extract_deadline_from_text(description)
        )

        return JobListing(
            id=str(raw_id).strip(),
            source=self.name,
            title=title,
            company=str(item.get("company_name") or "").strip(),
            location=str(item.get("candidate_required_location") or "").strip() or "Remote",
            tags=tags,
            salary=salary,
            description=description,
            posted_at=str(item.get("publication_date") or "").strip(),
            application_deadline=deadline,
            url=url,
            apply_url=url,
        )
