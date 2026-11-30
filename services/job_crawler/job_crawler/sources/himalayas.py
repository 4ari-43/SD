"""Himalayas free public JSON API job source."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from job_crawler.deadlines import extract_deadline_from_text, normalize_deadline
from job_crawler.models import JobListing
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.sources.http import HttpClient

HIMALAYAS_API_URL = "https://himalayas.app/jobs/api?limit=20"


def _format_himalayas_salary(item: dict[str, Any]) -> str | None:
    sal_min = item.get("minSalary")
    sal_max = item.get("maxSalary")
    currency = str(item.get("currency") or "").strip()
    try:
        min_val = int(float(sal_min)) if sal_min else 0
    except (TypeError, ValueError):
        min_val = 0
    try:
        max_val = int(float(sal_max)) if sal_max else 0
    except (TypeError, ValueError):
        max_val = 0

    if not currency:
        return None
    if min_val > 0 and max_val > 0:
        return f"{currency} {min_val:,} - {max_val:,}"
    if min_val > 0:
        return f"{currency} {min_val:,}+"
    if max_val > 0:
        return f"Up to {currency} {max_val:,}"
    return None


class HimalayasSource(JobSource):
    """Job source backed by Himalayas' public remote jobs API (includes expiryDate)."""

    def __init__(
        self,
        api_url: str = HIMALAYAS_API_URL,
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
        return "himalayas"

    def fetch_jobs(self) -> list[JobListing]:
        payload = self._client.get_json(self.api_url, source_name=self.name)
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise SourceFetchError("Unexpected payload structure from Himalayas API")

        listings: list[JobListing] = []
        for item in payload["jobs"]:
            if not isinstance(item, dict):
                continue
            listing = self._parse_item(item)
            if listing is not None:
                listings.append(listing)
        return listings

    def _parse_item(self, item: dict[str, Any]) -> JobListing | None:
        guid = str(item.get("guid") or item.get("applicationLink") or "").strip()
        title = str(item.get("title") or "").strip()
        if not guid or not title:
            return None

        locations = item.get("locationRestrictions") or []
        location = ", ".join(str(loc).strip() for loc in locations if str(loc).strip()) or "Remote"

        tags = [str(cat).strip() for cat in (item.get("categories") or []) if str(cat).strip()]
        description = str(item.get("description") or item.get("excerpt") or "").strip()

        posted_at = ""
        pub_date = item.get("pubDate")
        if pub_date is not None:
            try:
                dt = datetime.fromtimestamp(float(pub_date), tz=timezone.utc)
                posted_at = dt.isoformat().replace("+00:00", "Z")
            except (TypeError, ValueError, OSError):
                posted_at = str(pub_date)

        deadline = (
            normalize_deadline(item.get("expiryDate"))
            or extract_deadline_from_text(description)
        )
        apply_url = str(item.get("applicationLink") or "")

        return JobListing(
            id=guid,
            source=self.name,
            title=title,
            company=str(item.get("companyName") or "").strip(),
            location=location,
            tags=tags,
            salary=_format_himalayas_salary(item),
            description=description,
            posted_at=posted_at,
            application_deadline=deadline,
            url=guid,
            apply_url=apply_url,
        )
