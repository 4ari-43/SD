"""Jobicy free public JSON API job source."""

from __future__ import annotations

from typing import Any

from job_crawler.deadlines import extract_deadline_from_text, normalize_deadline
from job_crawler.models import JobListing
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.sources.http import HttpClient

JOBICY_API_URL = "https://jobicy.com/api/v2/remote-jobs"


def _format_jobicy_salary(item: dict[str, Any]) -> str | None:
    sal_min = item.get("annualSalaryMin")
    sal_max = item.get("annualSalaryMax")
    currency = str(item.get("salaryCurrency") or "").strip()
    if not currency:
        return None
    try:
        min_val = int(float(sal_min)) if sal_min else 0
    except (TypeError, ValueError):
        min_val = 0
    try:
        max_val = int(float(sal_max)) if sal_max else 0
    except (TypeError, ValueError):
        max_val = 0

    if min_val > 0 and max_val > 0:
        return f"{currency} {min_val:,} - {max_val:,}"
    if min_val > 0:
        return f"{currency} {min_val:,}+"
    if max_val > 0:
        return f"Up to {currency} {max_val:,}"
    return None


class JobicySource(JobSource):
    """Job source backed by Jobicy's public remote jobs v2 JSON API."""

    def __init__(
        self,
        api_url: str = JOBICY_API_URL,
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
        return "jobicy"

    def fetch_jobs(self) -> list[JobListing]:
        payload = self._client.get_json(self.api_url, source_name=self.name)
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            raise SourceFetchError("Unexpected payload structure from Jobicy API")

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
        title = str(item.get("jobTitle") or "").strip()
        if raw_id is None or not title:
            return None

        tags: list[str] = []
        for field_name in ("jobIndustry", "jobType", "jobLevel"):
            val = item.get(field_name)
            if isinstance(val, list):
                tags.extend(str(v).strip() for v in val if str(v).strip())
            elif isinstance(val, str) and val.strip():
                tags.append(val.strip())

        url = str(item.get("url") or "").strip()
        description = str(
            item.get("jobDescription") or item.get("jobExcerpt") or ""
        ).strip()
        deadline = (
            normalize_deadline(item.get("expiryDate") or item.get("deadline"))
            or extract_deadline_from_text(description)
        )

        return JobListing(
            id=str(raw_id).strip(),
            source=self.name,
            title=title,
            company=str(item.get("companyName") or "").strip(),
            location=str(item.get("jobGeo") or "").strip() or "Remote",
            tags=tags,
            salary=_format_jobicy_salary(item),
            description=description,
            posted_at=str(item.get("pubDate") or "").strip(),
            application_deadline=deadline,
            url=url,
            apply_url=url,
        )
