"""The Muse free public JSON API job source."""

from __future__ import annotations

from typing import Any

from job_crawler.deadlines import extract_deadline_from_text, normalize_deadline
from job_crawler.models import JobListing
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.sources.http import HttpClient

THEMUSE_API_URL = "https://www.themuse.com/api/public/jobs?location=Flexible%20%2F%20Remote&page=0"


class TheMuseSource(JobSource):
    """Job source backed by The Muse's public jobs API (Flexible / Remote)."""

    def __init__(
        self,
        api_url: str = THEMUSE_API_URL,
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
        return "themuse"

    def fetch_jobs(self) -> list[JobListing]:
        payload = self._client.get_json(self.api_url, source_name=self.name)
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise SourceFetchError("Unexpected payload structure from The Muse API")

        listings: list[JobListing] = []
        for item in payload["results"]:
            if not isinstance(item, dict):
                continue
            listing = self._parse_item(item)
            if listing is not None:
                listings.append(listing)
        return listings

    def _parse_item(self, item: dict[str, Any]) -> JobListing | None:
        raw_id = item.get("id")
        title = str(item.get("name") or "").strip()
        if raw_id is None or not title:
            return None

        company_obj = item.get("company") or {}
        company = str(company_obj.get("name") or "").strip() if isinstance(company_obj, dict) else ""

        locations = [
            str(loc.get("name") or "").strip()
            for loc in (item.get("locations") or [])
            if isinstance(loc, dict) and loc.get("name")
        ]
        location = ", ".join(locations) or "Flexible / Remote"

        tags: list[str] = []
        for cat in item.get("categories") or []:
            if isinstance(cat, dict) and cat.get("name"):
                tags.append(str(cat["name"]).strip())
        for lvl in item.get("levels") or []:
            if isinstance(lvl, dict) and lvl.get("name"):
                tags.append(str(lvl["name"]).strip())

        refs = item.get("refs") or {}
        landing_page = str(refs.get("landing_page") or "").strip() if isinstance(refs, dict) else ""
        description = str(item.get("contents") or "").strip()
        deadline = (
            normalize_deadline(item.get("expiration_date"))
            or extract_deadline_from_text(description)
        )

        return JobListing(
            id=str(raw_id).strip(),
            source=self.name,
            title=title,
            company=company,
            location=location,
            tags=tags,
            salary=None,
            description=description,
            posted_at=str(item.get("publication_date") or "").strip(),
            application_deadline=deadline,
            url=landing_page,
            apply_url=landing_page,
        )
