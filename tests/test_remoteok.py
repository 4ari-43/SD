"""Tests for RemoteOKSource parsing and retry behavior."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

import requests

from job_crawler.sources.base import SourceFetchError
from job_crawler.sources.remoteok import RemoteOKSource


def _mock_response(status_code: int = 200, json_data: object = None) -> MagicMock:
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = json_data
    if status_code >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(
            f"HTTP {status_code}", response=response
        )
    else:
        response.raise_for_status.return_value = None
    return response


class RemoteOKSourceTests(unittest.TestCase):
    def test_skips_metadata_and_extracts_fields(self) -> None:
        payload = [
            {"legal": "Remote OK API", "last_updated": 1700000000},
            {
                "id": "101",
                "position": "Backend Python Developer",
                "company": "Example Inc",
                "location": "Worldwide",
                "tags": ["python", "api", "django"],
                "salary_min": 90000,
                "salary_max": 130000,
                "description": "<p>Build APIs</p>",
                "date": "2026-11-28T10:00:00+00:00",
                "url": "/remote-jobs/101",
                "apply_url": "https://remoteok.com/l/101",
            },
            {
                "id": "102",
                "position": "Frontend Engineer",
                "company": "UI Labs",
                "tags": ["react"],
                "epoch": 1700000000,
                "url": "https://remoteok.com/remote-jobs/102",
            },
        ]
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.get.return_value = _mock_response(200, payload)

        source = RemoteOKSource(session=session, max_retries=0)
        jobs = source.fetch_jobs()

        self.assertEqual(len(jobs), 2)
        first = jobs[0]
        self.assertEqual(first.id, "101")
        self.assertEqual(first.source, "remoteok")
        self.assertEqual(first.title, "Backend Python Developer")
        self.assertEqual(first.company, "Example Inc")
        self.assertEqual(first.location, "Worldwide")
        self.assertEqual(first.tags, ["python", "api", "django"])
        self.assertEqual(first.salary, "$90,000 - $130,000")
        self.assertEqual(first.description, "<p>Build APIs</p>")
        self.assertEqual(first.posted_at, "2026-11-28T10:00:00+00:00")
        self.assertEqual(first.url, "https://remoteok.com/remote-jobs/101")
        self.assertEqual(first.apply_url, "https://remoteok.com/l/101")

        second = jobs[1]
        self.assertEqual(second.location, "Remote")
        self.assertIsNone(second.salary)
        self.assertEqual(second.apply_url, "https://remoteok.com/remote-jobs/102")
        self.assertTrue(second.posted_at.endswith("Z"))

    @patch("job_crawler.sources.http.time.sleep", return_value=None)
    def test_retries_on_transient_errors_then_succeeds(self, mock_sleep: MagicMock) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.get.side_effect = [
            requests.Timeout("timed out"),
            _mock_response(503, None),
            _mock_response(200, [{"legal": "meta"}]),
        ]

        source = RemoteOKSource(session=session, max_retries=2, backoff_factor=0.5)
        jobs = source.fetch_jobs()

        self.assertEqual(jobs, [])
        self.assertEqual(session.get.call_count, 3)
        self.assertEqual(mock_sleep.call_count, 2)

    @patch("job_crawler.sources.http.time.sleep", return_value=None)
    def test_raises_source_fetch_error_after_exhausting_retries(
        self, _mock_sleep: MagicMock
    ) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.get.side_effect = requests.ConnectionError("network down")

        source = RemoteOKSource(session=session, max_retries=2, backoff_factor=0.1)
        with self.assertRaises(SourceFetchError):
            source.fetch_jobs()
        self.assertEqual(session.get.call_count, 3)

    def test_rejects_non_list_payload(self) -> None:
        session = MagicMock(spec=requests.Session)
        session.headers = {}
        session.get.return_value = _mock_response(200, {"unexpected": "dict"})

        source = RemoteOKSource(session=session, max_retries=0)
        with self.assertRaises(SourceFetchError):
            source.fetch_jobs()


if __name__ == "__main__":
    unittest.main()
