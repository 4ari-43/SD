"""Shared HTTP client with retries and exponential backoff."""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

from job_crawler.sources.base import SourceFetchError

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "remote-job-crawler/0.2 (+https://github.com/remote-job-crawler)"
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class HttpClient:
    """Thin wrapper around requests.Session with retry/backoff support."""

    def __init__(
        self,
        *,
        timeout: float = 15.0,
        max_retries: int = 3,
        backoff_factor: float = 1.0,
        session: requests.Session | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", user_agent)

    def get_response(
        self,
        url: str,
        *,
        source_name: str,
        accept: str = "application/json, application/xml, text/xml;q=0.9, */*;q=0.8",
    ) -> requests.Response:
        """Perform an HTTP GET with retries on transient errors."""
        last_error: Exception | None = None
        total_attempts = max(1, self.max_retries + 1)

        for attempt in range(1, total_attempts + 1):
            try:
                response = self.session.get(
                    url,
                    timeout=self.timeout,
                    headers={"Accept": accept},
                )
                if response.status_code in RETRYABLE_STATUS_CODES:
                    raise requests.HTTPError(
                        f"HTTP {response.status_code} from {url}",
                        response=response,
                    )
                response.raise_for_status()
                return response
            except requests.RequestException as exc:
                last_error = exc
                if (
                    isinstance(exc, requests.HTTPError)
                    and exc.response is not None
                    and exc.response.status_code not in RETRYABLE_STATUS_CODES
                ):
                    raise SourceFetchError(
                        f"Non-retryable HTTP error from {source_name}: {exc}"
                    ) from exc

                if attempt < total_attempts:
                    delay = self.backoff_factor * (2 ** (attempt - 1))
                    if isinstance(exc, requests.HTTPError) and exc.response is not None and exc.response.status_code == 429:
                        retry_after = exc.response.headers.get("Retry-After", "")
                        if retry_after.isdigit() and int(retry_after) <= 60:
                            delay = max(delay, int(retry_after))
                        else:
                            raise SourceFetchError(f"{source_name} rate limited the crawl; retry on a later cycle") from exc
                    logger.warning(
                        "Attempt %d/%d failed for %s (%s). Retrying in %.1fs...",
                        attempt,
                        total_attempts,
                        source_name,
                        exc,
                        delay,
                    )
                    time.sleep(delay)

        raise SourceFetchError(
            f"Failed to fetch {source_name} after {total_attempts} attempts: {last_error}"
        ) from last_error

    def get_json(self, url: str, *, source_name: str) -> Any:
        """Fetch and decode JSON from url with retries."""
        response = self.get_response(
            url,
            source_name=source_name,
            accept="application/json",
        )
        try:
            response.encoding = "utf-8"
            return response.json()
        except ValueError as exc:
            raise SourceFetchError(f"Invalid JSON from {source_name}: {exc}") from exc

    def get_text(self, url: str, *, source_name: str) -> str:
        """Fetch text/XML content from url with retries."""
        response = self.get_response(
            url,
            source_name=source_name,
            accept="application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
        )
        return response.text
