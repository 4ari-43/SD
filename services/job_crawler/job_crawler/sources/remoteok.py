"""Remote OK public JSON API job source."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import requests

from job_crawler.deadlines import extract_deadline_from_text, normalize_deadline
from job_crawler.models import JobListing
from job_crawler.sources.base import JobSource, SourceFetchError
from job_crawler.sources.http import HttpClient

REMOTEOK_API_URL = "https://remoteok.com/api"
REMOTEOK_BASE_URL = "https://remoteok.com"


def _normalize_url(raw_url: str | None) -> str:
    if not raw_url:
        return ""
    url = str(raw_url).strip()
    if url.startswith("/"):
        return f"{REMOTEOK_BASE_URL}{url}"
    return url


def _format_salary(item: dict[str, Any]) -> str | None:
    """Build a readable salary string from Remote OK salary fields."""
    raw_salary = item.get("salary")
    if isinstance(raw_salary, str) and raw_salary.strip():
        return raw_salary.strip()

    salary_min = _parse_positive_int(item.get("salary_min"))
    salary_max = _parse_positive_int(item.get("salary_max"))

    if salary_min and salary_max:
        if salary_min == salary_max:
            return f"${salary_min:,}"
        return f"${salary_min:,} - ${salary_max:,}"
    if salary_min:
        return f"${salary_min:,}+"
    if salary_max:
        return f"Up to ${salary_max:,}"
    return None


def _parse_positive_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        parsed = int(float(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _extract_posted_at(item: dict[str, Any]) -> str:
    raw_date = item.get("date")
    if isinstance(raw_date, str) and raw_date.strip():
        return raw_date.strip()

    epoch = item.get("epoch")
    if epoch is not None:
        try:
            dt = datetime.fromtimestamp(float(epoch), tz=timezone.utc)
            return dt.isoformat().replace("+00:00", "Z")
        except (TypeError, ValueError, OSError):
            pass
    return ""


class RemoteOKSource(JobSource):
    """Job source backed by Remote OK's free public JSON API."""

    def __init__(
        self,
        api_url: str = REMOTEOK_API_URL,
        timeout: float = 15.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        session: requests.Session | None = None,
    ) -> None:
        self.api_url = api_url
        self._client = HttpClient(
            timeout=timeout,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
            session=session,
        )

    @property
    def name(self) -> str:
        return "remoteok"

    def fetch_jobs(self) -> list[JobListing]:
        """Fetch listings from Remote OK, skipping the initial metadata object."""
        payload = self._client.get_json(self.api_url, source_name=self.name)
        if not isinstance(payload, list):
            raise SourceFetchError(
                f"Expected JSON list from Remote OK API, got {type(payload).__name__}"
            )

        # Remote OK's first element is a legal/metadata object; job listings start at index 1.
        raw_items = payload[1:] if len(payload) > 1 else []
        listings: list[JobListing] = []

        for item in raw_items:
            if not isinstance(item, dict):
                continue
            listing = self._parse_item(item)
            if listing is not None:
                listings.append(listing)

        return listings

    def _parse_item(self, item: dict[str, Any]) -> JobListing | None:
        raw_id = item.get("id")
        title = str(item.get("position") or item.get("title") or "").strip()
        if raw_id is None or str(raw_id).strip() == "" or not title:
            return None

        job_url = _normalize_url(item.get("url"))
        apply_url = _normalize_url(item.get("apply_url")) or job_url
        location = str(item.get("location") or "").strip() or "Remote"
        raw_tags = item.get("tags") or []
        tags = [str(tag).strip() for tag in raw_tags if str(tag).strip()]
        description = str(item.get("description") or "").strip()
        deadline = (
            normalize_deadline(item.get("validThrough") or item.get("deadline"))
            or extract_deadline_from_text(description)
        )

        return JobListing(
            id=str(raw_id).strip(),
            source=self.name,
            title=title,
            company=str(item.get("company") or "").strip(),
            location=location,
            tags=tags,
            salary=_format_salary(item),
            description=description,
            posted_at=_extract_posted_at(item),
            application_deadline=deadline,
            url=job_url,
            apply_url=apply_url,
        )
