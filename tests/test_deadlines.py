"""Tests for application deadline parsing and expiration filtering."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from job_crawler.deadlines import (
    extract_deadline_from_text,
    is_deadline_expired,
    normalize_deadline,
)


class DeadlinesTests(unittest.TestCase):
    def test_normalize_date_only_deadline_to_end_of_day_utc(self) -> None:
        self.assertEqual(normalize_deadline("2026-12-31"), "2026-12-31T23:59:59Z")

    def test_extract_deadline_from_description_text(self) -> None:
        html = "<p>Great remote role! Application deadline: December 15, 2026.</p>"
        self.assertEqual(extract_deadline_from_text(html), "2026-12-15T23:59:59Z")

    def test_is_deadline_expired_checks_past_vs_future_and_unknown(self) -> None:
        now = datetime(2026, 11, 29, 0, 0, 0, tzinfo=timezone.utc)
        self.assertTrue(is_deadline_expired("2026-11-28T23:59:59Z", now=now))
        self.assertFalse(is_deadline_expired("2026-12-05T23:59:59Z", now=now))
        self.assertFalse(is_deadline_expired(None, now=now))


if __name__ == "__main__":
    unittest.main()
