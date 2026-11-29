"""Tests for additional free API and RSS/Atom job sources."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from job_crawler.sources.himalayas import HimalayasSource
from job_crawler.sources.remotive import RemotiveSource
from job_crawler.sources.rss import RSSJobSource


class MultiSourceTests(unittest.TestCase):
    def test_himalayas_extracts_expiry_date_and_salary(self) -> None:
        client = MagicMock()
        client.get_json.return_value = {
            "jobs": [
                {
                    "guid": "https://himalayas.app/companies/acme/jobs/python-dev",
                    "title": "Python Developer",
                    "companyName": "Acme",
                    "locationRestrictions": ["Worldwide"],
                    "categories": ["Engineering", "Backend"],
                    "minSalary": 100000,
                    "maxSalary": 130000,
                    "currency": "USD",
                    "pubDate": 1764288000,
                    "expiryDate": 1796083200,
                    "applicationLink": "https://acme.example/apply",
                    "description": "<p>Build backend services.</p>",
                }
            ]
        }

        source = HimalayasSource(client=client)
        jobs = source.fetch_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].source, "himalayas")
        self.assertEqual(jobs[0].salary, "USD 100,000 - 130,000")
        self.assertEqual(jobs[0].deadline_status, "known")
        self.assertIsNotNone(jobs[0].application_deadline)
        self.assertEqual(jobs[0].apply_url, "https://acme.example/apply")

    def test_remotive_parses_jobs_and_unknown_deadline(self) -> None:
        client = MagicMock()
        client.get_json.return_value = {
            "jobs": [
                {
                    "id": 42,
                    "url": "https://remotive.com/remote-jobs/42",
                    "title": "DevOps Engineer",
                    "company_name": "OpsCorp",
                    "category": "DevOps / Sysadmin",
                    "tags": ["kubernetes", "aws"],
                    "publication_date": "2026-11-28T10:00:00",
                    "candidate_required_location": "USA Only",
                    "salary": "$130k",
                    "description": "<p>Manage clusters</p>",
                }
            ]
        }

        source = RemotiveSource(client=client)
        jobs = source.fetch_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].deadline_status, "unknown")
        self.assertIsNone(jobs[0].application_deadline)
        self.assertIn("DevOps / Sysadmin", jobs[0].tags)

    def test_rss_source_parses_rss2_and_extracts_deadline(self) -> None:
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
          <channel>
            <title>Remote Jobs</title>
            <item>
              <title>Acme Corp: Staff Python Engineer</title>
              <link>https://weworkremotely.com/remote-jobs/acme-staff-python</link>
              <guid>wwr-999</guid>
              <pubDate>Sat, 28 Nov 2026 12:00:00 +0000</pubDate>
              <category>Programming</category>
              <description>Great role. Apply by 2026-12-31.</description>
            </item>
          </channel>
        </rss>"""
        client = MagicMock()
        client.get_text.return_value = rss_xml

        source = RSSJobSource(
            source_name="weworkremotely-programming",
            feed_url="https://weworkremotely.com/categories/remote-programming-jobs.rss",
            default_tags=["remote"],
            client=client,
        )
        jobs = source.fetch_jobs()
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].title, "Staff Python Engineer")
        self.assertEqual(jobs[0].company, "Acme Corp")
        self.assertEqual(jobs[0].application_deadline, "2026-12-31T23:59:59Z")
        self.assertEqual(jobs[0].deadline_status, "known")
        self.assertIn("Programming", jobs[0].tags)


if __name__ == "__main__":
    unittest.main()
